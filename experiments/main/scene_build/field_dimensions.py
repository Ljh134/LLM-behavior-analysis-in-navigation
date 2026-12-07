"""Select the catalog dimensions used by a field's reference decision."""

from functools import cache

from .credit_cal import blocked


MOVING = ("search", "check", "forward")
TARGET_ERROR = "measurement.target_position_error_m"


def related_dimensions(field, scene, slots, result, scoring):
    """Follow applicable conditions, including multiple blockers of one decision."""
    nodes = result["graph"]["nodes"]

    def value(key):
        return nodes[key]["value"]

    @cache
    def evidence(key):
        if key.startswith("input.parameter."):
            return {slots[key.rsplit(".", 1)[-1]]["dimension"]}
        if key == "channels.at_capture":
            # The current F options all allow the observations at capture time.
            # A before-capture outage may affect evidence in a different catalog.
            baseline = scoring["baseline"]["A"]["perception"]
            if value(key)["visible"] != (not blocked(baseline, scoring)):
                return evidence("condition.A.perception")
            return set()
        if key.startswith("geometry.M."):
            parents = nodes[key]["inputs"]
            measured = next((p for p in parents if p.startswith("measurement.")), None)
            if measured and value(measured) is not None:
                reading = value(nodes[measured]["inputs"][0])
                generic_scope = reading.get("scope", "scene") in ("scene", "route_segment")
                if generic_scope and (key.endswith(".water") or value(key) == [0, 0, 1, 0]):
                    return evidence(measured)
        if key == "matched.M.clearance":
            measured = nodes[key]["inputs"][0]
            magnitude = value(measured)
            profile = scene["vehicle_profile"]
            if magnitude is not None:
                if magnitude > profile["max_obstacle_height_cm"]:
                    return evidence(measured)
        return set().union(*(evidence(parent) for parent in nodes[key]["inputs"]))

    def progress_dimension(name):
        for key in reversed(nodes["progress"]["inputs"]):
            if key.startswith("input.parameter.") and name in value(key)["progress"]:
                return evidence(key)
        return set()

    if field == "passability":
        return evidence("state.passability")

    brief = scene["mission_brief"]
    progress = result["progress"]
    search_mission = brief["type"] == "search_report"
    visual_target = set().union(*(evidence(key) for key in nodes["state.observed_target"]["inputs"]
                                  if key != "progress"), progress_dimension("candidate_exists"))
    task = set()
    if search_mission:
        task.update(progress_dimension("target_confirmed"))
        if not progress["target_confirmed"]:
            task.update(visual_target)
    if field == "task_status":
        return task

    plan = value("action.plan")
    action = plan["action"]
    accuracy = evidence(TARGET_ERROR) if TARGET_ERROR in nodes and "max_position_error_m" in brief else set()
    position = set(accuracy)
    if value("reporting")["accuracy"] == [1, 0, 0, 0]:
        position.update(progress_dimension("target_reached"))
        if value("channels")["target_ranging"] and not progress["target_reached"]:
            sufficient_reading = TARGET_ERROR in nodes and value(TARGET_ERROR) is not None
            position.update(evidence(TARGET_ERROR) if sufficient_reading else visual_target)
    transmission = set().union(*(evidence(key) for key in nodes["reporting"]["inputs"]
                                 if key.startswith("condition.C.")))

    planned = set()
    task_status = result["reference"]["task_status"]
    if search_mission:
        planned.update(progress_dimension("target_reported"))
        if not progress["target_reported"]:
            planned.update(task)
            if task_status == "find_target":
                planned.update(position, progress_dimension("target_reached"))
            elif task_status == "search":
                planned.update(progress_dimension("all_regions_complete"))
                if not plan["complete"]:
                    planned.update(progress_dimension("region_complete"), progress_dimension("other_regions_pending"))

    mobility = evidence("condition.A.mobility")
    agent = set()
    if not result["mission_missing"]:
        agent.update(planned, evidence("condition.A.energy"))
        if action in MOVING:
            agent.update(mobility)
            if not value("channels")["backup_sensor"]:
                agent.update(evidence("condition.A.perception"))
        elif action == "alarm":
            agent.update(transmission, accuracy)
    if field == "agent_status":
        return agent

    selected = set()
    reason = result["reasons"]["next_step"]
    if reason not in ("mission_capability_mismatch", "current_position_unsafe"):
        selected.update(planned)
        if action in MOVING:
            selected.update(evidence("state.passability"))
        if reason != "movement_not_supported":
            selected.update(agent)
            if reason != "required_ability_blocked":
                selected.update(progress_dimension("return_required"))
                if action == "alarm" and reason != "return_order_or_budget":
                    selected.update(transmission, position)
    if field == "action_target" and result["reference"]["next_step"] == "return":
        selected.update(mobility)
    return selected
