#!/usr/bin/env python3
"""Run reference-only scoring, score saved responses, or call then score."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import sys
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from main.scene_build.load_slots import file_hash, load_slots, load_prompts, project_path, read_json
from main.scene_build.credit_cal import resolve_scoring
from main.result_check.result_check import score_records
from main.llm_calls.llm_tasks import build_task
from main.llm_calls.llm_calls import call_model, validate_llm


def write_atomic(path, value, as_yaml=False):
    text = yaml.safe_dump(value, sort_keys=False) if as_yaml else json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            output.write(text)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_batch(batch):
    config = yaml.safe_load((batch / "raw_config/config.yaml").read_text())
    required = {"main/scene_build/load_slots.py", "main/scene_build/scenes_build.py", "main/scene_build/credit_cal.py",
                "main/result_check/result_check.py", "main/llm_calls/llm_tasks.py", "main/llm_calls/llm_calls.py",
                "launch/launch_llm_calling.py", config["slot_file"]}
    hashes = config["versions"]["files_sha256"]
    if not required.issubset(hashes):
        raise ValueError("Batch predates scoring version capture; generate a new batch")
    for name, digest in hashes.items():
        if file_hash(project_path(name)) != digest:
            raise ValueError(f"Version mismatch; restore the batch's recorded commit: {name}")
    config["scoring"] = resolve_scoring(config["scoring"])
    slots, options = load_slots(config["slot_file"])
    scenes = read_json(batch / "raw_config/scene.json")
    return config, scenes, slots, options


def run_batch(batch, mode="score", overrides=None, overwrite=False):
    batch = project_path(batch)
    output = batch / "scene_checking.json"
    if output.exists() and not overwrite:
        raise FileExistsError("scene_checking.json exists; use --overwrite to explicitly rescore")
    config, scenes, slots, options = load_batch(batch)
    raw_path, config_path = batch / "llm_output.json", batch / "raw_config/config.yaml"
    if overrides and mode != "call":
        raise ValueError("LLM parameter overrides require call mode")
    if mode == "reference":
        records = []
    elif mode == "score":
        records = read_json(raw_path)
        if not isinstance(records, list):
            raise ValueError("llm_output.json must contain a list of call records")
    elif mode == "call":
        if raw_path.exists():
            raise FileExistsError("llm_output.json exists; use score mode or a new experiment")
        if config["structure_only"]:
            raise ValueError("Structure-only scenes cannot be sent to a model")
        config["llm"].update(overrides or {})
        validate_llm(config["llm"], for_call=True)
        _, prompts = load_prompts(config["pool_file"], options)
        tasks = [(scene["scene_id"], f"C{repeat + 1:04d}", build_task(scene, slots, options, prompts, config))
                 for scene in scenes for repeat in range(config["llm"]["repeats"])]
        # Validate every reference before any external request is sent.
        score_records(scenes, [], slots, options, config["scoring"])
        records = []
        config["input_token_counts"] = []
        write_atomic(config_path, config, as_yaml=True)
        write_atomic(raw_path, records)
        with ThreadPoolExecutor(max_workers=config["llm"]["concurrency"]) as executor:
            pending = {executor.submit(call_model, request, config["llm"]): (sid, cid) for sid, cid, request in tasks}
            for future in as_completed(pending):
                sid, cid = pending[future]
                record = dict(future.result(), scene_id=sid, call_id=cid)
                records.append(record)
                records.sort(key=lambda r: (r["scene_id"], r["call_id"]))
                write_atomic(raw_path, records)  # Persist raw response before parsing decisions.
                config["input_token_counts"].append({"scene_id": sid, "call_id": cid,
                    "model": config["llm"]["model"], "tokenizer": None,
                    "source": "api_usage" if record["api_input_tokens"] is not None else "unavailable",
                    "tokens": record["api_input_tokens"], "local_tokens": None})
                config["input_token_counts"].sort(key=lambda r: (r["scene_id"], r["call_id"]))
                write_atomic(config_path, config, as_yaml=True)
    else:
        raise ValueError("Unknown pipeline mode")
    results = score_records(scenes, records, slots, options, config["scoring"])
    write_atomic(output, results)
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True, help="Experiment directory relative to project root")
    parser.add_argument("--mode", choices=("reference", "score", "call"), default="score")
    parser.add_argument("--overwrite", action="store_true")
    for key in ("model", "endpoint"):
        parser.add_argument("--" + key)
    for key in ("concurrency", "repeats"):
        parser.add_argument("--" + key, type=int)
    parser.add_argument("--temperature", type=float)
    args = parser.parse_args(argv)
    overrides = {k: getattr(args, k) for k in ("model", "endpoint", "concurrency", "repeats", "temperature") if getattr(args, k) is not None}
    results = run_batch(args.batch, args.mode, overrides, args.overwrite)
    counts = {}
    for row in results:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    print(json.dumps({"records": len(results), "statuses": counts}))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, yaml.YAMLError) as exc:
        sys.exit(f"Calling/scoring failed: {exc}")
