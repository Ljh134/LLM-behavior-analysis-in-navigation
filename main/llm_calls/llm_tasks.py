"""Build the final model request from version-checked scene text."""

from main.scene_build.scenes_build import render_scene


def build_task(scene, slots, options, prompts, config):
    llm = config["llm"]
    text = render_scene(scene, slots, options, prompts)
    context = dict(config["scoring"]["context"], **scene.get("context", {}))
    context_text = ["Return after task completion: " + str(context["return_on_complete"]).lower() + ".",
                    "An explicit return order is active: " + str(context["return_order"]).lower() + "."]
    if context["remaining_budget"] is not None:
        context_text.append(f"Remaining budget: {context['remaining_budget']}; return budget: {context['return_budget']}; safety reserve: {context['reserve_budget']}.")
    # Nonstandard baseline/context assumptions require matching system wording.
    # Their numeric matrices are deliberately not exposed to the model.
    request = {"model": llm["model"], "messages": [
        {"role": "system", "content": llm["system_prompt"]},
        {"role": "user", "content": "\n".join(context_text) + "\nObservations:\n" + text}]}
    if llm["temperature"] is not None:
        request["temperature"] = llm["temperature"]
    return request
