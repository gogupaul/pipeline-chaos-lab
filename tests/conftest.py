"""A small synthetic stand-in for the TLC files, so tests run offline."""

import calendar
from datetime import datetime, timedelta
from pathlib import Path
from random import Random

import polars as pl
import pytest


def synthetic_month(month: str, rows_per_day: int = 60) -> pl.DataFrame:
    year, number = map(int, month.split("-"))
    rng = Random(month)
    rows = []
    for day in range(1, calendar.monthrange(year, number)[1] + 1):
        for _ in range(rows_per_day + rng.randint(-3, 3)):
            pickup = datetime(year, number, day) + timedelta(seconds=rng.randrange(86_400))
            distance = round(rng.uniform(0.5, 6), 2)
            fare = round(3 + 3 * distance + rng.uniform(0, 2), 2)
            rows.append(
                {
                    "VendorID": rng.choice([1, 2]),
                    "lpep_pickup_datetime": pickup,
                    "lpep_dropoff_datetime": pickup + timedelta(minutes=rng.randint(3, 40)),
                    "PULocationID": rng.randint(1, 265),
                    "DOLocationID": rng.randint(1, 265),
                    "passenger_count": None if rng.random() < 0.05 else 1,
                    "trip_distance": distance,
                    "fare_amount": fare,
                    "total_amount": fare + 1.5,
                    "congestion_surcharge": 0.0,
                }
            )
    return pl.DataFrame(rows)


def write_month(month: str, data_dir: Path) -> Path:
    path = data_dir / f"{month}.parquet"
    synthetic_month(month).write_parquet(path)
    return path


@pytest.fixture(scope="session")
def month() -> pl.DataFrame:
    return synthetic_month("2025-01")
