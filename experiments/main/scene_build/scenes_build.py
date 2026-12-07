"""Sample unique slot combinations, then select length-controlled wording.

Adapted from the legacy C prompt_generator.enumerate_combinations and
KC native_composite._selection/_records/sample_c: keep selections separate
from wording, use local RNGs, and never count paraphrases as new scenes.
"""

from bisect import bisect_right
from itertools import combinations
from math import prod
from random import Random

from .observation_sources import observation_sources, source_prefix


def dimension_set(value, size, allowed, name):
    if value is None:
        return None
    if (not isinstance(value, list) or len(value) != size
            or any(type(item) not in (int, str) or item not in allowed for item in value)
            or len(set(value)) != size):
        raise ValueError(f"{name} must contain {size} distinct catalog dimension IDs")
    return set(value)


def field_filter(config, slots, options, catalog_dimensions):
    selection = config.get("dimension_selection", {"mode": "total"})
    if not isinstance(selection, dict):
        raise ValueError("dimension_selection must be a mapping")
    mode = selection.get("mode", "total")
    if mode == "total" and not selection.keys() - {"mode"}:
        return None, None, None
    if mode != "field_total" or selection.keys() - {
            "mode", "field", "field_dimension_count", "related_dimensions", "max_candidates"}:
        raise ValueError("Use dimension_selection.mode total or field_total with its field settings")

    from main.result_check.result_check import OUTPUTS
    from .credit_cal import evaluate_scene, resolve_scoring
    from .field_dimensions import related_dimensions

    field = selection.get("field")
    count = selection.get("field_dimension_count")
    if not isinstance(field, str) or field not in OUTPUTS:
        raise ValueError(f"dimension_selection.field must be one of {', '.join(OUTPUTS)}")
    if type(count) is not int or not 0 <= count <= config["dimension_count"]:
        raise ValueError("Require 0 <= field_dimension_count <= dimension_count")
    if not {"vehicle_profile", "mission_brief"} <= config.keys():
        raise ValueError("Field dimension selection requires the structured mission reference graph")
    exact = dimension_set(selection.get("related_dimensions"), count, catalog_dimensions, "related_dimensions")
    budget = selection.get("max_candidates", max(10000, 50 * config["scene_count"]))
    if type(budget) is not int or budget < config["scene_count"]:
        raise ValueError("max_candidates must be an integer at least as large as scene_count")
    scoring = resolve_scoring(config["scoring"])

    def check(scene, total):
        reference = evaluate_scene(scene, slots, options, scoring)
        if reference["status"] != "ok":
            return None
        relevant = related_dimensions(field, scene, slots, reference, scoring)
        if len(relevant) != count or (exact is not None and relevant != exact):
            return None
        filler = total - relevant
        expected = reference["reference"][field]
        # Verify that the selected label and its applicable dimensions survive
        # removal of each filler dimension and removal of the entire filler set.
        removals = [{dimension} for dimension in filler]
        if len(filler) > 1:
            removals.append(filler)
        for removed in removals:
            core = dict(scene, entries=[entry for entry in scene["entries"]
                                        if slots[entry["slot"]]["dimension"] not in removed])
            core_reference = evaluate_scene(core, slots, options, scoring)
            if (core_reference["reference"][field] != expected
                    or related_dimensions(field, core, slots, core_reference, scoring) != relevant):
                return None
        return {
            "field": field,
            "field_dimension_count": count,
            "related_dimensions": [d for d in catalog_dimensions if d in relevant],
            "unrelated_dimensions": [d for d in catalog_dimensions if d in filler],
        }

    return check, exact, budget


def ordered_selection(selection, slots, options):
    """Ordinary facts, local uncertain facts, then observation modifiers.

    This order is shared by rendering and future scoring. It does not change
    the effect targets or turn local uncertainty into a global modifier.
    """
    def stage(sid):
        option = options[selection[sid]]
        if slots[sid]["stage"] == "observation":
            return 2
        return int(any(vector[3] > 0 for effect in option["effects"] for vector in effect["E"].values()))
    return sorted(selection, key=lambda sid: (stage(sid), list(slots).index(sid)))


