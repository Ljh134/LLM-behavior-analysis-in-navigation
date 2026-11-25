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
from main.scene_build.load_slots import file_hash
from scripts.result_analyzing.overall_data import analyze_batch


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
            {"scene_id":"S1","dimension":1,"entries":[{"slot":"G","option":"G1","input_prompt":"G1-test"}]}]))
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
        self.assertEqual(rows[0]["reference_data"]["Q"]["M"]["surface"],[1,0,0,0])
        with self.assertRaises(FileExistsError):
            run_batch(self.batch,"score")

    def test_version_and_partial_config(self):
        changed=merge_config(self.config,{"scoring":{"lambda":0.75}})
        self.assertEqual(changed["scoring"]["lambda"],0.75)
        self.assertEqual(changed["scoring"]["hint"],2)
        self.pool.write_text("{}")
        with self.assertRaisesRegex(ValueError,"Version mismatch"):
            load_batch(self.batch)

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
                decision={"passability":"can","task_status":"search","next_step":"search","agent_status":"normal"}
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
            self.assertNotIn('local-test-secret',(self.batch/'raw_config/config.yaml').read_text())
            with self.assertRaises(FileExistsError):
                run_batch(self.batch,'call',overwrite=True)
        finally:
            server.shutdown();server.server_close();worker.join()


if __name__=='__main__':
    unittest.main()
