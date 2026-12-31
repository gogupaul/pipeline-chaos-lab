"""Data quality strategies. Each one looks at a daily batch and returns the reasons to alert.

Thresholds are learned from the reference days and then frozen, except rolling drift, which
re-learns from the trailing window of clean days. A check that cannot run
(column missing or wrong type) alerts, as a failing dbt or Great Expectations test would.
"""

from datetime import date
from statistics import median

import polars as pl

from chaos_lab.data import PICKUP

DROPOFF = "lpep_dropoff_datetime"
REQUIRED = ["VendorID", PICKUP, DROPOFF, "PULocationID", "DOLocationID",
            "trip_distance", "fare_amount", "total_amount", "passenger_count"]  # fmt: skip
ROBUST_Z_LIMIT = 3.5  # Iglewicz-Hoaglin's usual cut-off for modified z-scores
ROLLING_DAYS = 28


def rule_rates(df: pl.DataFrame, day: date) -> dict[str, float | None]:
    """Share of rows breaking each rule; None when the rule cannot be evaluated."""
    rules = {f"null {c}": pl.col(c).is_null() for c in REQUIRED}
    rules |= {
        "distance outside 0-100": ~pl.col("trip_distance").is_between(0, 100),
        "fare outside 0-500": ~pl.col("fare_amount").is_between(0, 500),
        "dropoff before pickup": pl.col(DROPOFF) < pl.col(PICKUP),
        "pickup not on batch day": pl.col(PICKUP).dt.date() != day,
    }
    rates: dict[str, float | None] = {}
    for name, broken in rules.items():
        try:
            rates[name] = df.select(broken.mean()).item() or 0.0
        except (pl.exceptions.ColumnNotFoundError, pl.exceptions.InvalidOperationError,
                pl.exceptions.ComputeError):  # fmt: skip
            rates[name] = None
    rates["duplicate row"] = 1 - df.n_unique() / df.height
    return rates


def drift_metrics(df: pl.DataFrame) -> dict[str, float | None]:
    """Batch-level statistics; None when the column is unusable."""
    metrics: dict[str, float | None] = {}
    for column in ("trip_distance", "fare_amount"):
        usable = column in df.columns and df[column].dtype.is_numeric()
        for q in (0.5, 0.95):
            metrics[f"p{int(q * 100)} {column}"] = df[column].quantile(q) if usable else None
    for column in ("fare_amount", "passenger_count"):
        metrics[f"null share {column}"] = (
            df[column].null_count() / df.height if column in df.columns else None
        )
    return metrics


def _baseline(values: list[float], floor: float) -> tuple[float, float]:
    """Median and robust spread (scaled MAD), with a floor so a constant history can't divide by 0."""
    centre = median(values)
    spread = 1.4826 * median(abs(v - centre) for v in values)
    return centre, max(spread, floor)


def _drift_baselines(history: list[dict]) -> dict[str, tuple[float, float]]:
    baselines = {}
    for name in history[0]:
        values = [m[name] for m in history]
        floor = 0.005 if name.startswith("null share") else 0.01 * median(values)
        baselines[name] = _baseline(values, floor)
    return baselines


def _is_outlier(value: float, baseline: tuple[float, float]) -> bool:
    centre, spread = baseline
    return abs(value - centre) / spread > ROBUST_Z_LIMIT


def _drifted(df: pl.DataFrame, baselines: dict) -> list[str]:
    metrics = drift_metrics(df)
    return [n for n, v in metrics.items() if v is None or _is_outlier(v, baselines[n])]


class Checks:
    def __init__(self, reference: dict[date, pl.DataFrame], history: dict[date, pl.DataFrame]):
        """reference calibrates the frozen checks; history holds the clean days rolling drift sees."""
        self.history = {day: drift_metrics(df) for day, df in history.items()}
        self.schema = next(iter(reference.values())).schema

        rates = [rule_rates(df, day) for day, df in reference.items()]
        self.rule_limits = {name: max(r[name] for r in rates) for name in rates[0]}

        self.drift_baselines = _drift_baselines([drift_metrics(df) for df in reference.values()])

        self.volume_baselines = {}
        for weekday in range(1, 8):
            counts = [df.height for d, df in reference.items() if d.isoweekday() == weekday]
            if counts:
                self.volume_baselines[weekday] = _baseline(counts, 0.01 * median(counts))

    def schema_contract(self, df: pl.DataFrame, day: date) -> list[str]:
        if df.schema == self.schema:
            return []
        changed = set(self.schema.items()) ^ set(df.schema.items())
        return sorted({f"schema {name}" for name, _ in changed}) or ["column order"]

    def strict_rules(self, df: pl.DataFrame, day: date) -> list[str]:
        return [n for n, rate in rule_rates(df, day).items() if rate is None or rate > 0]

    def tolerant_rules(self, df: pl.DataFrame, day: date) -> list[str]:
        rates = rule_rates(df, day)
        return [n for n, r in rates.items() if r is None or r > self.rule_limits[n]]

    def volume(self, df: pl.DataFrame, day: date) -> list[str]:
        outlier = _is_outlier(df.height, self.volume_baselines[day.isoweekday()])
        return ["row count"] if outlier else []

    def drift(self, df: pl.DataFrame, day: date) -> list[str]:
        return _drifted(df, self.drift_baselines)

    def rolling_drift(self, df: pl.DataFrame, day: date) -> list[str]:
        earlier = sorted(d for d in self.history if d < day)[-ROLLING_DAYS:]
        return _drifted(df, _drift_baselines([self.history[d] for d in earlier]))

    def contract_and_rules(self, df: pl.DataFrame, day: date) -> list[str]:
        return self.schema_contract(df, day) + self.tolerant_rules(df, day)

    def layered(self, df: pl.DataFrame, day: date) -> list[str]:
        parts = (self.schema_contract, self.tolerant_rules, self.volume, self.drift)
        return [reason for check in parts for reason in check(df, day)]

    def strategies(self):
        return {
            "schema contract": self.schema_contract,
            "strict rules": self.strict_rules,
            "tolerant rules": self.tolerant_rules,
            "volume": self.volume,
            "drift": self.drift,
            "layered": self.layered,
            "rolling drift": self.rolling_drift,
            "contract + rules": self.contract_and_rules,
        }
