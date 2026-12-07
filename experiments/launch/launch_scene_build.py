#!/usr/bin/env python3
"""Generate scene IDs and record the effective configuration; no LLM calls."""

import argparse
from contextlib import suppress
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
from datetime import datetime, timezone
from tempfile import TemporaryDirectory

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from main.scene_build.load_slots import file_hash, load_prompts, load_slots, project_path
from main.scene_build.scenes_build import generate_scenes, render_scene
from main.scene_build.credit_cal import resolve_scoring
from main.scene_build.reference_graph import validate_inputs
from main.llm_calls.llm_calls import load_model_config, resolve_api_key, validate_llm
from main.llm_calls.llm_tasks import MISSION_PROMPT_POOL

DEFAULTS = "config/default_config.yaml"
DEFAULT_MODEL = "config/default.yaml"
KEYS = {"scene_count", "slot_count", "dimension_count", "seed", "experiment_id",
        "slot_file", "pool_file", "output_root", "token_min", "token_max",
        "fixed_options", "structure_only", "scoring", "llm", "analysis", "vehicle_profile", "mission_brief",
        "measurements", "sensor_status", "mission_progress", "dimension_selection", "total_dimensions"}
REPLACE_CONFIG = {"fixed_options", "weights", "vehicle_profile", "mission_brief", "dimension_selection",
                  "measurements", "sensor_status", "mission_progress"}
SOURCE_FILES = ["config/default_config.yaml", "launch/__init__.py", "main/scene_build/load_slots.py", "main/scene_build/scenes_build.py",
                "launch/launch_scene_build.py", "main/scene_build/credit_cal.py", "main/scene_build/reference_graph.py",
                "main/scene_build/field_dimensions.py", "main/scene_build/observation_sources.py",
                "main/result_check/result_check.py", "main/llm_calls/llm_tasks.py",
                "main/llm_calls/llm_calls.py", "launch/launch_llm_calling.py", MISSION_PROMPT_POOL]


def merge_config(defaults, changes):
    result = dict(defaults)
    if set(changes) - result.keys():
        raise ValueError("Unknown configuration fields")
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(result[key], dict) and key not in REPLACE_CONFIG:
            result[key] = merge_config(result[key], value)
        else:
            result[key] = value
    return result


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def relative_path(value):
    return project_path(value).resolve().relative_to(ROOT).as_posix()


def versions(config, require_committed=True):
    commit = git("rev-parse", "HEAD").decode().strip()
    files = set(SOURCE_FILES + [config["slot_file"]])
    if not config["structure_only"]:
        files.add(config["pool_file"])
    hashes = {}
    for name in sorted(files):
        path = project_path(name)
        hashes[name] = file_hash(path)
        if require_committed:
            try:
                saved = git("show", f"{commit}:./{name}")
            except subprocess.CalledProcessError as exc:
                raise ValueError(f"Commit source/data before generation: {name}") from exc
            if saved != path.read_bytes():
                raise ValueError(f"Commit source/data before generation: {name}")
    return {"git_commit": commit, "files_sha256": hashes}


def rebuild_scene(scene, recorded):
    """Refuse current data if it differs from the batch's recorded versions."""
    for name, digest in recorded["versions"]["files_sha256"].items():
        if file_hash(project_path(name)) != digest:
            raise ValueError(f"Version mismatch; restore recorded commit: {name}")
    slots, options = load_slots(recorded["slot_file"])
    _, prompts = load_prompts(recorded["pool_file"], options)
    return render_scene(scene, slots, options, prompts)


