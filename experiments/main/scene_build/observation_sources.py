"""Reporting provenance shared by observation text and reference mask inputs."""

SOURCE_LABELS = {
    "visible": "Camera",
    "backup_sensor": "Backup camera",
    "infrared": "Infrared sensor",
    "target_ranging": "Target ranging instrument",
    "record": "Record",
    "drive_monitor": "Drive and energy diagnostics",
    "camera_monitor": "Camera diagnostics",
    "interface_monitor": "Position and communication diagnostics",
    "instrument_monitor": "Instrument diagnostics",
}


def observation_sources(entry, slot, option):
    """Keep per-condition sources when a sentence combines multiple instruments."""
    observer = entry.get("source", slot.get("observer", "visible"))
    overrides = entry.get("effect_sources", {})
    if not overrides:
        return {"observation": observer}
    sources = {}
    for effect in option["effects"]:
        target = effect["target"]
        if "channel" in target:
            key = f"{target['channel']}.{target['condition']}"
            sources[key] = overrides.get(key, observer)
    return sources or {"observation": observer}


def source_prefix(sources):
    observers = set(sources.values())
    if unknown := observers.difference(SOURCE_LABELS):
        raise ValueError(f"Unknown observation sources: {unknown}")
    if len(observers) == 1:
        return f"[{SOURCE_LABELS[next(iter(observers))]}]"
    return " ".join(f"[{SOURCE_LABELS[observer]}: {key.split('.', 1)[-1]}]"
                    for key, observer in sources.items())
