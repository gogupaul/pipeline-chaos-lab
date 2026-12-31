"""End-to-end run: download, calibrate on reference months, inject faults, score."""

import argparse
import json
from pathlib import Path

import polars as pl

from chaos_lab import data, report, score
from chaos_lab.checks import Checks

REFERENCE_MONTHS = ["2025-01", "2025-02", "2025-03"]
EVAL_MONTHS = ["2025-04", "2025-05", "2025-06"]


def run(data_dir: Path, out_dir: Path, seed: int = 42, fetch=data.download) -> pl.DataFrame:
    batches, reference, eval_days, outside, months = {}, {}, [], {}, {}
    for month in REFERENCE_MONTHS + EVAL_MONTHS:
        path = fetch(month, data_dir)
        days, outside[month] = data.daily_batches(path, month)
        months[month] = data.month_profile(path)
        batches |= days
        if month in REFERENCE_MONTHS:
            reference |= days
        else:
            eval_days += list(days)

    results = score.evaluate(Checks(reference, batches), batches, eval_days, seed)
    card = score.scorecard(results)
    summary = score.summarise(card)
    reasons = score.false_alarm_reasons(results)

    out_dir.mkdir(parents=True, exist_ok=True)
    card.write_csv(out_dir / "scorecard.csv", float_precision=3)
    summary.write_csv(out_dir / "summary.csv", float_precision=3)
    reasons.write_csv(out_dir / "false_alarms.csv")
    profile = {
        "seed": seed,
        "reference_days": len(reference),
        "evaluation_days": len(eval_days),
        "rows_used": sum(df.height for df in batches.values()),
        "rows_outside_their_month": outside,
        "months": months,
    }
    (out_dir / "run.json").write_text(json.dumps(profile, indent=2) + "\n")
    report.heatmap(card, out_dir / "scorecard.png")
    report.tradeoff(summary, out_dir / "tradeoff.png")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--out-dir", type=Path, default=Path("results"))
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    print(run(args.data_dir, args.out_dir, args.seed))
