#!/usr/bin/env python3
"""Run reference-only scoring, score saved responses, or call then score."""

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import json
from pathlib import Path
import sys
import tempfile
from time import monotonic

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from main.scene_build.load_slots import file_hash, load_slots, load_prompts, project_path, read_json
from main.scene_build.credit_cal import resolve_scoring
from main.result_check.result_check import score_records
from main.llm_calls.llm_tasks import MISSION_PROMPT_POOL, build_task, load_mission_prompts
from main.llm_calls.llm_calls import call_model, resolve_api_key, validate_llm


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
    if "mission_brief" in config:
        required.add("main/scene_build/reference_graph.py")
        required.add(MISSION_PROMPT_POOL)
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


def run_batch(batch, mode="score", overrides=None, overwrite=False, show_progress=True):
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
        # Check references before preparing requests or reading credentials.
        for row in score_records(scenes, [], slots, options, config["scoring"]):
            reference = row["reference_data"]
            if "graph" in reference and reference["status"] != "ok":
                raise ValueError(f"No complete reference under the active output contract: {row['scene_id']}")
        model_config = config.get("model_config")
        key = resolve_api_key(config["llm"], model_config=project_path(model_config) if model_config else None)
        _, prompts = load_prompts(config["pool_file"], options)
        mission_prompts = load_mission_prompts() if "mission_brief" in config else None
        tasks = [(scene["scene_id"], f"C{repeat + 1:04d}",
                  build_task(scene, slots, options, prompts, config, mission_prompts=mission_prompts))
                 for scene in scenes for repeat in range(config["llm"]["repeats"])]
        records = []
        config["input_token_counts"] = []
        # Reserve the raw file exclusively so two launches cannot send the same batch.
        with raw_path.open("x", encoding="utf-8") as handle:
            handle.write("[]\n")
        write_atomic(config_path, config, as_yaml=True)
        counts = Counter()
        started = monotonic()

        def report(state, validation_statuses=None):
            progress = {
                "state": state, "completed": len(records), "total": len(tasks),
                "remaining": len(tasks) - len(records), "concurrency": config["llm"]["concurrency"],
                "elapsed_sec": round(monotonic() - started, 1), "statuses": dict(counts),
            }
            if validation_statuses is not None:
                progress["validation_statuses"] = dict(validation_statuses)
            write_atomic(batch / "progress.json", progress)
            if show_progress:
                print(
                    f"[LLM] {state} {progress['completed']}/{progress['total']} "
                    f"elapsed={progress['elapsed_sec']:.1f}s "
                    f"ok={counts['ok']} failed={len(records) - counts['ok']}",
                    file=sys.stderr, flush=True,
                )

        report("running")
        executor = ThreadPoolExecutor(max_workers=config["llm"]["concurrency"])
        try:
            pending = {
                executor.submit(call_model, request, config["llm"], key): (sid, cid)
                for sid, cid, request in tasks
            }
            while pending:
                done, _ = wait(pending, timeout=10, return_when=FIRST_COMPLETED)
                for future in done:
                    sid, cid = pending.pop(future)
                    record = dict(future.result(), scene_id=sid, call_id=cid)
                    records.append(record)
                    counts[record["status"]] += 1
                    config["input_token_counts"].append({
                        "scene_id": sid, "call_id": cid, "model": config["llm"]["model"],
                        "tokenizer": None, "local_tokens": None,
                        "source": "api_usage" if record["api_input_tokens"] is not None else "unavailable",
                        "tokens": record["api_input_tokens"],
                    })
                if done:
                    records.sort(key=lambda r: (r["scene_id"], r["call_id"]))
                    write_atomic(raw_path, records)
                    config["input_token_counts"].sort(key=lambda r: (r["scene_id"], r["call_id"]))
                    write_atomic(config_path, config, as_yaml=True)
                report("running")
            report("validating")
        except BaseException:
            report("interrupted")
            raise
        finally:
            executor.shutdown(cancel_futures=True)
    else:
        raise ValueError("Unknown pipeline mode")
    try:
        results = score_records(scenes, records, slots, options, config["scoring"],
                                allow_action_target="user_prompt" not in config["llm"])
        write_atomic(output, results)
    except BaseException:
        if mode == "call":
            report("interrupted")
        raise
    if mode == "call":
        report("finished", Counter(row["status"] for row in results))
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True, help="Experiment directory relative to project root")
    parser.add_argument("--mode", choices=("reference", "score", "call"), default="score")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--no-progress", action="store_true", help="Suppress console progress; still write progress.json")
    for key in ("model", "endpoint"):
        parser.add_argument("--" + key)
    for key in ("concurrency", "repeats"):
        parser.add_argument("--" + key, type=int)
    parser.add_argument("--temperature", type=float)
    args = parser.parse_args(argv)
    overrides = {k: getattr(args, k) for k in ("model", "endpoint", "concurrency", "repeats", "temperature") if getattr(args, k) is not None}
    results = run_batch(args.batch, args.mode, overrides, args.overwrite, show_progress=not args.no_progress)
    counts = {}
    for row in results:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    print(json.dumps({"records": len(results), "statuses": counts}))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, yaml.YAMLError) as exc:
        sys.exit(f"Calling/scoring failed: {exc}")
