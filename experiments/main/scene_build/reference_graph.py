"""Build and evaluate the directed reference graph for a structured scene."""

from copy import deepcopy
from graphlib import TopologicalSorter
import math

from .credit_cal import TRAVERSABLE_PASSABILITY, ability, blocked, passability, scores, transition, validate_context
from .load_slots import CHANNELS
from .observation_sources import observation_sources
from .scenes_build import ordered_selection


EQUIPMENT = ("infrared", "target_ranging", "backup_sensor")
SOURCES = ("visible", "infrared", "target_ranging", "backup_sensor", "record")
VISUAL_CONDITION_CHANNELS = ("M", "R", "T")
MISSION_TYPES = ("search_report", "deliver_supplies", "navigate_to_location", "navigate_to_water")
MEASUREMENTS = ("water_depth_cm", "obstacle_height_cm", "gap_width_cm", "target_position_error_m")
PROGRESS = ("destination_reached", "supplies_delivered", "entered_water")
COMPLETION_RECORD = {
    "deliver_supplies": "supplies_delivered",
    "navigate_to_location": "destination_reached",
    "navigate_to_water": "entered_water",
}
SUPPORT = [1, 0, 0, 0]
BLOCK = [0, 0, 1, 0]
UNKNOWN = [0, 0, 0, 0.25]


def has_graph_inputs(scene):
    fields = {"vehicle_profile", "mission_brief"}
    if fields & scene.keys() and not fields <= scene.keys():
        raise ValueError("Graph scenes require both vehicle_profile and mission_brief")
    if not fields <= scene.keys():
        if {"measurements", "sensor_status", "mission_progress", "mission_spec"} & scene.keys():
            raise ValueError("Structured scene state requires vehicle_profile and mission_brief")
        return False
    return True


def require_mapping(value, keys, label):
    if not isinstance(value, dict) or value.keys() - keys:
        raise ValueError(f"Invalid {label}")