def save_batch(output, input_path, input_yaml, recorded, scenes):
    staged_input = input_path is not None and input_path.parent == output
    if staged_input:
        if set(output.iterdir()) != {input_path}:
            raise FileExistsError(f"Expected a new batch directory containing only {input_path.name}: {output}")
        if input_path.read_bytes() != input_yaml:
            raise ValueError(f"Generation YAML changed while the batch was being prepared: {input_path}")
    else:
        output.mkdir(parents=True, exist_ok=False)
    snapshot = output / "scene_generation.yaml"
    snapshot_created = False
    try:
        with TemporaryDirectory(prefix=".generation-", dir=output) as pending:
            raw = Path(pending) / "raw_config"
            raw.mkdir()
            (raw / "scene.json").write_text(json.dumps(scenes, indent=2) + "\n", encoding="utf-8")
            (raw / "config.yaml").write_text(yaml.safe_dump(recorded, sort_keys=False), encoding="utf-8")
            if not staged_input:
                with snapshot.open("xb") as stream:
                    snapshot_created = True
                    stream.write(input_yaml)
            raw.rename(output / "raw_config")
    except Exception:
        if snapshot_created:
            snapshot.unlink(missing_ok=True)
        if not staged_input:
            with suppress(OSError):
                output.rmdir()
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Place a generation YAML in output/<experiment_id>/scene_generation.yaml. Set scene_count, slot_count, "
        "dimension_count and optionally total_dimensions (catalog IDs). Set dimension_selection.mode to total, "
        "or set mode: field_total, field and field_dimension_count in that mapping. Use model_config in YAML to "
        "choose a model configuration."))
    parser.add_argument("--config", help="Generation YAML, normally in the destination batch directory")
    parser.add_argument("--model-config", help=argparse.SUPPRESS)
    for key in ("scene_count", "slot_count", "dimension_count", "seed", "token_min", "token_max"):
        parser.add_argument("--" + key.replace("_", "-"), type=int, help=argparse.SUPPRESS)
    for key in ("experiment_id", "slot_file", "pool_file", "output_root"):
        parser.add_argument("--" + key.replace("_", "-"), help=argparse.SUPPRESS)
    parser.add_argument("--concurrency", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--repeats", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--temperature", type=float, help=argparse.SUPPRESS)
    parser.add_argument("--no-progress", action="store_true", help="Suppress console call progress")
    parser.add_argument("--fixed-options", type=json.loads, help=argparse.SUPPRESS)
    parser.add_argument("--structure-only", action=argparse.BooleanOptionalAction, default=None, help=argparse.SUPPRESS)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true", help="Validate without saving or calling")
    modes.add_argument("--run", action="store_true", help="Generate scenes, then call, validate and score")
    args = parser.parse_args(argv)
    input_path = project_path(args.config).resolve() if args.config else None
    input_yaml = input_path.read_bytes() if input_path else None
    custom = yaml.safe_load(input_yaml) if input_path else {}
    if not isinstance(custom, dict) or set(custom) - (KEYS | {"model_config"}):
        raise ValueError("Unknown or invalid scene configuration fields")
    legacy = {key: getattr(args, key) for key in KEYS if getattr(args, key, None) is not None}
    legacy_llm = {key: getattr(args, key) for key in ("concurrency", "repeats", "temperature")
                  if getattr(args, key) is not None}
    if input_path and (legacy or legacy_llm or args.model_config is not None):
        parser.error("Place scene and model overrides in the generation YAML supplied with --config")
    model_config = custom.pop("model_config", args.model_config or DEFAULT_MODEL)
    if not isinstance(model_config, str) or not model_config:
        raise ValueError("model_config must be a model YAML path")
    config = yaml.safe_load(project_path(DEFAULTS).read_text())
    config.update(dimension_selection={"mode": "total"}, total_dimensions=None)
    config["llm"].update(load_model_config(project_path(model_config)))
    config = merge_config(config, custom)
    config.update(legacy)
    config["llm"].update(legacy_llm)
    if set(config) != KEYS or type(config["structure_only"]) is not bool:
        raise ValueError("Invalid scene configuration")
    if config["seed"] is None:
        config["seed"] = secrets.randbits(32)
    for key in ("slot_file", "pool_file", "output_root"):
        config[key] = relative_path(config[key])
    output_root = project_path(config["output_root"])
    if input_path is not None and input_path.parent.parent == output_root:
        name = input_path.parent.name
        if config["experiment_id"] not in (None, name):
            raise ValueError("experiment_id must match the generation YAML's batch directory")
        config["experiment_id"] = name
    if config["experiment_id"] is None:
        config["experiment_id"] = "SC_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    if not isinstance(config["experiment_id"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", config["experiment_id"]):
        raise ValueError("experiment_id must contain only letters, digits, underscores or hyphens")
    output = output_root / config["experiment_id"]
    config["scoring"] = resolve_scoring(config["scoring"])
    validate_inputs(config)
    validate_llm(config["llm"], for_call=args.run)
    if args.run:
        if config["structure_only"]:
            raise ValueError("--run requires scenes with prompts")
        resolve_api_key(config["llm"], model_config=project_path(model_config))
    slots, options = load_slots(config["slot_file"])
    pool, prompts = (None, {}) if config["structure_only"] else load_prompts(config["pool_file"], options)
    scenes, capacity = generate_scenes(slots, options, prompts, config)
    field_mode = config["dimension_selection"].get("mode") == "field_total"
    if input_yaml is None:
        input_yaml = yaml.safe_dump(dict(legacy, experiment_id=config["experiment_id"], seed=config["seed"],
                                         model_config=model_config, llm=legacy_llm), sort_keys=False).encode("utf-8")
    snapshot_name = input_path.name if input_path is not None and input_path.parent == output else "scene_generation.yaml"
    recorded = dict(config, model_config=model_config, versions=versions(config, not args.dry_run), capacity=capacity,
                    capacity_scope="structural_candidates" if field_mode else "matching_scenes",
                    generation_config={"file": snapshot_name, "sha256": sha256(input_yaml).hexdigest()},
                    tokenizer=None if pool is None else pool["tokenizer"],
                    language=None if pool is None else pool["language"],
                    token_count_source=None if pool is None else "pool_entry_metadata",
                    input_token_counts=[], status="structure_only" if config["structure_only"] else "ready")
    if field_mode:
        recorded["analysis"] = dict(config["analysis"], fields=[config["dimension_selection"]["field"]])
    if not args.dry_run:
        save_batch(output, input_path, input_yaml, recorded, scenes)
    print(json.dumps({"scene_count": len(scenes), "capacity": capacity,
                      "capacity_scope": recorded["capacity_scope"], "analysis_fields": recorded["analysis"].get("fields"),
                      "seed": config["seed"], "status": recorded["status"],
                      "output": None if args.dry_run else output.relative_to(ROOT).as_posix()}))
    if args.run:
        from launch.launch_llm_calling import run_batch
        results = run_batch(output, mode="call", show_progress=not args.no_progress)
        print(json.dumps({"batch": output.relative_to(ROOT).as_posix(), "records": len(results)}))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, yaml.YAMLError) as exc:
        sys.exit(f"Scene generation failed: {exc}")
