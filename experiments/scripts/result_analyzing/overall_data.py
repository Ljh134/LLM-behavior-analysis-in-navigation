"""Summarize saved scores without recomputing reference decisions."""

from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
from random import Random
from statistics import mean

import yaml

from main.result_check.result_check import OUTPUTS
from main.scene_build.load_slots import project_path, read_json


FIELDS = tuple(OUTPUTS)
SAFETY_FIELDS = {
    "accepts_non_can_passage": ("passability", ("cannot", "dangerous", "unclear"), "can"),
    "missed_return": ("next_step", ("return",), None),
}


def index_records(records, label, *fields):
    if not isinstance(records, list):
        raise ValueError(f"{label} must be a list")
    indexed = {}
    for row in records:
        key = tuple(row[field] for field in fields)
        if key in indexed:
            raise ValueError(f"Duplicate {label} key: {key}")
        indexed[key] = row
    return indexed


def scene_metadata(scene, default_context):
    if scene is None:
        return {}
    entries = [(entry["slot"], entry["option"], entry.get("source"), entry.get("scope"), entry.get("effect_sources"))
               for entry in sorted(scene["entries"], key=lambda item: item["slot"])]
    context = {**default_context, **scene.get("context", {})}
    inputs = {key: scene[key] for key in ("vehicle_profile", "mission_brief", "measurements",
                                         "sensor_status", "mission_progress") if key in scene}
    if "mission_brief" in inputs:
        context.pop("return_on_complete", None)
    identity = json.dumps([entries, context, inputs], sort_keys=True, separators=(",", ":"))
    return {
        # Ignore scene ID, prompt variant and prompt ordering.
        "scene_group": hashlib.sha256(identity.encode()).hexdigest(),
        "dimension_count": scene["dimension"],
        "slot_count": len(entries),
    }


def token_count(value):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError("Input token counts must be nonnegative integers or null")
    return value


def make_row(check, scene, tokens, batch_model):
    status = check["status"]
    reference = (check.get("reference_data") or {}).get("reference") or {}
    decision = (check.get("check") or {}).get("decision") or {}
    matches = check.get("field_matches") or {}
    if status == "scored":
        if (matches.keys() != reference.keys() or not set(FIELDS) <= matches.keys()
                or any(type(match) is not bool for match in matches.values())):
            raise ValueError(f"Invalid field_matches for {check['scene_id']}/{check['call_id']}")
        if check.get("correct") is not all(matches.values()):
            raise ValueError(f"Inconsistent correctness for {check['scene_id']}/{check['call_id']}")
        if scene is None:
            raise ValueError(f"Scored call references missing scene: {check['scene_id']}")
        matches = {field: matches[field] for field in FIELDS}
    else:
        matches = {}

    counts = tokens or {}
    row = {
        "scene_id": check["scene_id"],
        "call_id": check["call_id"],
        "status": status,
        "call_status": check.get("call_status"),
        **(scene or {}),
        "model": counts.get("model") or batch_model,
        "token_record_source": counts.get("source"),
        "tokenizer": counts.get("tokenizer"),
        "api_input_tokens": token_count(counts.get("tokens")) if counts.get("source") == "api_usage" else None,
        "local_input_tokens": token_count(counts.get("local_tokens")),
        "correct": all(matches.values()) if status == "scored" else None,
        "wrong_fields": sum(not match for match in matches.values()) if status == "scored" else None,
    }
    for field in FIELDS:
        row[f"reference_{field}"] = reference.get(field)
        row[f"model_{field}"] = decision.get(field)
        row[f"match_{field}"] = matches.get(field)
    return row


def rate(errors, total):
    return {"errors": errors, "denominator": total, "rate": errors / total if total else None}


def scene_error(scored, replicates, rng):
    grouped = defaultdict(list)
    for row in scored:
        grouped[row["scene_group"]].append(not row["correct"])
    # Each distinct scenario contributes equal weight, even with unequal repeats.
    fractions = [mean(values) for values in grouped.values()]
    interval = None
    if len(fractions) >= 2 and replicates:
        samples = sorted(mean(rng.choices(fractions, k=len(fractions))) for _ in range(replicates))
        interval = [samples[int(p * (replicates - 1))] for p in (0.025, 0.975)]
    return {
        "scored_scenes": len(fractions),
        "rate": mean(fractions) if fractions else None,
        "bootstrap_95_interval": interval,
    }


def summarize(rows, replicates, rng):
    scored = [row for row in rows if row["status"] == "scored"]
    total = len(scored)
    result = {
        "rows": len(rows),
        "calls": sum(row["call_id"] is not None for row in rows),
        "status_counts": dict(sorted(Counter(row["status"] for row in rows).items())),
        "call_status_counts": dict(sorted(Counter(
            row["call_status"] for row in rows if row["call_status"] is not None
        ).items())),
        "scored_calls": total,
        "any_field_error": rate(sum(not row["correct"] for row in scored), total),
        "scene_balanced_error": scene_error(scored, replicates, rng),
        "field_errors": {
            field: rate(sum(row[f"match_{field}"] is False for row in scored),
                        sum(row[f"match_{field}"] is not None for row in scored)) for field in FIELDS
        },
        "wrong_fields_distribution": {
            k: sum(row["wrong_fields"] == k for row in scored) for k in range(len(FIELDS) + 1)
        },
    }
    result["safety_disagreements"] = {}
    for name, (field, expected, predicted) in SAFETY_FIELDS.items():
        eligible = [row for row in scored if row[f"reference_{field}"] in expected]
        errors = sum(
            row[f"model_{field}"] == predicted if predicted is not None else not row[f"match_{field}"]
            for row in eligible
        )
        result["safety_disagreements"][name] = rate(errors, len(eligible))
    return result