def generate_scenes(slots, options, prompts, config):
    """Sample unique scenes and return the structural candidate capacity."""
    count, size, dimensions = (config[k] for k in ("scene_count", "slot_count", "dimension_count"))
    for key in ("scene_count", "slot_count", "dimension_count", "seed"):
        if type(config[key]) is not int:
            raise ValueError(f"{key} must be an integer")
    if count < 1 or not 1 <= dimensions <= size <= len(slots):
        raise ValueError("Require scene_count > 0 and 1 <= dimension_count <= slot_count <= catalog size")
    catalog_dimensions = tuple(dict.fromkeys(slot["dimension"] for slot in slots.values()))
    total_dimensions = dimension_set(config.get("total_dimensions"), dimensions, catalog_dimensions, "total_dimensions")
    check_field, required_dimensions, budget = field_filter(config, slots, options, catalog_dimensions)
    if total_dimensions is not None and required_dimensions is not None and not required_dimensions <= total_dimensions:
        raise ValueError("related_dimensions must be included in total_dimensions")
    fixed = config["fixed_options"]
    if not isinstance(fixed, dict):
        raise ValueError("fixed_options must be a slot-to-option mapping")
    for sid, oid in fixed.items():
        if sid not in slots or oid not in options or options[oid]["slot"] != sid:
            raise ValueError(f"Invalid fixed option: {sid}={oid}")
    # Enumerate at most 2**12 slot sets; decode option products only on demand.
    groups, ends, capacity = [], [], 0
    for ids in combinations(slots, size):
        included = {slots[s]["dimension"] for s in ids}
        if not set(fixed).issubset(ids) or len(included) != dimensions:
            continue
        if (total_dimensions is not None and included != total_dimensions
                or required_dimensions is not None and not required_dimensions <= included):
            continue
        choices = [[fixed[s]] if s in fixed else [o["id"] for o in slots[s]["options"]] for s in ids]
        capacity += prod(map(len, choices))
        groups.append((ids, choices))
        ends.append(capacity)
    if count > capacity:
        raise ValueError(f"Requested {count} unique scenes; available capacity is {capacity}")

    eligible = {}
    if not config["structure_only"]:
        low, high = config["token_min"], config["token_max"]
        if type(low) is not int or type(high) is not int or not 1 <= low <= high:
            raise ValueError("Require 1 <= token_min <= token_max")
        for prompt in prompts.values():
            if low <= prompt["tokens"] <= high:
                eligible.setdefault(prompt["option"], []).append(prompt["id"])
        required = {oid for _, choices in groups for choice in choices for oid in choice}
        missing = sorted(required - eligible.keys())
        if missing:
            raise ValueError(f"No prompts in token range [{low}, {high}] for: {', '.join(missing)}")

    scene_rng, text_rng = Random(config["seed"]), Random(config["seed"])
    scenes = []
    limit = count if check_field is None else min(capacity, budget)
    for rank in scene_rng.sample(range(capacity), limit):
        group_index = bisect_right(ends, rank)
        ids, choices = groups[group_index]
        offset = rank - (ends[group_index - 1] if group_index else 0)
        selection = {}
        for sid, choice in zip(reversed(ids), reversed(choices)):
            offset, position = divmod(offset, len(choice))
            selection[sid] = choice[position]
        entries = [{"slot": sid, "option": selection[sid], "input_prompt": None}
                   for sid in ordered_selection(selection, slots, options)]
        scene = {"scene_id": f"S{len(scenes) + 1:06d}", "dimension": dimensions, "entries": entries}
        scene.update({key: config[key] for key in ("vehicle_profile", "mission_brief") if key in config})
        scene.update({key: config[key] for key in ("measurements", "sensor_status", "mission_progress") if config.get(key)})
        if check_field is not None:
            included = {slots[sid]["dimension"] for sid in ids}
            details = check_field(scene, included)
            if details is None:
                continue
            scene["dimension_details"] = dict(details, total_dimensions=[d for d in catalog_dimensions if d in included])
        if not config["structure_only"]:
            for entry in entries:
                entry["input_prompt"] = text_rng.choice(eligible[entry["option"]])
            render_scene(scene, slots, options, prompts)
        scenes.append(scene)
        if len(scenes) == count:
            break
    if len(scenes) != count:
        exhaustion = "Entire candidate space searched." if limit == capacity else (
            f"Search stopped at max_candidates; {capacity - limit} structural candidates remain.")
        raise ValueError(f"Found {len(scenes)}/{count} matching field/total dimension scenes after checking "
                         f"{limit} candidates. {exhaustion}")
    return scenes, capacity


def render_scene(scene, slots, options, prompts):
    """Rebuild text from IDs; callers must first verify the recorded versions."""
    selection, texts = {}, []
    for entry in scene["entries"]:
        sid, oid = entry["slot"], entry["option"]
        if sid in selection or sid not in slots or oid not in options or options[oid]["slot"] != sid:
            raise ValueError("Invalid scene selection")
        prompt = prompts.get(entry["input_prompt"])
        if prompt is None or prompt["option"] != oid:
            raise ValueError(f"Missing or mismatched prompt for {oid}")
        selection[sid] = oid
        if "vehicle_profile" in scene:
            prefix = source_prefix(observation_sources(entry, slots[sid], options[oid]))
            scope = f" [scope={entry['scope']}]" if "scope" in entry else ""
            texts.append(f"{prefix}{scope} {prompt['text']}")
            continue
        context = ", ".join(f"{key}={entry[key]}" for key in ("source", "scope", "effect_sources") if key in entry)
        texts.append(f"[{context}] {prompt['text']}" if context else prompt["text"])
    if list(selection) != ordered_selection(selection, slots, options):
        raise ValueError("Scene order differs from the generation rule")
    return "\n".join(texts)
