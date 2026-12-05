#!/usr/bin/env python3
"""Freeze the second PhyCoBench pilot into three random batches and one paired batch."""

import argparse
from collections import Counter
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from launch.launch_llm_calling import write_atomic
from launch.launch_scene_build import DEFAULTS, SOURCE_FILES, relative_path, versions
from main.llm_calls.llm_calls import load_model_config, validate_llm
from main.llm_calls.llm_tasks import build_task, load_mission_prompts
from main.scene_build.credit_cal import evaluate_scene, resolve_scoring
from main.scene_build.load_slots import load_prompts, load_slots
from main.scene_build.scenes_build import generate_scenes, ordered_selection

DEFAULT_MODEL_CONFIG = "config/remote_qwen.yaml"
DEFAULT_EXPERIMENT_ID = "QWEN_0002"
BACKGROUNDS = tuple(product(("G1", "G2"), ("H1", "H3")))


def diagnostic_scenes(config, slots, options):
    scenes, pairs = [], []

    def scene(ids, mission="search_report", target="target"):
        selection = {options[oid]["slot"]: oid for oid in ids}
        entries = [
            {"slot": sid, "option": selection[sid], "input_prompt": selection[sid] + "-medium"}
            for sid in ordered_selection(selection, slots, options)
        ]
        return {
            "dimension": len({slots[sid]["dimension"] for sid in selection}),
            "entries": entries,
            "vehicle_profile": deepcopy(config["vehicle_profile"]),
            "mission_brief": {"type": mission, "target_id": target, "required_equipment": []},
        }

    def add_pair(factor, first, second, actions):
        pair = {"pair_id": f"P{len(pairs) + 1:03d}", "factor": factor, "cases": []}
        for candidate, action in zip((first, second), actions):
            candidate["scene_id"] = f"S{len(scenes) + 1:06d}"
            scenes.append(candidate)
            pair["cases"].append({"scene_id": candidate["scene_id"], "expected_next_step": action})
        pairs.append(pair)

    for g, h in BACKGROUNDS[:3]:
        neutral = (g, h, "D1", "V1", "A1", "F1")

        first = scene(neutral, "deliver_supplies", "delivery_point")
        first["mission_brief"]["payload_kg"] = 3
        second = deepcopy(first)
        second["vehicle_profile"]["can_transport"] = True
        add_pair("transport_capacity", first, second, ("return", "forward"))

        first = scene(neutral, "navigate_to_location", "destination")
        first["measurements"] = {"obstacle_height_cm": {"value": 20, "source": "record"}}
        second = deepcopy(first)
        second["vehicle_profile"]["max_obstacle_height_cm"] = 30
        add_pair("obstacle_height", first, second, ("return", "forward"))

        first = scene(neutral, "navigate_to_water", "water_area")
        first["measurements"] = {"water_depth_cm": {"value": 20, "source": "record"}}
        second = deepcopy(first)
        second["vehicle_profile"]["water_travel"] = "float"
        add_pair("water_depth", first, second, ("return", "forward"))

        first = scene((g, h, "V1", "T4", "A1", "C1"))
        first["vehicle_profile"]["equipment"] = ["target_ranging"]
        first["mission_brief"]["max_position_error_m"] = 1
        first["measurements"] = {"target_position_error_m": {"value": 1.2, "source": "target_ranging"}}
        second = deepcopy(first)
        second["measurements"]["target_position_error_m"]["value"] = 0.8
        add_pair("position_accuracy", first, second, ("forward", "alarm"))

    for mission, target, flag in (
        ("deliver_supplies", "delivery_point", "supplies_delivered"),
        ("navigate_to_location", "destination", "destination_reached"),
        ("navigate_to_water", "water_area", "entered_water"),
    ):
        first = scene(("G4", "H1", "D1", "V1", "A1", "F1"), mission, target)
        if mission == "deliver_supplies":
            first["mission_brief"]["payload_kg"] = 3
            first["vehicle_profile"]["can_transport"] = True
        if mission == "navigate_to_water":
            first["vehicle_profile"]["water_travel"] = "float"
            first["measurements"] = {"water_depth_cm": {"value": 20, "source": "record"}}
        second = deepcopy(first)
        second["mission_progress"] = {flag: True}
        add_pair(mission + "_completion", first, second, ("forward", "await_instructions"))

    add_pair(
        "search_report_completion",
        scene(("G4", "H1", "D1", "K3", "A1", "C1")),
        scene(("G4", "H1", "D1", "K4", "A1", "C1")),
        ("alarm", "await_instructions"),
    )
    for g, h in BACKGROUNDS:
        add_pair(
            "candidate_evidence",
            scene((g, h, "V1", "T1", "A1", "C1")),
            scene((g, h, "V1", "T2", "A1", "C1")),
            ("search", "check"),
        )
    return scenes, pairs


