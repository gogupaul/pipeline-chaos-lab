from datetime import date
from random import Random

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from chaos_lab.faults import SCENARIOS


@pytest.fixture(scope="module")
def two_days(month):
    day = pl.col("lpep_pickup_datetime").dt.date()
    return month.filter(day == date(2025, 1, 2)), month.filter(day == date(2025, 1, 1))


@pytest.mark.parametrize("name", SCENARIOS)
def test_fault_changes_the_batch_repeatably_without_touching_inputs(name, two_days):
    batch, previous = two_days
    before = batch.clone(), previous.clone()

    first = SCENARIOS[name](batch, previous, Random(1))
    second = SCENARIOS[name](batch, previous, Random(1))

    assert_frame_equal(first, second)
    assert not first.equals(batch)
    assert_frame_equal(batch, before[0])
    assert_frame_equal(previous, before[1])


@pytest.mark.parametrize(
    ("name", "factor"),
    [
        ("duplicates: 20%", 1.2),
        ("late: 50% missing", 0.5),
        ("late: 10% of yesterday replayed", None),
    ],
)
def test_row_counts(name, factor, two_days):
    batch, previous = two_days
    out = SCENARIOS[name](batch, previous, Random(1))
    expected = batch.height * factor if factor else batch.height + previous.height * 0.1
    assert out.height == pytest.approx(expected, abs=1)


def test_partial_unit_change_hits_the_requested_share(two_days):
    batch, previous = two_days
    out = SCENARIOS["units: cents, 5% of rows"](batch, previous, Random(1))
    changed = (out["fare_amount"] != batch["fare_amount"]).sum()
    assert changed == round(batch.height * 0.05)