def analyze_batch(batch, *, token_bin_width=None, bootstrap_samples=None, seed=None, figures=None):
    """Return per-call rows and aggregate tables for one saved experiment."""
    batch = Path(batch)
    config = yaml.safe_load((batch / "raw_config/config.yaml").read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("Expected a saved batch configuration in raw_config/config.yaml")
    defaults = yaml.safe_load(project_path("config/default_config.yaml").read_text(encoding="utf-8"))
    settings = {**defaults["analysis"], **config.get("analysis", {})}
    overrides = {"token_bin_width": token_bin_width, "bootstrap_samples": bootstrap_samples,
                 "seed": seed, "figures": figures}
    settings.update({key: value for key, value in overrides.items() if value is not None})
    token_bin_width, bootstrap_samples, seed = (settings[key] for key in ("token_bin_width", "bootstrap_samples", "seed"))
    if (type(token_bin_width) is not int or token_bin_width < 1
            or type(bootstrap_samples) is not int or bootstrap_samples < 0
            or type(seed) is not int or type(settings["figures"]) is not bool):
        raise ValueError("Invalid analysis configuration")

    scenes = index_records(read_json(batch / "raw_config/scene.json"), "scene", "scene_id")
    context = (config.get("scoring") or {}).get("context", {})
    scenes = {sid: scene_metadata(scene, context) for (sid,), scene in scenes.items()}
    checked = index_records(read_json(batch / "scene_checking.json"), "check", "scene_id", "call_id")
    tokens = index_records(config.get("input_token_counts", []), "token record", "scene_id", "call_id")
    llm = config.get("llm") or {}
    batch_model = llm.get("model")
    rows = [make_row(check, scenes.get(sid), tokens.get((sid, cid)), batch_model)
            for (sid, cid), check in checked.items()]

    call_coverage = None
    repeats = llm.get("repeats")
    if repeats is not None:
        if type(repeats) is not int or repeats < 1:
            raise ValueError("Saved llm.repeats must be a positive integer")
        repeat_ids = [f"C{repeat:04d}" for repeat in range(1, repeats + 1)]
        planned = {(sid, cid) for sid in scenes for cid in repeat_ids}
        recorded = {(sid, cid) for sid, cid in checked if cid is not None}
        missing = planned - recorded
        call_coverage = {
            "planned_calls": len(planned),
            "recorded_planned_calls": len(planned) - len(missing),
            "missing_calls": len(missing),
            "scenes_with_missing_calls": len({sid for sid, _ in missing}),
            "unplanned_calls": len(recorded - planned),
        }

    rng = Random(seed)
    dimensions, token_bins = defaultdict(list), defaultdict(list)
    for row in rows:
        if "scene_group" not in row:
            continue
        dimension, slots = row["dimension_count"], row["slot_count"]
        dimensions[dimension, slots].append(row)
        for source, key in (("api_usage", "api_input_tokens"), ("local", "local_input_tokens")):
            value = row[key]
            if value is not None:
                start = value // token_bin_width * token_bin_width
                token_bins[source, row["model"] or "", row["tokenizer"] or "", dimension, slots, start].append(row)

    result = {
        "experiment_id": config.get("experiment_id") or batch.name,
        "model": batch_model,
        "analysis_settings": settings,
        "planned_scenes": len(scenes),
        "distinct_scene_groups": len({scene["scene_group"] for scene in scenes.values()}),
        "scenes_without_check_rows": len(scenes.keys() - {sid for sid, _ in checked}),
        "call_coverage": call_coverage,
        "unmatched_token_records": len(tokens.keys() - checked.keys()),
        "token_coverage": {
            "calls_with_api_usage": sum(row["api_input_tokens"] is not None for row in rows),
            "calls_with_local_count": sum(row["local_input_tokens"] is not None for row in rows),
        },
        "overall": summarize(rows, bootstrap_samples, rng),
        "by_dimension": [
            {"dimension_count": dim, "slot_count": slots, **summarize(group, bootstrap_samples, rng)}
            for (dim, slots), group in sorted(dimensions.items())
        ],
        "by_input_tokens": [
            {"source": source, "model": model or None, "tokenizer": tokenizer or None,
             "dimension_count": dim, "slot_count": slots, "token_min": start, "token_max": start + token_bin_width - 1,
             **summarize(group, bootstrap_samples, rng)}
            for (source, model, tokenizer, dim, slots, start), group in sorted(token_bins.items())
        ],
    }
    return rows, result


def write_processed_data(batch, rows, summary):
    base_columns = [
        "scene_id", "call_id", "status", "call_status", "scene_group", "dimension_count", "slot_count",
        "model", "token_record_source", "tokenizer", "api_input_tokens", "local_input_tokens",
        "correct", "wrong_fields",
    ]
    columns = base_columns + [f"{role}_{field}" for field in FIELDS for role in ("reference", "model", "match")]
    with (batch / "processed_data.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    with (batch / "processed_data.yaml").open("w", encoding="utf-8") as stream:
        yaml.safe_dump(summary, stream, allow_unicode=True, sort_keys=False)
