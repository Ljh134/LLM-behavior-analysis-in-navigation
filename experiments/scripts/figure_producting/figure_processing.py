"""Render figures from the saved aggregate report using a headless backend."""

from collections import defaultdict
from pathlib import Path
import re

import yaml


def plot_series(ax, x, rows, label):
    estimates = [row["scene_balanced_error"] for row in rows]
    percentages = [100 * item["rate"] for item in estimates]
    ax.plot(x, percentages, "o", label=label)
    for value, estimate in zip(x, estimates):
        interval = estimate["bootstrap_95_interval"]
        if interval is not None:
            ax.vlines(value, 100 * interval[0], 100 * interval[1], color=ax.lines[-1].get_color())
    ax.set_ylim(-3, 103)
    ax.set_ylabel("Scene-balanced error rate (%)")
    ax.grid(axis="y", alpha=0.25)


def make_figures(batch):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.ticker import MaxNLocator

    batch = Path(batch)
    summary = yaml.safe_load((batch / "processed_data.yaml").read_text(encoding="utf-8"))
    eid = re.sub(r"[^A-Za-z0-9_.-]", "_", str(summary["experiment_id"]))
    figure_dir = batch / "figure"
    figure_dir.mkdir(exist_ok=True)
    paths = []

    def save(fig, number, name):
        path = figure_dir / f"{eid}_F{number:02d}_{name}.png"
        FigureCanvasAgg(fig)
        fig.savefig(path, dpi=160, bbox_inches="tight")
        paths.append(path)

    def remove_previous(number, name):
        (figure_dir / f"{eid}_F{number:02d}_{name}.png").unlink(missing_ok=True)

    overall = summary["overall"]
    fig = Figure(figsize=(11, 3.6), constrained_layout=True)
    status_ax, field_ax, count_ax = fig.subplots(1, 3)
    statuses = overall["status_counts"]
    status_ax.barh(list(statuses), list(statuses.values()))
    status_ax.set(title="Record outcomes", xlabel="Rows")
    status_ax.xaxis.set_major_locator(MaxNLocator(integer=True))

    if overall["scored_calls"]:
        fields = {"any field": overall["any_field_error"], **overall["field_errors"]}
        field_ax.barh([k.replace("_", " ") for k in fields], [100 * item["rate"] for item in fields.values()])
        severity = overall["wrong_fields_distribution"]
        count_ax.bar(list(severity), list(severity.values()))
    else:
        for ax in (field_ax, count_ax):
            ax.text(0.5, 0.5, "No scored calls", ha="center", transform=ax.transAxes)
    field_ax.set(title="Call-level error", xlabel="Error rate (%)", xlim=(0, 100))
    count_ax.set(title="Errors per scored call", xlabel="Incorrect fields", ylabel="Calls",
                 xticks=range(len(overall["wrong_fields_distribution"])))
    count_ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    fig.suptitle(str(summary["experiment_id"]))
    save(fig, 1, "overview")

    groups = defaultdict(list)
    for row in summary["by_dimension"]:
        if row["scored_calls"]:
            groups[row["slot_count"]].append(row)
    if groups:
        fig = Figure(figsize=(7, 4), constrained_layout=True)
        ax = fig.subplots()
        for size, rows in groups.items():
            plot_series(ax, [row["dimension_count"] for row in rows], rows, f"{size} slots")
        ax.set(title="Errors by input dimension count", xlabel="Distinct input dimensions")
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        ax.legend()
        save(fig, 2, "dimensions")
    else:
        remove_previous(2, "dimensions")

    panels = defaultdict(lambda: defaultdict(list))
    for row in summary["by_input_tokens"]:
        if row["scored_calls"]:
            series = row["dimension_count"], row["slot_count"]
            panels[row["source"], row["model"], row["tokenizer"]][series].append(row)
    if panels:
        fig = Figure(figsize=(8, 3.7 * len(panels)), constrained_layout=True)
        for ax, ((source, model, tokenizer), groups) in zip(fig.subplots(len(panels), squeeze=False).ravel(), panels.items()):
            for (dimensions, size), rows in groups.items():
                x = [(row["token_min"] + row["token_max"]) / 2 for row in rows]
                plot_series(ax, x, rows, f"{dimensions} dimensions / {size} slots")
            ax.set(xlabel="Full-request input tokens (bin midpoint)",
                   title=f"{source} · {model or 'unknown model'} · {tokenizer or 'unknown tokenizer'}")
            ax.legend()
        save(fig, 3, "input_tokens")
    else:
        remove_previous(3, "input_tokens")
    return paths
