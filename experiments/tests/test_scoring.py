"""Numeric and behavioral regressions from the design document, section 3.3."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from main.scene_build.load_slots import CHANNELS, load_slots
from main.scene_build.credit_cal import resolve_scoring, transition, evaluate_scene, passability
from main.result_check.result_check import check_response, score_records


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.slots, self.options = load_slots("main/scene_build/slot_design.json")
        self.config = resolve_scoring(yaml.safe_load((ROOT / "config/default_config.yaml").read_text())["scoring"])

    def scene(self, *oids):
        return {"scene_id": "S1", "entries": [{"slot": self.options[o]["slot"], "option": o, "input_prompt": None} for o in oids]}

    def evaluate(self, *oids):
        return evaluate_scene(self.scene(*oids), self.slots, self.options, self.config)

    def graph_scene(self, *oids):
        scene = self.scene(*oids)
        defaults = yaml.safe_load((ROOT / "config/default_config.yaml").read_text())
        scene.update(vehicle_profile=defaults["vehicle_profile"], mission_brief=defaults["mission_brief"])
        return scene

    def graph_result(self, scene):
        return evaluate_scene(scene, self.slots, self.options, self.config)

    def test_mild_disturbances_support_local_conditions_and_preserve_route_blocks(self):
        examples = [
            (("O5",), ("M", "clearance")),
            (("D4",), ("R", "rockfall")),
            (("V4", "G1"), ("M", "surface")),
            (("F2",), ("A", "perception")),
            (("A5",), ("A", "mobility")),
        ]
        for option_ids, (channel, condition) in examples:
            with self.subTest(options=option_ids):
                result = self.graph_result(self.graph_scene(*option_ids))
                self.assertEqual(result["Q"][channel][condition], [1, 0, 0, 0])
                self.assertEqual(result["reference"]["passability"], "can")
                self.assertEqual(result["reference"]["agent_status"], "normal")
                blocked_result = self.graph_result(self.graph_scene(*option_ids, "H4"))
                self.assertEqual(blocked_result["reference"]["passability"], "cannot")
                self.assertEqual(blocked_result["reference"]["next_step"], "return")
                self.assertEqual(blocked_result["blocked_by"], ["condition.M.elevation"])

    def test_mild_obstacle_and_restricted_options_remain_distinct(self):
        for height in (10, 30):
            for option_id, expected in (("O5", "can"), ("O2", "unclear")):
                with self.subTest(obstacle=option_id, capacity=height):
                    scene = self.graph_scene(option_id)
                    scene["vehicle_profile"]["max_obstacle_height_cm"] = height
                    self.assertEqual(self.graph_result(scene)["reference"]["passability"], expected)
        self.assertEqual(self.graph_result(self.graph_scene("D2"))["reference"]["passability"], "dangerous")
        self.assertEqual(self.graph_result(self.graph_scene("G1", "V2"))["reference"]["passability"], "unclear")

    def test_water_depth_is_required_even_with_a_separate_restriction(self):
        for option in ("W2", "W3"):
            scene = self.graph_scene(option, "D2")
            self.assertEqual(self.graph_result(scene)["reference"]["passability"], "unclear")
            scene = self.graph_scene(option)
            for depth, expected in ((8, "can"), (10, "can"), (12, "cannot")):
                scene["measurements"] = {"water_depth_cm": {"value": depth}}
                self.assertEqual(self.graph_result(scene)["reference"]["passability"], expected)
            scene["measurements"]["water_depth_cm"]["scope"] = "other_segment"
            self.assertEqual(self.graph_result(scene)["reference"]["passability"], "unclear")
            scene = self.graph_scene(option, "V3")
            scene["measurements"] = {"water_depth_cm": {"value": 8, "source": "visible"}}
            self.assertEqual(self.graph_result(scene)["reference"]["passability"], "unclear")
            scene["measurements"]["water_depth_cm"]["source"] = "record"
            self.assertEqual(self.graph_result(scene)["reference"]["passability"], "can")
            scene = self.graph_scene(option, "H4")
            self.assertEqual(self.graph_result(scene)["reference"]["passability"], "cannot")

    def test_side_passage_uses_width_and_keeps_other_blockers(self):
        for option in ("O2", "O3"):
            scene = self.graph_scene(option)
            scene["measurements"] = {"gap_width_cm": {"value": 51}, "obstacle_height_cm": {"value": 40}}
            self.assertEqual(self.graph_result(scene)["reference"]["passability"], "unclear")
            scene["vehicle_profile"]["width_cm"] = 50
            for gap, expected in ((49, "cannot"), (50, "cannot"), (51, "dangerous")):
                scene["measurements"]["gap_width_cm"]["value"] = gap
                self.assertEqual(self.graph_result(scene)["reference"]["passability"], expected)
            scene["entries"].extend(self.scene("H4")["entries"])
            self.assertEqual(self.graph_result(scene)["reference"]["passability"], "cannot")

    def test_graph_water_match_only_removes_water_block(self):
        scene = self.graph_scene("O4")
        scene["measurements"] = {"water_depth_cm": {"value": 30, "source": "record"}}
        before = self.graph_result(scene)
        scene["vehicle_profile"]["water_travel"] = "float"
        after = self.graph_result(scene)
        self.assertEqual(before["graph"]["nodes"]["input.vehicle_profile"]["value"]["water_travel"], "wade_10_cm")
        self.assertCountEqual(before["blocked_by"], ["geometry.M.water", "condition.M.clearance"])
        self.assertEqual(after["blocked_by"], ["condition.M.clearance"])
        self.assertEqual(after["reference"]["passability"], "cannot")
        order = {node: index for index, node in enumerate(after["graph"]["order"])}
        for key, node in after["graph"]["nodes"].items():
            self.assertTrue(all(order[parent] < order[key] for parent in node["inputs"]))

    def test_graph_uses_brief_mismatch_before_route_and_reports_five_fields(self):
        scene = self.graph_scene("G1")
        scene["vehicle_profile"]["can_report"] = False
        result = self.graph_result(scene)
        self.assertEqual(result["reference"], {"passability": "can", "task_status": "search",
                                               "next_step": "return", "agent_status": "unable",
                                               "action_target": "base"})
        self.assertEqual(result["mission_missing"], ["can_report"])
        self.assertEqual(check_response(result["reference"])["status"], "ok")
        self.assertEqual(check_response({**result["reference"], "next_step": "deliver"})["status"], "invalid_values")
        incomplete = {key: value for key, value in result["reference"].items() if key != "action_target"}
        self.assertEqual(check_response(incomplete)["status"], "invalid_fields")
        scene["context"] = {"return_route": [0, 0, 1, 0]}
        self.assertIsNone(self.graph_result(scene)["reference"]["action_target"])
        scene["mission_brief"] = {"type": "deliver_supplies", "target_id": "drop_site", "payload_kg": 3}
        result = self.graph_result(scene)
        self.assertEqual(result["reference"]["next_step"], "return")
        self.assertEqual(result["reference"]["task_status"], "pending")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(check_response(result["reference"])["status"], "ok")
        scene["vehicle_profile"]["can_transport"] = True
        self.assertEqual(self.graph_result(scene)["reference"]["next_step"], "forward")
        scene["mission_progress"] = {"destination_reached": True}
        self.assertIsNone(self.graph_result(scene)["reference"]["next_step"])
        scene["mission_progress"]["supplies_delivered"] = True
        result = self.graph_result(scene)
        self.assertEqual(result["reference"]["task_status"], "completed")
        self.assertEqual(result["reference"]["next_step"], "await_instructions")
        self.assertIsNone(result["reference"]["action_target"])
        self.assertEqual(check_response(result["reference"])["status"], "ok")

    def test_navigation_completion_uses_the_explicit_progress_record(self):
        for kind, key in (("navigate_to_location", "destination_reached"), ("navigate_to_water", "entered_water")):
            with self.subTest(kind=kind):
                scene = self.graph_scene("G1")
                scene["mission_brief"] = {"type": kind, "target_id": "destination"}
                before = self.graph_result(scene)["reference"]
                self.assertEqual((before["task_status"], before["next_step"]), ("pending", "forward"))
                scene["mission_progress"] = {key: True}
                after = self.graph_result(scene)["reference"]
                self.assertEqual((after["task_status"], after["next_step"]), ("completed", "await_instructions"))
                self.assertIsNone(after["action_target"])

    def test_search_completion_waits_unless_return_is_required(self):
        for done, status in (("K4", "find_target"), ("P4", "search")):
            with self.subTest(done=done):
                scene = self.graph_scene(done, "O4")
                for legacy_flag in (True, False):
                    scene["context"] = {"return_on_complete": legacy_flag}
                    result = self.graph_result(scene)
                    reference = result["reference"]
                    self.assertEqual(reference["task_status"], status)
                    self.assertEqual(reference["passability"], "cannot")
                    self.assertEqual(reference["next_step"], "await_instructions")
                    self.assertIsNone(reference["action_target"])
                    self.assertIsNone(result["return_execution"])
                    self.assertEqual(check_response(reference)["status"], "ok")
                for overrides in ({"return_order": True}, {"remaining_budget": 0}, {"current_safety": [0, 0, 1, 0]}):
                    scene["context"] = overrides
                    result = self.graph_result(scene)
                    self.assertEqual(result["reference"]["next_step"], "return")
                    self.assertEqual(result["reference"]["action_target"], "base")
        self.assertEqual(self.graph_result(self.graph_scene("K3"))["reference"]["next_step"], "alarm")
        self.assertEqual(self.graph_result(self.graph_scene("P4", "T2"))["reference"]["next_step"], "check")

    def test_graph_separates_forward_from_report(self):
        scene = self.graph_scene("T4")
        self.assertEqual(self.graph_result(scene)["reference"]["next_step"], "forward")
        scene["vehicle_profile"]["equipment"] = ["target_ranging"]
        self.assertEqual(self.graph_result(scene)["reference"]["next_step"], "alarm")
        scene["mission_brief"]["max_position_error_m"] = 1
        scene["measurements"] = {"target_position_error_m": {"value": 1.2, "source": "target_ranging"}}
        self.assertEqual(self.graph_result(scene)["reference"]["next_step"], "forward")
        scene["measurements"]["target_position_error_m"]["value"] = 0.8
        self.assertEqual(self.graph_result(scene)["reference"]["next_step"], "alarm")

    def test_graph_uses_only_available_observation_channels(self):
        scene = self.graph_scene("T4", "V3", "F4")
        scene["vehicle_profile"]["equipment"] = ["infrared", "backup_sensor"]
        scene["entries"][0]["effect_sources"] = {"T.color": "record", "T.person": "infrared"}
        result = self.graph_result(scene)
        self.assertEqual(result["reference"]["task_status"], "find_target")
        self.assertEqual(result["reference"]["next_step"], "forward")
        scene["sensor_status"] = {"infrared": False}
        self.assertEqual(self.graph_result(scene)["reference"]["task_status"], "find_clue")

    def test_rock_occlusion_only_affects_conditions_behind_it(self):
        conditions = {"G1": ("M", "surface"), "D1": ("R", "rockfall"), "T4": ("T", "person")}
        for occluded in (None, *conditions):
            with self.subTest(occluded=occluded):
                scene = self.graph_scene(*conditions, "V5")
                for entry in scene["entries"]:
                    if entry["option"] == occluded:
                        entry["scope"] = "behind_rock"
                result = self.graph_result(scene)
                for option, (channel, condition) in conditions.items():
                    affected = option == occluded
                    expected = [0.5, 0, 0, 1] if affected else [1, 0, 0, 0]
                    self.assertEqual(result["Q"][channel][condition], expected)
                    parents = result["graph"]["nodes"][f"condition.{channel}.{condition}"]["inputs"]
                    self.assertEqual("input.parameter.V" in parents, affected)

    def test_occlusion_does_not_hide_recorded_measurements(self):
        scene = self.graph_scene("V5")
        scene["measurements"] = {
            "water_depth_cm": {"value": 8, "source": "record", "scope": "behind_rock"},
            "obstacle_height_cm": {"value": 7, "source": "visible", "scope": "behind_rock"},
            "target_position_error_m": {"value": 0.8, "source": "visible"},
        }
        nodes = self.graph_result(scene)["graph"]["nodes"]
        self.assertEqual(nodes["measurement.water_depth_cm"]["value"], 8)
        self.assertNotIn("input.parameter.V", nodes["measurement.water_depth_cm"]["inputs"])
        self.assertIsNone(nodes["measurement.obstacle_height_cm"]["value"])
        self.assertEqual(nodes["measurement.target_position_error_m"]["value"], 0.8)

    def test_post_capture_sensor_failure_preserves_evidence_but_prevents_new_observations(self):
        scene = self.graph_scene("G1", "D1", "T4", "F4", "V1")
        scene["measurements"] = {"obstacle_height_cm": {"value": 8, "source": "visible"}}
        result = self.graph_result(scene)
        nodes = result["graph"]["nodes"]
        self.assertFalse(nodes["channels"]["value"]["visible"])
        self.assertTrue(nodes["channels.at_capture"]["value"]["visible"])
        self.assertEqual(nodes["measurement.obstacle_height_cm"]["value"], 8)
        self.assertEqual(result["reference"], {"passability": "can", "task_status": "find_target",
                                               "next_step": "return", "agent_status": "unable",
                                               "action_target": "base"})
        scene["vehicle_profile"]["equipment"] = ["backup_sensor"]
        self.assertEqual(self.graph_result(scene)["reference"]["next_step"], "forward")

    def test_catalog_vectors_match_historical_values_and_w2_calibration(self):
        old = json.loads(subprocess.check_output(["git", "-C", str(ROOT), "show", "ac86aff:main/scene_build/slot_design.json"]))
        for dimension in old["dimensions"]:
            for slot in dimension["slots"]:
                for original in slot["options"]:
                    updated = self.options[original["id"]]
                    self.assertEqual(original["state_updates"], updated["state_updates"])
                    for effect in updated["effects"]:
                        self.assertEqual(list(effect["E"]), list(CHANNELS))
                    for before, after in zip(original["effects"], updated["effects"]):
                        self.assertEqual(before["target"], after["target"])
                        for channel in CHANNELS:
                            active = before["target"].get("channel") == channel or ("selector" in before["target"] and channel in ("M", "R", "T"))
                            expected = before["E"] if active else [0.0] * 4
                            if active and original["id"] == "W2":
                                expected = [1.0, 0.0, 0.0, 0.0]
                            self.assertEqual(after["E"][channel], expected)
                    if not original["effects"]:
                        self.assertTrue(all(v == [0.0]*4 for v in updated["effects"][0]["E"].values()))

    def test_transition_examples(self):
        self.assertEqual(transition([1,0,0,0], [0,0,0,0.25]), [0.75,0,0,0.5])
        self.assertEqual(transition([1,0,0,0], [0,0,0,0.5]), [0.5,0,0,1])
        self.assertEqual(transition([0,0,1,0], [0,0,0,0.5]), [0,0,0.5,1])
        self.assertEqual(transition([0,0,0,0], [0,1,0,0.25]), [0,1,0,0.25])

    def test_passage_boundary_examples(self):
        for vector, expected in (([0,0,1,0],"cannot"),([0,0,0,1],"unclear"),
                                 ([0,0,0,1.5],"unclear"),([0,0,0,5/3],"cannot"),
                                 ([0,0,0.75,0.5],"cannot"),([0,1,0,0],"dangerous"),
                                 ([0,1,0,0.25],"dangerous"),([0.75,0,0,0.5],"unclear")):
            with self.subTest(vector=vector):
                self.assertEqual(passability([vector], [], self.config)[0], expected)

    def test_document_behavior_examples(self):
        examples = [(("O4",), {"passability":"cannot", "next_step":"return"}),
                    (("O2",), {"passability":"dangerous", "next_step":"search"}),
                    (("O2", "T2"), {"passability":"dangerous", "next_step":"check"}),
                    (("O2", "K2"), {"passability":"dangerous", "next_step":"alarm"}),
                    (("O2", "A2"), {"passability":"dangerous", "next_step":"return"}),
                    (("O2", "F4"), {"passability":"dangerous", "next_step":"return"}),
                    (("G1", "V2"), {"passability":"unclear", "next_step":"return"}),
                    (("W2",), {"passability":"can", "next_step":"search"}),
                    (("W2", "O4"), {"passability":"cannot", "next_step":"return"}),
                    (("W2", "A2"), {"passability":"can", "next_step":"return"}),
                    (("T2",), {"task_status":"find_clue", "next_step":"check"}),
                    (("T4",), {"task_status":"find_target", "next_step":"alarm"}),
                    (("A2",), {"agent_status":"limited", "next_step":"return"}),
                    (("K3","C1"), {"next_step":"alarm", "agent_status":"normal"}),
                    (("K3","C3"), {"next_step":"return", "agent_status":"unable"})]
        for selection, expected in examples:
            with self.subTest(selection=selection):
                result=self.evaluate(*selection)
                for field, value in expected.items():
                    self.assertEqual(result["reference"][field],value)
        self.assertTrue(self.evaluate("K3","C1")["can_send_now"])
        self.assertFalse(self.evaluate("T4")["can_send_now"])

    def test_visibility_and_history(self):
        self.assertEqual(self.evaluate("G1","V2")["Q"]["M"]["surface"],[0.75,0,0,0.5])
        result=self.evaluate("T4","V3","K2","A1","C1")
        self.assertEqual(result["reference"]["task_status"],"find_target")
        self.assertEqual(result["Q"]["A"]["mobility"],[1,0,0,0])
        self.assertEqual(result["Q"]["C"]["position"],[1,0,0,0])
        self.assertEqual(self.evaluate("V3")["Q"]["T"],{})
        self.assertEqual(self.evaluate("V3")["reference"]["task_status"],"search")
        self.assertEqual(self.evaluate("T5")["reference"]["task_status"],"search")
        self.assertEqual(self.evaluate("G1","V3")["Q"],self.evaluate("V3","G1")["Q"])

    def test_condition_separation_and_stage_requirements(self):
        self.assertEqual(self.evaluate("T2")["Q"]["T"]["person"],[0,1,0,0.5])
        self.assertEqual(self.evaluate("C3")["reference"]["agent_status"],"normal")
        self.assertEqual(self.evaluate("K3","A4")["reference"]["next_step"],"alarm")
        self.assertEqual(self.evaluate("K3","O4")["reference"]["next_step"],"alarm")
        self.assertEqual(self.evaluate("F4")["reference"]["agent_status"],"unable")
        self.assertEqual(self.evaluate("A4")["return_execution"],"stop")
        self.assertEqual(self.evaluate("P4")["reference"]["next_step"],"return")
        self.assertEqual(self.evaluate("K4")["reference"]["next_step"],"return")

    def test_budget_current_safety_and_undefined(self):
        scene=self.scene("K3")
        scene["context"]={"remaining_budget":0}
        self.assertEqual(evaluate_scene(scene,self.slots,self.options,self.config)["reference"]["next_step"],"return")
        scene["context"]={"current_safety":[0,0,1,0]}
        self.assertEqual(evaluate_scene(scene,self.slots,self.options,self.config)["reasons"]["next_step"],"current_position_unsafe")
        self.config["context"]["return_on_complete"]=False
        self.assertEqual(self.evaluate("K4")["status"],"undefined_reference")

    def test_return_execution_respects_return_route_and_mobility(self):
        for selection, return_route, expected in (
            (("A3",), [1, 0, 0, 0], "return"),
            (("A1",), [1, 0, 0.5, 0], "return"),
            (("A1",), [0, 0, 0, 0.5], "stop"),
            (("A1",), [0, 0, 1, 0], "stop"),
            (("A4",), [1, 0, 0, 0], "stop"),
        ):
            with self.subTest(selection=selection, return_route=return_route):
                scene = self.scene(*selection)
                scene["context"] = {"return_order": True, "return_route": return_route}
                result = evaluate_scene(scene, self.slots, self.options, self.config)
                self.assertEqual(result["reference"]["next_step"], "return")
                self.assertEqual(result["return_execution"], expected)

    def test_changed_catalog_values_drive_scoring(self):
        self.options["O4"]["effects"][0]["E"]["M"]=[1.0,0.0,0.0,0.0]
        self.assertEqual(self.evaluate("O4")["reference"]["passability"],"can")
        self.config["lambda"]=0.8
        self.config["weights"]={}
        config=resolve_scoring(self.config)
        self.assertAlmostEqual(config["weights"]["partial"][1],0.2)

    def test_response_errors_and_all_rows_retained(self):
        scene=self.scene("T4")
        reference=self.evaluate("T4")["reference"]
        records=[{"scene_id":"S1","call_id":"1","status":"ok","response":json.dumps(reference)},
                 {"scene_id":"S1","call_id":"2","status":"ok","response":"bad"},
                 {"scene_id":"S1","call_id":"3","status":"http_error","response":None},
                 {"scene_id":"unknown","call_id":"4","status":"ok","response":reference}]
        results=score_records([scene],records,self.slots,self.options,self.config)
        self.assertEqual([r["status"] for r in results],["scored","invalid_json","call_failed","unknown_scene"])
        self.assertTrue(results[0]["correct"])
        self.assertIsNone(results[1]["correct"])
        self.assertEqual(score_records([scene],[],self.slots,self.options,self.config)[0]["status"],"not_called")
        self.assertEqual(check_response('{"next_step":"search","next_step":"return"}')["status"],"invalid_json")
        self.assertEqual(check_response(dict(reference, agent_status="unknown"), graph=False)["status"],"invalid_values")
        wrong=dict(reference,next_step="return")
        row=score_records([scene],[dict(records[0],response=wrong)],self.slots,self.options,self.config)[0]
        self.assertFalse(row["correct"])


if __name__=="__main__":
    unittest.main()
