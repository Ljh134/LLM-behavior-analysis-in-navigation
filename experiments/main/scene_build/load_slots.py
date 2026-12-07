"""Load the slot catalog and the independently maintained prompt pool."""

import hashlib
import json
import math
from pathlib import Path

from .observation_sources import SOURCE_LABELS

CHANNELS = ("M", "R", "T", "A", "C")

ROOT = Path(__file__).resolve().parents[2]


def project_path(value):
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)


def validate_vector(vector, initial=False):
    if (not isinstance(vector, list) or len(vector) != 4
            or any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in vector)):
        raise ValueError("Expected a finite nonnegative SLBU vector")
    if initial and vector[3] not in (0, 0.25, 0.5, 0.75):
        raise ValueError("Initial U must be 0, 0.25, 0.5 or 0.75")


def load_slots(path):
    slots, options, dimensions = {}, {}, set()
    for dimension in read_json(project_path(path))["dimensions"]:
        did = dimension["id"]
        if did in dimensions:
            raise ValueError(f"Duplicate dimension: {did}")
        dimensions.add(did)
        for slot in dimension["slots"]:
            sid = slot["id"]
            if sid in slots or not slot["options"]:
                raise ValueError(f"Duplicate or empty slot: {sid}")
            if slot.get("observer", "visible") not in SOURCE_LABELS:
                raise ValueError(f"Unknown observer for slot {sid}")
            slots[sid] = dict(slot, dimension=did)
            for option in slot["options"]:
                oid = option["id"]
                if oid in options:
                    raise ValueError(f"Duplicate option: {oid}")
                if not option["effects"]:
                    raise ValueError(f"Missing explicit matrix: {oid}")
                for effect in option["effects"]:
                    matrix, target = effect["E"], effect["target"]
                    if list(matrix) != list(CHANNELS):
                        raise ValueError(f"Expected all five channels in M/R/T/A/C order: {oid}")
                    for channel, vector in matrix.items():
                        validate_vector(vector, initial=True)
                        if any(vector) and target.get("channel") != channel:
                            if target.get("selector") != "active_visual_conditions_in_scope" or channel not in ("M", "R", "T"):
                                raise ValueError(f"Nonzero matrix column outside target: {oid}/{channel}")
                    if target and "selector" not in target:
                        if target.get("channel") not in CHANNELS or not target.get("condition"):
                            raise ValueError(f"Invalid effect target: {oid}")
                    elif "selector" in target and target["selector"] != "active_visual_conditions_in_scope":
                        raise ValueError(f"Unknown selector: {oid}")
                if any(type(v) not in (int, float) or v not in (0, 1) for v in option["state_updates"].values()):
                    raise ValueError(f"Invalid state update: {oid}")
                options[oid] = dict(option, slot=sid)
    if not slots:
        raise ValueError("Empty slot catalog")
    return slots, options


def load_prompts(path, options):
    """Pool schema: tokenizer, language, prompts[{id, option, text, tokens}]."""
    pool = read_json(project_path(path))
    if not pool.get("tokenizer") or not pool.get("language"):
        raise ValueError("Prompt pool requires tokenizer and language")
    prompts = {}
    for entry in pool["prompts"]:
        if (not isinstance(entry["id"], str) or not entry["id"]
                or entry["id"] in prompts or entry["option"] not in options
                or not isinstance(entry["text"], str) or not entry["text"].strip()
                or type(entry["tokens"]) is not int or entry["tokens"] < 1):
            raise ValueError(f"Invalid prompt entry: {entry.get('id')}")
        prompts[entry["id"]] = entry
    return pool, prompts
