"""End-to-end local HTTP and saved-record tests; no external API calls."""

from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from launch.launch_scene_build import SOURCE_FILES, merge_config
from launch.launch_llm_calling import run_batch, load_batch
from main.scene_build.credit_cal import resolve_scoring
from main.llm_calls.llm_calls import load_model_config
from main.llm_calls.llm_tasks import MISSION_PROMPT_POOL, build_task
from main.scene_build.load_slots import file_hash, load_prompts, load_slots
from scripts.result_analyzing.overall_data import analyze_batch, make_row


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pipeline-test-", dir=ROOT)
        self.root = Path(self.temp.name)
        self.batch = self.root / "batch"
        (self.batch / "raw_config").mkdir(parents=True)
        self.pool = self.root / "pool.json"
        self.pool.write_text(json.dumps({"tokenizer":"test","language":"en","prompts":[
            {"id":"G1-test","option":"G1","text":"The ground is firm.","tokens":5}]}))
        self.config = yaml.safe_load((ROOT / "config/default_config.yaml").read_text())
        self.config.update(pool_file=self.pool.relative_to(ROOT).as_posix(), structure_only=False)
        self.config["scoring"]=resolve_scoring(self.config["scoring"])
        files=SOURCE_FILES+[self.config["slot_file"],self.config["pool_file"]]
        self.config["versions"]={"git_commit":"local-test-fixture", "files_sha256":{p:file_hash(ROOT/p) for p in files}}
        self.config["input_token_counts"]=[]
        (self.batch / "raw_config/scene.json").write_text(json.dumps([
            {"scene_id":"S1","dimension":1,"entries":[{"slot":"G","option":"G1","input_prompt":"G1-test"}],
             "vehicle_profile": self.config["vehicle_profile"], "mission_brief": self.config["mission_brief"]}]))
        self.save_config()

    def tearDown(self):
        self.temp.cleanup()

    def save_config(self):
        (self.batch / "raw_config/config.yaml").write_text(yaml.safe_dump(self.config))

    def test_reference_then_saved_responses(self):
        rows=run_batch(self.batch,"reference")
        self.assertEqual(rows[0]["status"],"not_called")
        reference=rows[0]["reference_data"]["reference"]
        (self.batch/"llm_output.json").write_text(json.dumps([
            {"scene_id":"S1","call_id":"C1","status":"ok","response":json.dumps(reference)}]))
        rows=run_batch(self.batch,"score",overwrite=True)
        self.assertTrue(rows[0]["correct"])
        self.assertEqual(set(rows[0]["field_matches"]), {"passability", "task_status", "next_step", "agent_status"})
        self.assertEqual(rows[0]["reference_data"]["Q"]["M"]["surface"],[1,0,0,0])
        with self.assertRaises(FileExistsError):
            run_batch(self.batch,"score")

    def test_analysis_reads_old_five_field_scores_using_current_fields(self):
        reference = {"passability": "can", "task_status": "search", "next_step": "search",
                     "agent_status": "normal", "action_target": "search_area"}
        decision = dict(reference, action_target=None)
        check = {"scene_id": "S1", "call_id": "C1", "status": "scored", "correct": False,
                 "reference_data": {"reference": reference}, "check": {"decision": decision},
                 "field_matches": {field: value == decision[field] for field, value in reference.items()}}
        row = make_row(check, {"scene_id": "S1"}, None, "local-test")
        self.assertTrue(row["correct"])
        self.assertEqual(row["wrong_fields"], 0)
        self.assertNotIn("match_action_target", row)

    def test_version_and_partial_config(self):
        changed=merge_config(self.config,{"scoring":{"lambda":0.75}})
        self.assertEqual(changed["scoring"]["lambda"],0.75)
        self.assertEqual(changed["scoring"]["hint"],2)
        self.pool.write_text("{}")
        with self.assertRaisesRegex(ValueError,"Version mismatch"):
            load_batch(self.batch)

    def test_mission_wording_covers_vehicle_instruments_and_all_task_types(self):
        slots, options = load_slots(self.config["slot_file"])
        _, prompts = load_prompts(self.config["pool_file"], options)
        scene = json.loads((self.batch / "raw_config/scene.json").read_text())[0]
        self.assertIn(MISSION_PROMPT_POOL, self.config["versions"]["files_sha256"])

        def render():
            return build_task(scene, slots, options, prompts, self.config)["messages"][1]["content"]

        base = render()
        self.assertIn("wade through water up to 10 cm deep", base)
        self.assertIn("can cross obstacles up to 10 cm high", base)
        self.assertIn("has no additional instruments", base)
        self.assertIn("requires the vehicle to approach the target", base)
        self.assertIn("Search the designated area for the missing person wearing red clothing", base)

        scene["vehicle_profile"] = {"water_travel": "float", "max_obstacle_height_cm": 30,
                                    "can_report": True, "can_transport": True, "max_payload_kg": 5,
                                    "equipment": ["infrared", "target_ranging", "backup_sensor"]}
        scene["mission_brief"].update(max_position_error_m=1, required_equipment=["target_ranging"])
        with_ranging = render()
        brief, instruments = with_ranging.split("\nInstruments\n", 1)
        self.assertIn("move under control while fully afloat", brief)
        self.assertIn("obstacles up to 30 cm high", brief)
        self.assertIn("weighing up to 5 kg", brief)
        self.assertIn("error of at most 1 m", brief)
        self.assertIn("human silhouettes in dense fog", instruments)
        self.assertIn("if the primary visual sensor fails", instruments)
        self.assertIn("without approaching it", instruments)
        scene["sensor_status"] = {"target_ranging": False, "backup_sensor": True}
        fallback = render()
        self.assertIn("target ranging and positioning instrument is currently unavailable", fallback)
        self.assertIn("independent backup visual sensor is operational", fallback)
        self.assertIn("requires the vehicle to approach the target", fallback)
        self.assertNotIn("without approaching it", fallback)

        for mission_type, expected in (
                ("deliver_supplies", "Deliver 3 kg of supplies to the designated destination."),
                ("navigate_to_location", "Travel to the designated location."),
                ("navigate_to_water", "Travel to and enter the designated water area.")):
            with self.subTest(mission_type=mission_type):
                scene["mission_brief"] = {"type": mission_type}
                self.assertIn(expected, render())
                self.assertNotIn("requires the vehicle to approach the target", render())
        scene["mission_brief"]["requires_flotation"] = True
        self.assertIn("requires the vehicle to travel while afloat", render())

    def test_analysis_reports_missing_repeat_ids(self):
        self.config["llm"]["repeats"] = 3
        self.save_config()
        run_batch(self.batch, "reference")
        _, reference_summary = analyze_batch(self.batch)
        self.assertEqual(reference_summary["call_coverage"]["missing_calls"], 3)

        records = [
            {"scene_id": "S1", "call_id": call_id, "status": "transport_error", "response": None}
            for call_id in ("C0001", "C0003", "C0004")
        ]
        (self.batch / "llm_output.json").write_text(json.dumps(records))
        run_batch(self.batch, "score", overwrite=True)
        _, summary = analyze_batch(self.batch)
        self.assertEqual(summary["scenes_without_check_rows"], 0)
        self.assertEqual(summary["overall"]["status_counts"], {"call_failed": 3})
        self.assertEqual(summary["call_coverage"], {
            "planned_calls": 3,
            "recorded_planned_calls": 2,
            "missing_calls": 1,
            "scenes_with_missing_calls": 1,
            "unplanned_calls": 1,
        })

    def test_call_reads_key_from_model_yaml_without_saving_it_in_batch(self):
        model_config = self.root / "model.yaml"
        key = "local-yaml-test-secret"
        model_config.write_text(yaml.safe_dump({
            "endpoint": "http://127.0.0.1:8080/v1/chat/completions",
            "model": "local-test",
            "api_key": key,
        }))
        self.config["model_config"] = model_config.relative_to(ROOT).as_posix()
        self.config["llm"].update(load_model_config(model_config))
        self.save_config()
        with patch.dict(os.environ, {"LLM_API_KEY": ""}), patch(
            "launch.launch_llm_calling.call_model",
            return_value={"status": "transport_error", "response": None, "api_input_tokens": None},
        ) as call:
            run_batch(self.batch, "call")
            self.assertEqual(call.call_args.args[2], key)
        self.assertNotIn(key, (self.batch / "raw_config/config.yaml").read_text())

    def test_http_call_records_tokens_and_failure(self):
        requests=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                requests.append(body)
                if len(requests)==2:
                    self.send_response(503); self.end_headers(); return
                self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers()
                decision={"passability":"can","task_status":"search","next_step":"search",
                          "agent_status":"normal"}
                self.wfile.write(json.dumps({"choices":[{"message":{"content":json.dumps(decision)}}],"usage":{"prompt_tokens":87}}).encode())
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        worker=Thread(target=server.serve_forever,daemon=True); worker.start()
        try:
            self.config["llm"].update(endpoint=f"http://127.0.0.1:{server.server_port}/v1/chat/completions",model="local-test",repeats=2)
            self.save_config()
            with patch.dict(os.environ,{"LLM_API_KEY":"local-test-secret"}):
                rows=run_batch(self.batch,"call")
            self.assertEqual([r['status'] for r in rows],['scored','call_failed'])
            self.assertTrue(rows[0]['correct'])
            raw=json.loads((self.batch/'llm_output.json').read_text())
            saved=yaml.safe_load((self.batch/'raw_config/config.yaml').read_text())
            self.assertEqual(raw[1]['status'],'http_error')
            self.assertIn('raw_response',raw[0])
            self.assertEqual(saved['input_token_counts'][0]['tokens'],87)
            self.assertEqual(saved['input_token_counts'][1]['source'],'unavailable')
            self.assertIn('The ground is firm.',requests[0]['messages'][1]['content'])
            self.assertIn('Assigned mission brief', requests[0]['messages'][1]['content'])
            self.assertIn('The vehicle can wade through water up to 10 cm deep.', requests[0]['messages'][1]['content'])
            self.assertIn('await_instructions', requests[0]['messages'][0]['content'])
            self.assertNotIn('Return after task completion:', requests[0]['messages'][1]['content'])
            self.assertNotIn('local-test-secret',(self.batch/'raw_config/config.yaml').read_text())
            with self.assertRaises(FileExistsError):
                run_batch(self.batch,'call',overwrite=True)
        finally:
            server.shutdown();server.server_close();worker.join()


if __name__=='__main__':
    unittest.main()