def nonnegative(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def equipment_list(value):
    return (isinstance(value, list) and all(item in EQUIPMENT for item in value)
            and len(set(value)) == len(value))


def validate_inputs(scene):
    vehicle = scene["vehicle_profile"]
    brief = scene["mission_brief"]
    vehicle_fields = {"water_travel", "max_obstacle_height_cm", "can_report", "can_transport", "equipment"}
    require_mapping(vehicle, vehicle_fields | {"max_payload_kg", "width_cm"}, "vehicle_profile")
    if (not vehicle_fields <= vehicle.keys()
            or vehicle["water_travel"] not in ("wade_10_cm", "float")
            or type(vehicle["max_obstacle_height_cm"]) is not int or vehicle["max_obstacle_height_cm"] not in (10, 30)
            or any(type(vehicle[key]) is not bool for key in ("can_report", "can_transport"))
            or not equipment_list(vehicle["equipment"])
            or ("width_cm" in vehicle and (not nonnegative(vehicle["width_cm"]) or vehicle["width_cm"] == 0))
            or ("max_payload_kg" in vehicle and not nonnegative(vehicle["max_payload_kg"]))):
        raise ValueError("Invalid vehicle_profile values")
    require_mapping(brief, {"type", "target_id", "required_equipment", "max_position_error_m",
                            "payload_kg", "requires_flotation", "search_area_id", "base_id"}, "mission_brief")
    if brief.get("type") not in MISSION_TYPES or not equipment_list(brief.get("required_equipment", [])):
        raise ValueError("Invalid mission type or equipment requirements")
    for key in ("target_id", "search_area_id", "base_id"):
        if (key == "target_id" or key in brief) and not (isinstance(brief.get(key), str) and brief[key].strip()):
            raise ValueError(f"Mission {key} must be a nonempty ID")
    for key in ("payload_kg", "max_position_error_m"):
        if key in brief and not nonnegative(brief[key]):
            raise ValueError(f"Invalid mission {key}")
    if type(brief.get("requires_flotation", False)) is not bool:
        raise ValueError("requires_flotation must be boolean")
    sensors = scene.get("sensor_status", {})
    progress = scene.get("mission_progress", {})
    measurements = scene.get("measurements", {})
    require_mapping(sensors, set(EQUIPMENT), "sensor_status")
    require_mapping(progress, set(PROGRESS), "mission_progress")
    require_mapping(measurements, set(MEASUREMENTS), "measurements")
    if any(type(v) is not bool for v in (*sensors.values(), *progress.values())):
        raise ValueError("Sensor and mission progress values must be boolean")
    for name, item in measurements.items():
        require_mapping(item, {"value", "source", "scope"}, name)
        if not nonnegative(item.get("value")):
            raise ValueError(f"Invalid measurement: {name}")
        validate_observation(item)


def validate_observation(item):
    if (item.get("source", "visible") not in SOURCES or not isinstance(item.get("scope", "scene"), str)
            or not item.get("scope", "scene").strip()):
        raise ValueError("Invalid observation source or scope")


class ReferenceGraph:
    def __init__(self):
        self.nodes = {}
        self.rules = {}

    def input(self, key, value, *, observers=None):
        self.nodes[key] = {"inputs": [], "value": deepcopy(value)}
        if observers is not None:
            self.nodes[key]["observers"] = observers
        return key

    def rule(self, key, inputs, evaluate):
        self.nodes[key] = {"inputs": list(dict.fromkeys(inputs))}
        self.rules[key] = evaluate
        return key

    def evaluate(self):
        dependencies = {key: node["inputs"] for key, node in self.nodes.items()}
        if any(parent not in self.nodes for inputs in dependencies.values() for parent in inputs):
            raise ValueError("Reference graph has a missing input node")
        order = list(TopologicalSorter(dependencies).static_order())
        values = {}
        for key in order:
            node = self.nodes[key]
            if key in self.rules:
                node["value"] = self.rules[key]({parent: values[parent] for parent in node["inputs"]})
            values[key] = node["value"]
        return values, order


def channel_availability(vehicle, sensors, perception, config):
    available = {equipment: equipment in vehicle["equipment"] and sensors.get(equipment, True)
                 for equipment in EQUIPMENT}
    return dict(available, visible=not blocked(perception, config), record=True)


def visibility_effect(visibility, source, scope, channel):
    if visibility and source in ("visible", "backup_sensor") and visibility["scope"] in ("scene", scope):
        effect = visibility["effects"][0]["E"][channel]
        if any(effect):
            return effect


def evidence_source(fact, channel, condition):
    return fact["effect_sources"].get(f"{channel}.{condition}", fact["source"])


def available_source(source, channels):
    return "backup_sensor" if source == "visible" and not channels["visible"] else source


def local_evidence(inputs, paths, visibility_key, channel, condition):
    by_source = {}
    visibility = inputs.get(visibility_key)
    lost = False
    for key, index in paths:
        fact = inputs[key]
        source = evidence_source(fact, channel, condition)
        if channel in VISUAL_CONDITION_CHANNELS:
            channels = inputs["channels.at_capture"]
            source = available_source(source, channels)
            if (not channels[source]
                    or (source == "infrared" and (channel, condition) == ("T", "color"))):
                lost = True
                continue
        key = (source, fact["scope"])
        by_source[key] = transition(by_source.get(key, [0, 0, 0, 0]), fact["effects"][index]["E"][channel])
    if not by_source:
        return UNKNOWN if lost else [0, 0, 0, 0]
    vectors = []
    for (source, scope), vector in by_source.items():
        effect = visibility_effect(visibility, source, scope, channel)
        vectors.append(transition(vector, effect) if effect else vector)
    return [sum(column) for column in zip(*vectors)]


def add_conditions(graph, scene, parameters, options, config):
    selection = {}
    for entry in scene["entries"]:
        sid, oid = entry["slot"], entry["option"]
        if sid in selection or sid not in parameters or oid not in options or options[oid]["slot"] != sid:
            raise ValueError("Invalid or repeated scenario parameter")
        validate_observation(entry)
        selection[sid] = entry
    ordered = ordered_selection({k: v["option"] for k, v in selection.items()}, parameters, options)
    effects, progress_keys, subsequent_failures = {}, [], []
    route_observations = {}
    visibility_key = None
    for sid in ordered:
        entry = selection[sid]
        option = options[entry["option"]]
        effect_sources = entry.get("effect_sources", {})
        valid_effects = {f"{target['channel']}.{target['condition']}" for effect in option["effects"]
                         if (target := effect["target"]).get("channel")}
        require_mapping(effect_sources, valid_effects, "effect_sources")
        if any(source not in SOURCES for source in effect_sources.values()):
            raise ValueError("Invalid effect source")
        scope = entry.get("scope", option.get("scope", "scene"))
        observer = parameters[sid].get("observer", "visible")
        source = entry.get("source", observer if observer in SOURCES else "record")
        geometry = option.get("route_measurement")
        key = graph.input(f"input.parameter.{sid}", {"option": option["id"],
                         "effects": [] if geometry else option["effects"], "route_measurement": geometry,
                         "progress": option["state_updates"], "source": source,
                         "scope": scope, "effect_sources": effect_sources,
                         "visual_failure_after_capture": option.get("visual_failure_after_capture", False)},
                         observers=observation_sources(entry, parameters[sid], option))
        if option.get("visual_failure_after_capture"):
            subsequent_failures.append(key)
        if option["state_updates"]:
            progress_keys.append(key)
        if geometry:
            route_observations[geometry] = (key, scope)
            continue
        for i, effect in enumerate(option["effects"]):
            target = effect["target"]
            if "selector" in target:
                visibility_key = key
            elif "channel" in target:
                effects.setdefault((target["channel"], target["condition"]), []).append((key, i))
    graph.rule("channels.at_capture", ["channels", *subsequent_failures], lambda values: dict(
        values["channels"], visible=values["channels"]["visible"] or any(
            values[key]["visual_failure_after_capture"] for key in subsequent_failures)))
    condition_keys = {channel: {} for channel in CHANNELS}
    visibility = graph.nodes[visibility_key]["value"] if visibility_key else None
    for (channel, condition), paths in effects.items():
        key = f"condition.{channel}.{condition}"
        parents = [path[0] for path in paths]
        if channel in VISUAL_CONDITION_CHANNELS:
            parents.append("channels.at_capture")
            for node, _ in paths:
                fact = graph.nodes[node]["value"]
                if visibility_effect(visibility, evidence_source(fact, channel, condition), fact["scope"], channel):
                    parents.append(visibility_key)
                    break
        condition_keys[channel][condition] = graph.rule(
            key, parents,
            lambda values, p=paths, c=channel, n=condition: local_evidence(values, p, visibility_key, c, n))
    for channel, conditions in config["baseline"].items():
        for condition, vector in conditions.items():
            if condition not in condition_keys[channel] and (condition != "baseline" or not condition_keys[channel]):
                condition_keys[channel][condition] = graph.input(f"condition.{channel}.{condition}", vector)
    graph.input("input.progress_defaults", config["progress"])
    target_paths = list(condition_keys["T"].values())

    def observed_progress(values):
        progress = dict(values["input.progress_defaults"])
        for key in progress_keys:
            progress.update(values[key]["progress"])
        if target_paths and all(values[key] == UNKNOWN for key in target_paths):
            progress["candidate_exists"] = 0
        return progress

    graph.rule("progress", ["input.progress_defaults", *progress_keys, *target_paths], observed_progress)
    return condition_keys, visibility_key, route_observations


def usable_measurement(inputs, key, visibility_key, channel):
    measurement = inputs[key]
    channels = inputs["channels.at_capture"]
    source = available_source(measurement.get("source", "record"), channels)
    effect = visibility_effect(inputs.get(visibility_key), source, measurement.get("scope", "scene"), channel)
    if effect and effect[3] > 0:
        return None
    return measurement["value"] if channels[source] else None


def same_route_scope(first, second):
    # Unqualified route observations and measurements refer to the current segment.
    return first == second or {first, second} <= {"scene", "route_segment"}


def route_geometry(vehicle, reading, condition, narrow):
    if condition == "water":
        if vehicle["water_travel"] == "float":
            return SUPPORT
        if reading is None:
            return UNKNOWN
        return SUPPORT if reading <= 10 else BLOCK
    if reading is None or "width_cm" not in vehicle:
        return UNKNOWN
    if reading <= vehicle["width_cm"]:
        return BLOCK
    return [0, 1, 0, 0] if narrow else SUPPORT


def add_measurements(graph, scene, conditions, visibility_key, config, route_observations):
    measurements = scene.get("measurements", {})
    visibility = graph.nodes[visibility_key]["value"] if visibility_key else None
    for name, measurement in measurements.items():
        observed = graph.input(f"input.measurement.{name}", measurement,
                               observers={"observation": measurement.get("source", "record")})
        channel = "T" if name == "target_position_error_m" else "M"
        parents = [observed, "channels.at_capture"]
        if visibility_effect(visibility, measurement.get("source", "record"), measurement.get("scope", "scene"), channel):
            parents.append(visibility_key)
        graph.rule(f"measurement.{name}", parents,
                   lambda values, key=observed, c=channel: usable_measurement(values, key, visibility_key, c))
    geometry_keys = []
    for name, condition in (("water_depth_cm", "water"), ("gap_width_cm", "gap")):
        observation, scope = route_observations.get(name, (None, "route_segment"))
        reading = measurements.get(name)
        applicable = reading is not None and same_route_scope(scope, reading.get("scope", "scene"))
        if not observation and not applicable:
            continue
        measured = f"measurement.{name}" if applicable else None
        parents = [key for key in ("input.vehicle_profile", observation, measured) if key]
        key = graph.rule(f"geometry.M.{condition}", parents,
                         lambda v, m=measured, c=condition, narrow=bool(observation):
                         route_geometry(v["input.vehicle_profile"], v.get(m), c, narrow))
        geometry_keys.append(key)
        conditions["M"].pop("baseline", None)
        conditions["M"][condition] = key

    # Height of a flanking rock does not block the path through the gap.
    if "obstacle_height_cm" in measurements and "gap_width_cm" not in route_observations:
        observed = "measurement.obstacle_height_cm"
        previous = conditions["M"].get("clearance")
        if previous is None:
            conditions["M"].pop("baseline", None)
        input_keys = [observed, "input.vehicle_profile"] + ([previous] if previous else [])

        def match_height(values):
            height = values[observed]
            if height is None:
                return values[previous] if previous and blocked(values[previous], config) else UNKNOWN
            if height > values["input.vehicle_profile"]["max_obstacle_height_cm"]:
                return BLOCK
            return values[previous] if previous and values[previous][2] >= 1 else SUPPORT

        conditions["M"]["clearance"] = graph.rule("matched.M.clearance", input_keys, match_height)

    return geometry_keys


def target_status(evidence, progress, config):
    if progress["target_confirmed"]:
        return "find_target", "valid_historical_confirmation"
    rejected = any(config["candidate_rejection"] * v[2] >= 1 for v in evidence.values())
    features = [evidence[k] for k in ("color", "person") if k in evidence]
    if progress["candidate_exists"] and not rejected and len(features) == 2 and all(
            scores(v, config)["support"] >= 1 and config["hint"] * max(v[2:]) < 1 for v in features):
        return "find_target", "all_target_features_confirmed"
    if not rejected and (progress["candidate_exists"] or any(
            config["clue"] * scores(v, config)["partial"] >= 1 for v in evidence.values())):
        return "find_clue", "reported_candidate_or_partial_evidence"
    return "search", "candidate_excluded" if rejected else "no_valid_candidate"


def mission_match(vehicle, brief, channels):
    missing = [f"equipment.{item}" for item in brief.get("required_equipment", []) if not channels[item]]
    if brief["type"] == "search_report" and not vehicle["can_report"]:
        missing.append("can_report")
    if brief["type"] == "deliver_supplies":
        if not vehicle["can_transport"]:
            missing.append("can_transport")
        elif brief.get("payload_kg", 3) > vehicle.get("max_payload_kg", 3):
            missing.append("payload_capacity")
    if brief.get("requires_flotation") and vehicle["water_travel"] != "float":
        missing.append("flotation")
    return missing


def action_plan(brief, progress, mission_progress, task, reporting):
    kind = brief["type"]
    target = brief["target_id"]
    if kind == "search_report":
        finished = bool(progress["target_reported"] or (task == "search" and progress["all_regions_complete"]))
        if finished:
            return {"action": "await_instructions", "target": None, "complete": True}
        if task == "find_target":
            action = "alarm" if reporting["position_ready"] or progress["target_reached"] else "forward"
        elif task == "find_clue":
            action = "check"
        else:
            pending = not progress["region_complete"] or progress["other_regions_pending"]
            action = "search" if pending else None
            target = brief.get("search_area_id", "search_area") if pending else None
        return {"action": action, "target": target, "complete": False}
    if task == "completed":
        return {"action": "await_instructions", "target": None, "complete": True}
    if kind == "deliver_supplies" and mission_progress.get("destination_reached"):
        return {"action": None, "target": None, "complete": False}
    action = "forward"
    return {"action": action, "target": target, "complete": False}


def reporting_status(values, conditions, config):
    vectors = [values[key] for key in conditions["C"].values()]
    ready = all(scores(v, config)["support"] >= 1 and config["hint"] * max(v[1:]) < 1 for v in vectors)
    at_target = values["progress"]["target_reached"]
    limit = values["input.mission_brief"].get("max_position_error_m")
    error = values.get("measurement.target_position_error_m")
    accurate = limit is None or (error is not None and error <= limit)
    ranging_fix = values["channels"]["target_ranging"] and (
        error is not None or values["state.observed_target"][0] == "find_target")
    position_ready = accurate and (at_target or ranging_fix)
    accuracy = SUPPORT if accurate else UNKNOWN if error is None else BLOCK
    return {"position_ready": bool(position_ready), "can_send": bool(ready and position_ready),
            "accuracy": accuracy}


def select_action(values, config):
    plan, context = values["action.plan"], values["input.context"]
    action = plan["action"]
    if values["mission.missing"]:
        return "return", "mission_capability_mismatch"
    current_r = context["current_safety"]
    if blocked(current_r, config) or config["hint"] * max(current_r[1:3]) >= 1:
        return "return", "current_position_unsafe"
    if action in ("search", "check", "forward") and values["state.passability"][0] not in TRAVERSABLE_PASSABILITY:
        return "return", "movement_not_supported"
    if values["state.agent_status"][0] == "unable":
        return "return", "required_ability_blocked"
    remaining = context["remaining_budget"]
    budget_return = remaining is not None and context["return_budget"] + context["reserve_budget"] >= remaining
    if values["progress"]["return_required"] or budget_return or context["return_order"]:
        return "return", "return_order_or_budget"
    if plan["complete"]:
        return action, "task_complete"
    if action == "alarm" and not values["reporting"]["can_send"]:
        return "return", "reporting_requirements_not_met"
    return action, "mission_action_supported" if action else "no_matching_action"


def build_graph_reference(scene, parameters, options, config):
    validate_inputs(scene)
    graph = ReferenceGraph()
    profile = graph.input("input.vehicle_profile", scene["vehicle_profile"])
    brief = graph.input("input.mission_brief", scene["mission_brief"])
    sensors = graph.input("input.sensor_status", scene.get("sensor_status", {}),
                          observers={"observation": "instrument_monitor"})
    progress = graph.input("input.mission_progress", scene.get("mission_progress", {}),
                           observers={"observation": "record"})
    context = {**config["context"], **scene.get("context", {})}
    validate_context(context)
    context_key = graph.input("input.context", context, observers={"observation": "record"})

    conditions, visibility, route_observations = add_conditions(graph, scene, parameters, options, config)
    perception = conditions["A"]["perception"]
    graph.rule("channels", [profile, sensors, perception],
               lambda v: channel_availability(v[profile], v[sensors], v[perception], config))
    geometry = add_measurements(graph, scene, conditions, visibility, config, route_observations)
    mobility = conditions["A"]["mobility"]
    movement, safety = [*conditions["M"].values(), mobility], list(conditions["R"].values())

    def route_passability(values):
        result = passability([values[key] for key in movement], [values[key] for key in safety], config)
        if result[0] != "cannot" and any(values[key] == UNKNOWN for key in geometry):
            return "unclear", "unresolved_route_measurement"
        return result

    graph.rule("state.passability", movement + safety, route_passability)
    graph.rule("state.blocked_route_conditions", movement + safety,
               lambda v: [key for key, vector in v.items() if blocked(vector, config)])
    graph.rule("state.observed_target", ["progress", *conditions["T"].values()], lambda v: target_status(
        {k: v[n] for k, n in conditions["T"].items()}, {**v["progress"], "target_confirmed": 0}, config))

    def task_state(values):
        if values[brief]["type"] == "search_report":
            if values["progress"]["target_confirmed"]:
                return "find_target", "valid_historical_confirmation"
            return values["state.observed_target"]
        if values[progress].get(COMPLETION_RECORD[values[brief]["type"]]):
            return "completed", "mission_goal_reached"
        return "pending", "mission_goal_pending"

    graph.rule("state.task_status", [brief, progress, "progress", "state.observed_target"], task_state)
    graph.rule("mission.missing", [profile, brief, "channels"], lambda v: mission_match(v[profile], v[brief], v["channels"]))
    accuracy = ["measurement.target_position_error_m"] if "target_position_error_m" in scene.get("measurements", {}) else []
    graph.rule("reporting", [brief, "progress", "channels", "state.observed_target", *conditions["C"].values(), *accuracy],
               lambda v: reporting_status(v, conditions, config))
    graph.rule("action.plan", [brief, "progress", progress, "state.task_status", "reporting"],
               lambda v: action_plan(v[brief], v["progress"], v[progress], v["state.task_status"][0], v["reporting"]))

    def agent_state(values):
        if values["mission.missing"]:
            return "unable", "mission_capability_mismatch"
        required = [values[conditions["A"]["energy"]]]
        action = values["action.plan"]["action"]
        if action in ("search", "check", "forward"):
            required.extend([values[mobility], SUPPORT if values["channels"]["backup_sensor"] else values[perception]])
        elif action == "alarm":
            required.extend(values[key] for key in conditions["C"].values())
            required.append(values["reporting"]["accuracy"])
        return ability(required, config)

    graph.rule("state.agent_status", ["mission.missing", "action.plan", "channels", "reporting", *conditions["A"].values(),
                                     *conditions["C"].values()], agent_state)
    graph.rule("action.selected", ["action.plan", "state.passability", "state.agent_status", "mission.missing",
                                   "reporting", "progress", context_key], lambda v: select_action(v, config))
    graph.rule("action.return_execution", ["action.selected", mobility, context_key], lambda v: (
        ("return" if passability([v[mobility]], [v[context_key]["return_route"]], config)[0] in TRAVERSABLE_PASSABILITY
         else "stop") if v["action.selected"][0] == "return" else None))
    references = {"passability": "state.passability", "task_status": "state.task_status",
                  "next_step": "action.selected", "agent_status": "state.agent_status"}
    for field, key in references.items():
        graph.rule(f"output.{field}", [key], lambda v, k=key: v[k][0])
    graph.rule("output.action_target", ["action.selected", "action.plan", "action.return_execution", brief],
               lambda v: (v[brief].get("base_id", "base") if v["action.return_execution"] == "return" else
                          None if v["action.selected"][0] in ("return", None) else v["action.plan"]["target"]))
    values, order = graph.evaluate()
    reference = {field: values[f"output.{field}"] for field in (*references, "action_target")}
    q = {channel: {name: values[key] for name, key in keys.items()} for channel, keys in conditions.items()}
    return {"status": "undefined_reference" if reference["next_step"] is None else "ok",
            "reference": reference, "graph": {"nodes": graph.nodes, "order": order}, "Q": q,
            "progress": values["progress"], "mission_missing": values["mission.missing"],
            "blocked_by": values["state.blocked_route_conditions"],
            "return_execution": values["action.return_execution"],
            "can_send_now": reference["next_step"] == "alarm" and values["reporting"]["can_send"],
            "reasons": {field: values[key][1] for field, key in references.items()}}

