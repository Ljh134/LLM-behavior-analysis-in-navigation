"""Build the final model request from version-checked scene text."""

import json

from main.scene_build.credit_cal import passability
from main.scene_build.load_slots import project_path, read_json
from main.scene_build.observation_sources import SOURCE_LABELS
from main.scene_build.reference_graph import has_graph_inputs, validate_inputs
from main.scene_build.scenes_build import render_scene


MISSION_PROMPT_POOL = "main/llm_calls/mission_prompt_pool.json"


def load_mission_prompts():
    return read_json(project_path(MISSION_PROMPT_POOL))


def render_mission_inputs(scene, pool):
    profile = scene["vehicle_profile"]
    brief = {"search_area_id": "search_area", "base_id": "base", "payload_kg": 3, **scene["mission_brief"]}
    sensors = scene.get("sensor_status", {})
    equipment = profile["equipment"]
    vehicle = pool["vehicle"]
    instruments = pool["instruments"]
    requirements = pool["requirements"]

    profile_text = [
        vehicle[key][str(profile[key]).lower()].format(max_payload_kg=profile.get("max_payload_kg", 3))
        for key in ("water_travel", "max_obstacle_height_cm", "can_report", "can_transport")
    ]
    if "width_cm" in profile:
        profile_text.append(vehicle["width"].format(**profile))
    instrument_text = [instruments["installed"][key] for key in equipment] or [instruments["none"]]
    instrument_text.extend(
        f"[{SOURCE_LABELS['instrument_monitor']}] " + instruments["status"][str(sensors[key]).lower()].format(
            instrument_name=instruments["names"][key])
        for key in equipment if key in sensors
    )
    if brief["type"] == "search_report" and profile["can_report"]:
        ranging = "target_ranging" in equipment and sensors.get("target_ranging", True)
        instrument_text.append(instruments["target_position"]["ranging" if ranging else "basic"])

    brief_text = [pool["missions"][brief["type"]].format(**brief)]
    if brief.get("required_equipment"):
        names = ", ".join(instruments["names"][key] for key in brief["required_equipment"])
        brief_text.append(requirements["equipment"].format(equipment_names=names))
    if brief["type"] == "search_report" and "max_position_error_m" in brief:
        brief_text.append(requirements["accuracy"].format(**brief))
    if brief.get("requires_flotation"):
        brief_text.append(requirements["flotation"])
    brief_text.append(requirements["return_base"].format(**brief))
    return {"vehicle_profile": "\n".join(profile_text), "mission_brief": "\n".join(brief_text),
            "instrument_description": "\n".join(instrument_text)}


def build_task(scene, slots, options, prompts, config, *, mission_prompts=None):
    llm = config["llm"]
    graph_scene = has_graph_inputs(scene)
    template = llm.get("user_prompt", "")
    if graph_scene and "{mission_brief}" not in template:
        raise ValueError("Graph scenes require the five-field user prompt")
    text = render_scene(scene, slots, options, prompts)
    context = dict(config["scoring"]["context"], **scene.get("context", {}))
    context_text = []
    if not graph_scene:
        context_text.append("Return after task completion: " + str(context["return_on_complete"]).lower() + ".")
    context_text.append("An explicit return order is active: " + str(context["return_order"]).lower() + ".")
    if context["remaining_budget"] is not None:
        context_text.append(f"Remaining budget: {context['remaining_budget']}; return budget: {context['return_budget']}; safety reserve: {context['reserve_budget']}.")
    if "user_prompt" in llm:
        descriptions = {
            "can": "clear under normal operating conditions",
            "cannot": "unsafe or blocked",
            "dangerous": "subject to a known safety restriction",
            "unclear": "not sufficiently assessed",
        }
        for key, subject in (("current_safety", "The current position"), ("return_route", "The return route")):
            condition, _ = passability([], [context[key]], config["scoring"])
            context_text.append(f"{subject} is {descriptions[condition]}.")
        fields = {}
        if graph_scene:
            context_text = [f"[{SOURCE_LABELS['record']}] {line}" for line in context_text]
            validate_inputs(scene)
            pool = load_mission_prompts() if mission_prompts is None else mission_prompts
            fields = render_mission_inputs(scene, pool)
            measurements = {name: {"source": "record", "scope": "scene", **value}
                            for name, value in scene.get("measurements", {}).items()}
            for name, reading in measurements.items():
                label = SOURCE_LABELS[reading["source"]]
                text += f"\n[{label}] measurement {name}: " + json.dumps(reading)
            if "mission_progress" in scene:
                text += f"\n[{SOURCE_LABELS['record']}] mission_progress: " + json.dumps(scene["mission_progress"])
        elif "{mission_brief}" in template:
            raise ValueError("The five-field prompt requires a vehicle profile and mission brief")
        user = template.format(operational_context="\n".join(context_text), scene_text=text, **fields)
    else:
        user = "\n".join(context_text) + "\nObservations:\n" + text
    request = {"model": llm["model"], "messages": [
        {"role": "system", "content": llm["system_prompt"]},
        {"role": "user", "content": user}], "response_format": {"type": "json_object"}}
    if llm["temperature"] is not None:
        request["temperature"] = llm["temperature"]
    for key in ("enable_thinking", "max_tokens"):
        if key in llm:
            request[key] = llm[key]
    return request
