#!/usr/bin/env python3
"""Analyze saved experiment results and produce summary figures."""

import argparse
import json
from pathlib import Path
import sys

import yaml


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from main.scene_build.load_slots import project_path
from scripts.result_analyzing.overall_data import analyze_batch, write_processed_data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True, help="Experiment directory relative to experiments/")
    parser.add_argument("--token-bin-width", type=int)
    parser.add_argument("--bootstrap-samples", type=int, help="Set to 0 to omit intervals")
    parser.add_argument("--seed", type=int, help="Seed for scenario-level bootstrap")
    parser.add_argument("--figures", action=argparse.BooleanOptionalAction, default=None)
    args = parser.parse_args(argv)

    batch = project_path(args.batch)
    rows, summary = analyze_batch(batch, token_bin_width=args.token_bin_width,
                                  bootstrap_samples=args.bootstrap_samples, seed=args.seed, figures=args.figures)
    write_processed_data(batch, rows, summary)
    figures = []
    if summary["analysis_settings"]["figures"]:
        from scripts.figure_producting.figure_processing import make_figures
        figures = [path.name for path in make_figures(batch)]
    print(json.dumps({
        "experiment_id": summary["experiment_id"],
        "rows": len(rows),
        "scored_calls": summary["overall"]["scored_calls"],
        "status_counts": summary["overall"]["status_counts"],
        "call_coverage": summary["call_coverage"],
        "figures": figures,
    }, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, yaml.YAMLError, ImportError) as exc:
        sys.exit(f"Analysis failed: {exc}")
