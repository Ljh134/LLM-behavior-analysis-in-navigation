"""Recompute field-relevant dimension counts from saved reference graphs, offline."""
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
import subprocess
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import yaml

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))
from launch.launch_llm_calling import load_batch
from main.scene_build.field_dimensions import related_dimensions
from main.scene_build.load_slots import read_json

SOURCES = {
    "R1": ("QWEN_CLOUD_0004_D4000", {"D4": 1333, "D5": 1334, "D6": 1333}),
    "R2": ("ERROR_FEATURES_R2", {"AD4": 1000, "AD6": 1000, "BD4": 1000, "BD6": 1000}),
}
FIELDS = {
    "passability": "Passability",
    "task_status": "Task status",
    "next_step": "Next action",
    "agent_status": "Agent status",
}
FIELD_CODE = "main/scene_build/field_dimensions.py"
SMALL = 30


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metrics(errors, n):
    p = errors / n
    z = 1.959964
    scale = 1 + z**2 / n
    center = (p + z**2 / (2 * n)) / scale
    radius = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / scale
    return dict(errors=errors, n=n, error_rate=p, low=max(0, center - radius), high=min(1, center + radius))


def tally(tables_out, key, wrong):
    stat = tables_out[key]
    stat[0] += wrong
    stat[1] += 1


