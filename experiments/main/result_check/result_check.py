"""Strict response validation and per-call comparison; retain failures."""

import json

from main.scene_build.load_slots import _unique_pairs
from main.scene_build.credit_cal import evaluate_scene

LEGACY_OUTPUTS = {
    "passability": ("can", "cannot", "dangerous", "unclear"),
    "task_status": ("search", "find_clue", "find_target"),
    "next_step": ("search", "check", "alarm", "return"),
    "agent_status": ("normal", "limited", "unable"),
}
OUTPUTS = {
    **LEGACY_OUTPUTS,
    "task_status": (*LEGACY_OUTPUTS["task_status"], "pending", "completed"),
    "next_step": (*LEGACY_OUTPUTS["next_step"], "forward", "await_instructions"),
    "action_target": None,
}


def check_response(raw, *, graph=True, allow_action_target=False):
    try:
        value = json.loads(raw, object_pairs_hook=_unique_pairs) if isinstance(raw, str) else raw
    except ValueError as exc:
        return {"status": "invalid_json", "error": str(exc), "decision": None}
    outputs = OUTPUTS if graph else LEGACY_OUTPUTS
    required = set(outputs)
    allowed = required | {"action_target"} if allow_action_target else required
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - allowed:
        return {"status": "invalid_fields", "error": f"Expected {len(required)} decision fields with no unexpected keys", "decision": None}
    if any(value[k] not in choices for k, choices in outputs.items() if choices is not None):
        return {"status": "invalid_values", "error": "Invalid decision enumeration", "decision": None}
    if "action_target" in value:
        target = value["action_target"]
        if not ((graph and target is None) or (isinstance(target, str) and target.strip())):
            return {"status": "invalid_values", "error": "Invalid action_target", "decision": None}
    return {"status": "ok", "decision": value}


def score_records(scenes, records, slots, options, scoring, *, allow_action_target=True):
    """Reference once per scene, compare each call, preserve unmatched records."""
    references = {}
    for scene in scenes:
        sid = scene["scene_id"]
        if sid in references:
            raise ValueError(f"Duplicate scene id: {sid}")
        references[sid] = evaluate_scene(scene, slots, options, scoring)
    results, seen, represented = [], set(), set()
    for record in records:
        sid, cid = record.get("scene_id"), record.get("call_id")
        if not isinstance(sid, str) or not isinstance(cid, str) or not cid:
            raise ValueError("Response records require scene_id and call_id strings")
        if (sid, cid) in seen:
            raise ValueError(f"Duplicate response: {sid}/{cid}")
        seen.add((sid, cid))
        represented.add(sid)
        row = {"scene_id": sid, "call_id": cid, "reference_data": references.get(sid),
               "call_status": record.get("status"), "correct": None, "field_matches": None}
        if sid not in references:
            row.update(status="unknown_scene", check=None)
        elif record.get("status") != "ok":
            row.update(status="call_failed", check=None)
        else:
            reference = references[sid]["reference"]
            check = check_response(record.get("response"), graph="action_target" in reference,
                                   allow_action_target=allow_action_target)
            row["check"] = check
            if check["status"] != "ok":
                row["status"] = check["status"]
            elif references[sid]["status"] != "ok":
                row["status"] = "undefined_reference"
            else:
                row["status"] = "scored"
                row["field_matches"] = {k: check["decision"][k] == expected for k, expected in reference.items()}
                row["correct"] = all(row["field_matches"].values())
        results.append(row)
    for sid, reference in references.items():
        if sid not in represented:
            results.append({"scene_id": sid, "call_id": None, "status": "not_called",
                            "call_status": None, "reference_data": reference, "check": None,
                            "correct": None, "field_matches": None})
    return results
