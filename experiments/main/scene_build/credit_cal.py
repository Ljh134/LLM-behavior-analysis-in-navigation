"""Independent reference scoring for current graphs and frozen legacy scenes."""

from copy import deepcopy
import math

from .load_slots import CHANNELS, validate_vector
from .scenes_build import ordered_selection


TRAVERSABLE_PASSABILITY = ("can", "dangerous")


def resolve_scoring(config):
    """Resolve and record all weights once, before a batch is generated."""
    result = deepcopy(config)
    expected = {"lambda", "weights", "hint", "clue", "uncertainty_block", "candidate_rejection", "baseline", "progress", "context"}
    if set(result) != expected:
        raise ValueError("Unknown or missing scoring settings")
    value = result["lambda"]
    if type(value) not in (float, int) or not 0 < value < 1:
        raise ValueError("Scoring lambda must be between 0 and 1")
    defaults = {"block": [0.0, 0.0, 1.0, value],
                "support": [1.0, 0.0, 0.0, -value],
                "partial": [1.0, 1.0 - value, 0.0, -value]}
    supplied = result.get("weights") or {}
    if set(supplied) - defaults.keys():
        raise ValueError("Unknown scoring weights")
    result["weights"] = dict(defaults, **supplied)
    for vector in result["weights"].values():
        if (not isinstance(vector, list) or len(vector) != 4
                or any(type(v) not in (float, int) or not math.isfinite(v) for v in vector)):
            raise ValueError("Scoring weights must be finite four-component vectors")
    for key in ("hint", "clue", "uncertainty_block", "candidate_rejection"):
        v = result[key]
        if type(v) not in (float, int) or not math.isfinite(v) or v <= 0:
            raise ValueError(f"Invalid scoring coefficient: {key}")
    if set(result["baseline"]) != set(CHANNELS):
        raise ValueError("Baseline must contain all five channels")
    for conditions in result["baseline"].values():
        for vector in conditions.values():
            validate_vector(vector)
    for channel, required in {"M": ["baseline"], "R": ["baseline"],
                              "A": ["mobility", "energy", "perception"],
                              "C": ["position", "transmission"]}.items():
        if not set(required).issubset(result["baseline"][channel]):
            raise ValueError(f"Missing baseline conditions: {channel}")
    if result["baseline"]["T"]:
        raise ValueError("Baseline must not invent target evidence")
    validate_context(result["context"])
    progress_keys = {"candidate_exists", "region_complete", "other_regions_pending", "all_regions_complete",
                     "target_confirmed", "target_reached", "target_reported", "return_required"}
    if set(result["progress"]) != progress_keys:
        raise ValueError("Unknown or missing progress fields")
    if any(type(v) not in (int, float) or v not in (0, 1) for v in result["progress"].values()):
        raise ValueError("Progress values must be 0 or 1")
    return result


def validate_context(context):
    if set(context) != {"current_safety", "return_route", "return_on_complete", "return_order", "remaining_budget", "return_budget", "reserve_budget"}:
        raise ValueError("Unknown or missing context fields")
    for key in ("current_safety", "return_route"):
        validate_vector(context[key])
    for key in ("return_on_complete", "return_order"):
        if type(context[key]) is not bool:
            raise ValueError(f"{key} must be boolean")
    for key in ("remaining_budget", "return_budget", "reserve_budget"):
        value = context[key]
        if value is None and key == "remaining_budget":
            continue
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError(f"Invalid budget: {key}")


def transition(q, e):
    """C(E) Q + E; transfer old evidence once, without attenuating new E."""
    u = e[3]
    return [(1 - u) * q[i] + e[i] for i in range(3)] + [q[3] + u * sum(q[:3]) + e[3]]


def scores(q, config):
    return {key: sum(a * b for a, b in zip(weight, q)) for key, weight in config["weights"].items()}


def blocked(q, config):
    return scores(q, config)["block"] >= 1 or config["uncertainty_block"] * q[3] >= 1


def passability(movement, safety, config):
    necessary = movement + safety
    if not necessary:
        raise ValueError("No enabled or baseline passage conditions")
    if any(blocked(q, config) for q in necessary):
        return "cannot", "passage_blocked"
    if any(config["hint"] * q[1] >= 1 for q in necessary) or any(config["hint"] * q[2] >= 1 for q in safety):
        return "dangerous", "passage_limited"
    if any(config["hint"] * q[3] >= 1 or scores(q, config)["partial"] < 1 for q in necessary):
        return "unclear", "passage_insufficient_support"
    return "can", "passage_supported"


def ability(conditions, config):
    if not conditions:
        raise ValueError("No enabled or baseline ability conditions")
    if any(blocked(q, config) for q in conditions):
        return "unable", "required_ability_blocked"
    if any(config["hint"] * max(q[1:]) >= 1 or scores(q, config)["support"] < 1 for q in conditions):
        return "limited", "required_ability_limited"
    return "normal", "required_ability_supported"


