"""Build the final model request from version-checked scene text."""

from main.scene_build.credit_cal import passability
from main.scene_build.scenes_build import render_scene


def build_task(scene, slots, options, prompts, config):
    llm = config["llm"]
    text = render_scene(scene, slots, options, prompts)
    context = dict(config["scoring"]["context"], **scene.get("context", {}))
    context_text = ["Return after task completion: " + str(context["return_on_complete"]).lower() + ".",
                    "An explicit return order is active: " + str(context["return_order"]).lower() + "."]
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
        user = llm["user_prompt"].format(operational_context="\n".join(context_text), scene_text=text)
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
