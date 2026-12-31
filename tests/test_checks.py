from datetime import date
from random import Random

import polars as pl
import pytest
from conftest import synthetic_month, write_month

from chaos_lab import cli, score
from chaos_lab.checks import Checks
from chaos_lab.data import daily_batches
from chaos_lab.faults import SCENARIOS


@pytest.fixture(scope="module")
def batches(tmp_path_factory):
    path = write_month("2025-01", tmp_path_factory.mktemp("data"))
    return daily_batches(path, "2025-01")[0]


@pytest.fixture(scope="module")
def checks(batches):
    reference = {d: df for d, df in batches.items() if d < date(2025, 1, 29)}
    return Checks(reference, batches)


DAY = date(2025, 1, 30)


def alerts(checks, batches, strategy, scenario):
    df = SCENARIOS[scenario](batches[DAY], batches[date(2025, 1, 29)], Random(0))
    return checks.strategies()[strategy](df, DAY)


def test_clean_day_passes_the_deterministic_checks(checks, batches):
    assert checks.schema_contract(batches[DAY], DAY) == []
    assert checks.tolerant_rules(batches[DAY], DAY) == []


@pytest.mark.parametrize(
    ("strategy", "scenario", "reason"),
    [
        ("schema contract", "schema: unwatched column renamed", "schema congestion_fee"),
        ("tolerant rules", "schema: distance renamed", "distance outside 0-100"),
        ("tolerant rules", "schema: fare becomes text", "fare outside 0-500"),
        ("tolerant rules", "duplicates: 1%", "duplicate row"),
        ("tolerant rules", "nulls: fare 2%", "null fare_amount"),
        ("tolerant rules", "late: 10% of yesterday replayed", "pickup not on batch day"),
        ("volume", "late: 50% missing", "row count"),
        ("drift", "units: cents, all rows", "p50 fare_amount"),
        ("rolling drift", "units: cents, all rows", "p50 fare_amount"),
    ],
)
def test_strategy_catches_fault_for_the_right_reason(checks, batches, strategy, scenario, reason):
    assert reason in alerts(checks, batches, strategy, scenario)


def test_range_rules_miss_a_miles_to_km_change(checks, batches):
    assert alerts(checks, batches, "tolerant rules", "units: km, all rows") == []


def test_rolling_drift_ignores_the_current_and_later_days(batches):
    reference = {d: df for d, df in batches.items() if d < date(2025, 1, 29)}
    poisoned = batches | {
        d: df.with_columns(pl.col("fare_amount") * 100) for d, df in batches.items() if d >= DAY
    }
    assert Checks(reference, poisoned).rolling_drift(batches[DAY], DAY) == Checks(
        reference, batches
    ).rolling_drift(batches[DAY], DAY)


def test_scorecard_and_summary():
    results = pl.DataFrame(
        {
            "day": [1, 2, 1, 2],
            "scenario": ["clean", "clean", "duplicates: 1%", "duplicates: 1%"],
            "strategy": ["s"] * 4,
            "alerted": [False, True, True, True],
        }
    )
    summary = score.summarise(score.scorecard(results))
    assert summary.row(0) == ("s", 1.0, 0.5, 0.5)


def test_end_to_end_on_synthetic_months(tmp_path):
    summary = cli.run(tmp_path, tmp_path / "out", fetch=write_month)
    assert summary.height == 8
    assert (tmp_path / "out" / "scorecard.png").stat().st_size > 0
    assert (tmp_path / "out" / "tradeoff.png").stat().st_size > 0


def test_rows_outside_the_month_are_counted(tmp_path):
    path = tmp_path / "x.parquet"
    synthetic_month("2025-01").write_parquet(path)
    days, outside = daily_batches(path, "2025-02")
    assert days == {} and outside > 0