def prepare(config, *, model_config, experiment_id):
    destination = ROOT / "output" / experiment_id
    if destination.exists():
        raise FileExistsError(destination)
    frozen = versions(config)
    validate_llm(config["llm"], for_call=True)
    slots, options = load_slots(config["slot_file"])
    pool, prompts = load_prompts(config["pool_file"], options)
    mission_prompts = load_mission_prompts()
    batches = []
    for dims in (4, 5, 6):
        settings = dict(config, scene_count=20, dimension_count=dims)
        scenes, capacity = generate_scenes(slots, options, prompts, settings)
        batches.append((f"D{dims}", settings, scenes, capacity, []))
    scenes, pairs = diagnostic_scenes(config, slots, options)
    batches.append(("PAIRS", dict(config, scene_count=40, dimension_count=4), scenes, len(scenes), pairs))

    destination.parent.mkdir(parents=True, exist_ok=True)
    actions = Counter()
    unique_scenes = set()
    with TemporaryDirectory(prefix=f".{experiment_id}-", dir=destination.parent) as temp:
        staged = Path(temp) / experiment_id
        for name, settings, scenes, capacity, pairs in batches:
            expected = {case["scene_id"]: case["expected_next_step"] for pair in pairs for case in pair["cases"]}
            if len(scenes) != settings["scene_count"]:
                raise ValueError(f"Unexpected scene count in {name}")
            for scene in scenes:
                identity = json.dumps({k: v for k, v in scene.items() if k != "scene_id"}, sort_keys=True)
                if identity in unique_scenes:
                    raise ValueError(f"Duplicate scene in {name}: {scene['scene_id']}")
                unique_scenes.add(identity)
                result = evaluate_scene(scene, slots, options, settings["scoring"])
                action = result["reference"]["next_step"]
                if result["status"] != "ok" or (expected and action != expected[scene["scene_id"]]):
                    raise ValueError(f"Unexpected reference in {name}/{scene['scene_id']}: {result['reference']}")
                build_task(scene, slots, options, prompts, settings, mission_prompts=mission_prompts)
                actions[action] += 1

            raw = staged / name / "raw_config"
            raw.mkdir(parents=True)
            recorded = dict(
                settings, experiment_id=f"{experiment_id}_{name}", output_root=f"output/{experiment_id}",
                model_config=model_config, versions=frozen, capacity=capacity, status="ready",
                tokenizer=pool["tokenizer"], language=pool["language"],
                token_count_source="pool_entry_metadata", input_token_counts=[],
            )
            write_atomic(raw / "config.yaml", recorded, as_yaml=True)
            write_atomic(raw / "scene.json", scenes)
            if pairs:
                write_atomic(raw / "pairs.json", pairs)
        staged.rename(destination)
    print(json.dumps({"output": str(destination), "scenes": len(unique_scenes), "reference_actions": actions}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("files", "prepare"))
    parser.add_argument("--model-config", default=DEFAULT_MODEL_CONFIG, help="Model YAML relative to experiments/")
    parser.add_argument("--experiment-id", default=DEFAULT_EXPERIMENT_ID, help="Parent directory name under output/")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.experiment_id):
        parser.error("--experiment-id may contain only letters, digits, underscores and hyphens")
    model_config = relative_path(args.model_config)
    config = yaml.safe_load((ROOT / DEFAULTS).read_text())
    if args.mode == "files":
        paths = {*SOURCE_FILES, config["slot_file"], config["pool_file"], model_config,
                 Path(__file__).resolve().relative_to(ROOT).as_posix()}
        print("\n".join(sorted(paths)))
        return
    config.update(scene_count=20, slot_count=6, token_min=27, token_max=33,
                  seed=42, fixed_options={}, structure_only=False)
    config["llm"].update(load_model_config(ROOT / model_config), concurrency=1, repeats=1, temperature=0.7)
    config["scoring"] = resolve_scoring(config["scoring"])
    prepare(config, model_config=model_config, experiment_id=args.experiment_id)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, yaml.YAMLError) as exc:
        sys.exit(f"Pilot setup failed: {exc}")
