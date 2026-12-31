"""Corruptions injected into one daily batch.

Every fault has the signature (batch, previous_batch, rng) -> corrupted batch, and never
modifies its inputs.
"""

from collections.abc import Callable
from random import Random

import polars as pl

from chaos_lab.data import PICKUP

Fault = Callable[[pl.DataFrame, pl.DataFrame, Random], pl.DataFrame]


def _pick(df: pl.DataFrame, share: float, rng: Random) -> pl.Series:
    """Boolean mask selecting exactly round(share * rows) random rows."""
    chosen = set(rng.sample(range(df.height), round(df.height * share)))
    return pl.Series([i in chosen for i in range(df.height)])


def rename(old: str, new: str) -> Fault:
    return lambda df, prev, rng: df.rename({old: new})


def as_string(column: str) -> Fault:
    return lambda df, prev, rng: df.with_columns(pl.col(column).cast(pl.String))


def add_column(name: str) -> Fault:
    return lambda df, prev, rng: df.with_columns(pl.lit(0.0).alias(name))


def duplicate(share: float) -> Fault:
    """A retried load delivers some rows twice."""
    return lambda df, prev, rng: pl.concat([df, df.filter(_pick(df, share, rng))])


def null_out(column: str, share: float) -> Fault:
    def fault(df, prev, rng):
        mask = _pick(df, share, rng)
        return df.with_columns(pl.when(mask).then(None).otherwise(pl.col(column)).alias(column))

    return fault


def rescale(column: str, factor: float, share: float) -> Fault:
    """A unit change (miles to km, dollars to cents) on all rows or on one source's share."""

    def fault(df, prev, rng):
        mask = _pick(df, share, rng)
        changed = pl.when(mask).then(pl.col(column) * factor).otherwise(pl.col(column))
        return df.with_columns(changed.alias(column))

    return fault


def late_rows(share: float) -> Fault:
    """Some rows have not arrived when the batch is checked."""
    return lambda df, prev, rng: df.filter(~_pick(df, share, rng))


def cut_after_hour(hour: int) -> Fault:
    """The feed stops in the evening; the rest of the day arrives tomorrow."""
    return lambda df, prev, rng: df.filter(pl.col(PICKUP).dt.hour() < hour)


def replay_previous_day(share: float) -> Fault:
    """Yesterday's rows show up again inside today's batch."""
    return lambda df, prev, rng: pl.concat([df, prev.filter(_pick(prev, share, rng))])


SCENARIOS: dict[str, Fault] = {
    "schema: distance renamed": rename("trip_distance", "trip_distance_mi"),
    "schema: fare becomes text": as_string("fare_amount"),
    "schema: unwatched column renamed": rename("congestion_surcharge", "congestion_fee"),
    "schema: new column appears": add_column("airport_fee"),
    "duplicates: 1%": duplicate(0.01),
    "duplicates: 20%": duplicate(0.20),
    "nulls: fare 2%": null_out("fare_amount", 0.02),
    "nulls: fare 30%": null_out("fare_amount", 0.30),
    "nulls: +20% passenger_count": null_out("passenger_count", 0.20),
    "units: km, all rows": rescale("trip_distance", 1.609344, 1.0),
    "units: km, 20% of rows": rescale("trip_distance", 1.609344, 0.20),
    "units: cents, all rows": rescale("fare_amount", 100, 1.0),
    "units: cents, 5% of rows": rescale("fare_amount", 100, 0.05),
    "late: 10% missing": late_rows(0.10),
    "late: 50% missing": late_rows(0.50),
    "late: nothing after 18:00": cut_after_hour(18),
    "late: 10% of yesterday replayed": replay_previous_day(0.10),
}