def save(path, names, counts):
    rows = [dict(zip(names, key), **metrics(errors, n))
            for key, (errors, n) in sorted(counts.items())]
    write(path, rows)


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def read(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def persist_plots(out):
    rows = read(out / "rates_by_field_dimension_count.csv")
    plt.rcParams.update({"font.size": 11, "axes.titleweight": "bold", "axes.spines.top": False,
                         "axes.spines.right": False, "axes.labelsize": 11})
    for batch, subtitle, color in [("R1", "R1 · total-dimension sampling", "#17647c"),
                                  ("R2", "R2 · A/B filtered sample", "#b14c22")]:
        fig, axes = plt.subplots(2, 2, figsize=(7.4, 7.3), sharex=True, sharey=True)
        for ax, (field, title) in zip(axes.flat, FIELDS.items()):
            selected = [r for r in rows if r["batch"] == batch and r["field"] == field]
            x = np.array([int(r["related_dimension_count"]) for r in selected])
            y = np.array([100 * float(r["error_rate"]) for r in selected])
            lo = np.array([100 * float(r["low"]) for r in selected])
            hi = np.array([100 * float(r["high"]) for r in selected])
            # Break at unobserved counts. In R2 the next-action panel has one point.
            for section in np.split(np.arange(len(x)), np.where(np.diff(x) != 1)[0] + 1):
                if len(section) > 1:
                    ax.plot(x[section], y[section], color=color, alpha=.6, linewidth=1.5)
            ax.errorbar(x, y, yerr=np.maximum(0, [y - lo, hi - y]), fmt="none",
                        ecolor=color, capsize=3, alpha=.85)
            previous = None
            for count, value, lower, upper, row in zip(x, y, lo, hi, selected):
                n = int(row["n"])
                ax.scatter(count, value, s=28, edgecolor=color,
                           facecolor="white" if n < SMALL else color, zorder=4)
                top = upper < 88
                if (top and previous is not None and previous[0] == count - 1
                        and previous[1] and abs(previous[2] - upper) < 8 and lower > 12):
                    top = False
                previous = (count, top, upper)
                ax.annotate(f"n={n:,}", (count, upper if top else lower),
                            xytext=(0, 5 if top else -6), textcoords="offset points",
                            ha="center", va="bottom" if top else "top", fontsize=8.2, color="#26383d")
            ax.set(title=title, xlim=(-.52, 6.52), ylim=(-3, 103), xticks=range(7),
                   yticks=[0, 25, 50, 75, 100])
            ax.tick_params(axis="x", labelbottom=True)
            ax.grid(axis="y", alpha=.23)
            ax.set_axisbelow(True)
        fig.suptitle(subtitle, x=.10, y=.97, ha="left", fontsize=19, fontweight="bold")
        fig.text(.10, .921, "Field error rate · scored scenes · Wilson 95% intervals", fontsize=10.5)
        fig.supylabel("Field error rate (%)", x=.018, y=.51)
        fig.supxlabel("Number of dimensions relevant to the field", y=.065)
        fig.text(.5, .035, "Open circles: n < 30   ·   Missing counts have no point", ha="center", fontsize=9)
        fig.subplots_adjust(top=.866, bottom=.143, left=.115, right=.97, hspace=.34, wspace=.18)
        fig.savefig(out / f"{batch}_field_dimensions.png", dpi=180, facecolor="white")
        plt.close(fig)


def main():
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    by_count, by_set, by_label, by_total = [defaultdict(lambda: [0, 0]) for _ in range(4)]
    scope = defaultdict(Counter)
    audit = {}
    for batch, (source, groups) in SOURCES.items():
        audit[batch] = {}
        for group, expected in groups.items():
            folder = ROOT / "output" / source / group
            cfg, scenes, slots, _ = load_batch(folder)
            versions = cfg["versions"]
            commit = versions["git_commit"]
            assert commit.startswith("9f27404")
            digest = versions["files_sha256"][FIELD_CODE]
            assert sha(ROOT / FIELD_CODE) == digest
            blob = subprocess.check_output(["git", "show", f"{commit}:experiments/{FIELD_CODE}"], cwd=ROOT)
            assert hashlib.sha256(blob).hexdigest() == digest
            scene_file = folder / "raw_config/scene.json"
            score_file = folder / "scene_checking.json"
            audit[batch][group] = {"source": source, "commit": commit, "field_dimensions_sha256": digest,
                                   "scene_sha256": sha(scene_file), "scoring_sha256": sha(score_file)}
            scores = read_json(score_file)
            indexed_scenes = {scene["scene_id"]: scene for scene in scenes}
            ids = Counter(row["scene_id"] for row in scores)
            assert set(ids) == set(indexed_scenes) and set(ids.values()) == {1}
            assert len(scenes) == len(scores) == expected
            assert Counter(row["status"] for row in scores) == {"scored": expected}
            for row in scores:
                scene = indexed_scenes[row["scene_id"]]
                result = row["reference_data"]
                ref = result["reference"]
                prediction = row["check"]["decision"]
                assert result["status"] == "ok" and row["check"]["status"] == "ok"
                assert set(ref) == set(prediction) == set(FIELDS)
                if batch == "R2":
                    assert cfg["dimension_selection"]["mode"] == "field_total"
                total = {slots[entry["slot"]]["dimension"] for entry in scene["entries"]}
                assert len(total) == scene["dimension"] and scene["dimension"] == int(group[-1])
                for field in FIELDS:
                    dims = related_dimensions(field, scene, slots, result, cfg["scoring"])
                    assert dims <= total
                    if batch == "R2" and field == "next_step":
                        scope[group][len(dims)] += 1
                        target = set(cfg["dimension_selection"]["related_dimensions"])
                        if len(dims) != 4 or dims != target or dims != set(scene["dimension_details"]["related_dimensions"]):
                            raise ValueError(f"{group}/{scene['scene_id']}: R2 next_step recomputed {sorted(dims)}, expected {sorted(target)}")
                    wrong = prediction[field] != ref[field]
                    assert wrong == (not row["field_matches"][field])
                    key = (batch, field, len(dims))
                    dims_text = "+".join(map(str, sorted(dims))) or "none"
                    tally(by_count, key, wrong)
                    tally(by_set, (*key, dims_text), wrong)
                    tally(by_label, (*key, dims_text, ref[field]), wrong)
                assert row["correct"] == all(row["field_matches"].values())
                tally(by_total, (batch, scene["dimension"]), not row["correct"])
    assert scope == {group: {4: 1000} for group in ("AD4", "AD6", "BD4", "BD6")}
    for batch in SOURCES:
        for field in FIELDS:
            assert sum(totals[1] for key, totals in by_count.items() if key[:2] == (batch, field)) == 4000
    base = ("batch", "field", "related_dimension_count")
    save(out / "rates_by_field_dimension_count.csv", base, by_count)
    save(out / "rates_by_dimension_set.csv", (*base, "dimension_set"), by_set)
    save(out / "reference_label_by_dimension_set.csv", (*base, "dimension_set", "reference_label"), by_label)
    write(out / "support.csv", [
        dict(batch=batch, field=field,
             small_counts=",".join(str(k) for k in range(7) if 0 < by_count[batch, field, k][1] < SMALL),
             missing_counts=",".join(str(k) for k in range(7) if not by_count[batch, field, k][1]))
        for batch in SOURCES for field in FIELDS
    ])
    save(out / "joint_error_by_scene_total_dimensions.csv", ("batch", "scene_total_dimension_count"), by_total)
    (out / "audit.yaml").write_text(yaml.safe_dump({"inputs": audit, "R2_next_step_check": {
        group: dict(totals) for group, totals in sorted(scope.items())
    }}, sort_keys=False))
    persist_plots(out)
    print(json.dumps({group: dict(counts) for group, counts in scope.items()}, sort_keys=True))


if __name__ == "__main__":
    main()