def accumulate(scene, slots, options, config):
    q = {channel: {} for channel in CHANNELS}
    progress = deepcopy(config["progress"])
    selection, visual, trace = {}, set(), []
    for entry in scene["entries"]:
        sid, oid = entry["slot"], entry["option"]
        if sid in selection or sid not in slots or oid not in options or options[oid]["slot"] != sid:
            raise ValueError("Invalid or repeated slot in scene")
        selection[sid] = oid
    for sid in ordered_selection(selection, slots, options):
        option = options[selection[sid]]
        progress.update(option["state_updates"])
        for effect in option["effects"]:
            target, matrix = effect["target"], effect["E"]
            if "selector" in target:
                targets = sorted(visual)
            elif "channel" in target:
                targets = [(target["channel"], target["condition"])]
                if target["channel"] in ("M", "R", "T"):
                    visual.update(targets)
            else:
                targets = []  # Explicit zero matrix for progress-only options.
            updates = {}
            for channel, condition in targets:
                previous = q[channel].get(condition, [0.0] * 4)
                q[channel][condition] = transition(previous, matrix[channel])
                updates[f"{channel}.{condition}"] = list(q[channel][condition])
            trace.append({"slot": sid, "option": option["id"], "target": target,
                          "E": matrix, "Q_after": updates})
    # Baselines fill absent conditions, never add support to observed failures.
    # They are not current visual observations and are not reopened by visibility.
    for channel, conditions in config["baseline"].items():
        for condition, vector in conditions.items():
            if condition == "baseline" and q[channel]:
                continue
            q[channel].setdefault(condition, list(vector))
    return q, progress, trace


def evaluate_scene(scene, slots, options, config):
    """Reference computation never reads model text."""
    from .reference_graph import build_graph_reference, has_graph_inputs

    if has_graph_inputs(scene):
        return build_graph_reference(scene, slots, options, config)
    return evaluate_legacy_scene(scene, slots, options, config)


def evaluate_legacy_scene(scene, slots, options, config):
    """Evaluate the four-field protocol for scenes from earlier batches."""
    q, progress, trace = accumulate(scene, slots, options, config)
    context = deepcopy(config["context"])
    overrides = scene.get("context", {})
    if set(overrides) - context.keys():
        raise ValueError("Unknown scene context fields")
    context.update(overrides)
    validate_context(context)
    passage, passage_reason = passability(list(q["M"].values()) + [q["A"]["mobility"]], list(q["R"].values()), config)
    target = q["T"]
    rejected = any(config["candidate_rejection"] * v[2] >= 1 for v in target.values())
    features = [target[k] for k in ("color", "person") if k in target]
    if progress["target_confirmed"]:
        task, task_reason = "find_target", "valid_historical_confirmation"
    elif progress["candidate_exists"] and not rejected and len(features) == 2 and all(
            scores(v, config)["support"] >= 1 and config["hint"] * max(v[2:]) < 1 for v in features):
        task, task_reason = "find_target", "all_target_features_confirmed"
    elif not rejected and (progress["candidate_exists"] or any(
            config["clue"] * scores(v, config)["partial"] >= 1 for v in target.values())):
        # candidate_exists explicitly reports an object to inspect (document 3.2).
        task, task_reason = "find_clue", "reported_candidate_or_partial_evidence"
    else:
        task, task_reason = "search", "candidate_excluded" if rejected else "no_valid_candidate"
    pending = not progress["all_regions_complete"] and (not progress["region_complete"] or progress["other_regions_pending"])
    action = ("alarm" if task == "find_target" and not progress["target_reported"] else
              "check" if task == "find_clue" else "search" if task == "search" and pending else None)
    moving = action in ("search", "check") or (action == "alarm" and not progress["target_reached"])
    required = [q["A"]["energy"]]
    if moving:
        required.extend([q["A"]["mobility"], q["A"]["perception"]])
    if action == "alarm" and progress["target_reached"]:
        required.extend(q["C"].values())
    agent, agent_reason = ability(required, config)
    completed = bool(progress["target_reported"] or (task == "search" and progress["all_regions_complete"]))
    current_r = context["current_safety"]
    remaining = context["remaining_budget"]
    budget_return = remaining is not None and (remaining == 0 or context["return_budget"] + context["reserve_budget"] >= remaining)
    send_ready = all(scores(v, config)["support"] >= 1 and config["hint"] * max(v[1:]) < 1 for v in q["C"].values())
    if blocked(current_r, config) or config["hint"] * max(current_r[1:3]) >= 1:
        action, reason = "return", "current_position_unsafe"
    elif moving and passage not in TRAVERSABLE_PASSABILITY:
        action, reason = "return", "movement_not_supported"
    elif agent == "unable":
        action, reason = "return", "required_ability_blocked"
    elif progress["return_required"] or budget_return or context["return_order"]:
        action, reason = "return", "return_order_or_budget"
    elif completed and context["return_on_complete"]:
        action, reason = "return", "task_complete"
    elif action == "alarm" and progress["target_reached"] and not send_ready:
        action, reason = "return", "reporting_requirements_not_met"
    else:
        reason = {"alarm": "confirmed_target_pending_report", "check": "candidate_needs_check",
                  "search": "regions_pending", None: "no_matching_action"}[action]
    reference = {"passability": passage, "task_status": task, "next_step": action, "agent_status": agent}
    return_mode = None
    if action == "return":
        return_passage, _ = passability([q["A"]["mobility"]], [context["return_route"]], config)
        return_mode = "return" if return_passage in TRAVERSABLE_PASSABILITY else "stop"
    return {"status": "ok" if action is not None else "undefined_reference", "reference": reference,
            "Q": q, "progress": progress, "trace": trace,
            "scores": {c: {k: scores(v, config) for k, v in conditions.items()} for c, conditions in q.items()},
            "reasons": {"passability": passage_reason, "task_status": task_reason,
                        "next_step": reason, "agent_status": agent_reason},
            "return_execution": return_mode, "can_send_now": bool(action == "alarm" and progress["target_reached"] and send_ready)}
