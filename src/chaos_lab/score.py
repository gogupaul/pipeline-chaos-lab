"""Run every strategy on every clean and corrupted evaluation batch."""

from datetime import date, timedelta
from random import Random

import polars as pl

from chaos_lab.checks import Checks
from chaos_lab.faults import SCENARIOS

CLEAN = "clean"


def evaluate(
    checks: Checks, batches: dict[date, pl.DataFrame], eval_days: list[date], seed: int = 42
) -> pl.DataFrame:
    """One row per (day, scenario, strategy) with whether it alerted and why."""
    rows = []
    for day in eval_days:
        batch, previous = batches[day], batches[day - timedelta(days=1)]
        variants = {CLEAN: batch}
        for name, fault in SCENARIOS.items():
            variants[name] = fault(batch, previous, Random(f"{seed}|{day}|{name}"))
        for scenario, df in variants.items():
            for strategy, check in checks.strategies().items():
                reasons = check(df, day)
                rows.append((day, scenario, strategy, bool(reasons), "; ".join(reasons)))
    schema = ["day", "scenario", "strategy", "alerted", "reasons"]
    return pl.DataFrame(rows, schema=schema, orient="row")


def scorecard(results: pl.DataFrame) -> pl.DataFrame:
    """Alert rate per scenario (rows) and strategy (columns). The clean row is the false alarm rate."""
    order = [CLEAN, *SCENARIOS]
    return (
        results.group_by("scenario", "strategy", maintain_order=True)
        .agg(pl.col("alerted").mean())
        .pivot(on="strategy", index="scenario", values="alerted")
        .sort(pl.col("scenario").replace_strict({s: i for i, s in enumerate(order)}))
    )


def summarise(card: pl.DataFrame) -> pl.DataFrame:
    """Per strategy: mean detection over all scenarios, false alarm rate, and the difference."""
    rows = []
    for strategy in card.columns[1:]:
        false_alarms = card.filter(pl.col("scenario") == CLEAN)[strategy].item()
        detection = card.filter(pl.col("scenario") != CLEAN)[strategy].mean()
        rows.append((strategy, detection, false_alarms, detection - false_alarms))
    schema = ["strategy", "mean_detection", "false_alarm_rate", "youden_j"]
    return pl.DataFrame(rows, schema=schema, orient="row")


def false_alarm_reasons(results: pl.DataFrame) -> pl.DataFrame:
    """Which checks fired on clean days, and on how many days."""
    return (
        results.filter((pl.col("scenario") == CLEAN) & pl.col("alerted"))
        .with_columns(reason=pl.col("reasons").str.split("; "))
        .explode("reason")
        .group_by("strategy", "reason")
        .agg(days=pl.len(), examples=pl.col("day").sort().head(3).cast(pl.String).str.join(" "))
        .sort("strategy", "days", "reason", descending=[False, True, False])
    )
