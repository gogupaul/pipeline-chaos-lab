"""Download NYC TLC green taxi months and split them into daily batches."""

import urllib.request
from datetime import date
from pathlib import Path

import polars as pl

URL = "https://d37ci6vzurychx.cloudfront.net/trip-data/green_tripdata_{month}.parquet"
PICKUP = "lpep_pickup_datetime"


def download(month: str, data_dir: Path) -> Path:
    path = data_dir / f"green_tripdata_{month}.parquet"
    if not path.exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        urllib.request.urlretrieve(URL.format(month=month), partial)
        partial.rename(path)  # a broken download never looks complete
    return path


def month_profile(path: Path) -> dict[str, float]:
    """Facts about the raw file that shape how checks behave on it."""
    df = pl.read_parquet(path)
    return {
        "median_fare": df["fare_amount"].median(),
        "median_distance": df["trip_distance"].median(),
        "mean_distance": round(df["trip_distance"].mean(), 2),
        "max_distance": df["trip_distance"].max(),
        "negative_fares": int((df["fare_amount"] < 0).sum()),
        "null_passenger_share": round(df["passenger_count"].null_count() / df.height, 3),
    }


def daily_batches(path: Path, month: str) -> tuple[dict[date, pl.DataFrame], int]:
    """Return {pickup day: rows} for one monthly file, and how many rows fell outside the month."""
    df = pl.read_parquet(path)
    in_month = df.filter(pl.col(PICKUP).dt.strftime("%Y-%m") == month)
    days = in_month.with_columns(day=pl.col(PICKUP).dt.date()).partition_by(
        "day", as_dict=True, include_key=False
    )
    return {key[0]: days[key] for key in sorted(days)}, df.height - in_month.height
