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
        for vector, expected in (([0,0,1,0],"cannot"),([0,0,0,1],"cannot"),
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
        self.assertEqual(check_response(dict(reference, agent_status="unknown"))["status"],"invalid_values")
        wrong=dict(reference,next_step="return")
        row=score_records([scene],[dict(records[0],response=wrong)],self.slots,self.options,self.config)[0]
        self.assertFalse(row["correct"])


if __name__=="__main__":
    unittest.main()
