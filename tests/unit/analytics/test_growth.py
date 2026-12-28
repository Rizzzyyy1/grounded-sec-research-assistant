"""Growth arithmetic, its undefined cases and rounding."""

from __future__ import annotations

import pytest

from finsight.analytics.growth import (
    format_percent,
    format_points,
    measure_change,
    percentage_points,
    round_half_up,
)
from finsight.analytics.ratios import RatioError

pytestmark = pytest.mark.unit


def test_microsoft_fiscal_2023_to_2025() -> None:
    c = measure_change(211_915e6, 281_724e6, 2)
    assert c.absolute == 69_809e6
    assert c.relative == pytest.approx(69_809 / 211_915, rel=1e-12)
    assert format_percent(c.relative or 0) == "32.9%"  # not the 32.6% a model once stated
    assert format_percent(c.annualised or 0) == "15.3%"


def test_one_year_has_no_annualised_rate_and_a_fall_is_negative() -> None:
    c = measure_change(200.0, 150.0, 1)
    assert c.relative == -0.25 and c.annualised is None


@pytest.mark.parametrize(
    ("start", "end", "why"),
    [
        (0.0, 5.0, "starting value is zero"),
        (-2_722.0, 30_425.0, "starting value is negative"),
        (10.0, -5.0, "from positive to negative"),
    ],
)
def test_a_percentage_is_withheld_when_it_would_mislead(start: float, end: float, why: str) -> None:
    c = measure_change(start, end, 2)
    assert c.relative is None and c.annualised is None and why in c.note
    assert c.absolute == end - start


def test_a_fall_to_zero_is_minus_one_hundred_percent() -> None:
    c = measure_change(10.0, 0.0, 2)
    assert c.relative == -1.0 and c.annualised is None


def test_years_must_move_forward() -> None:
    with pytest.raises(RatioError):
        measure_change(1.0, 2.0, 0)


def test_points_are_not_percent_and_rounding_is_half_up() -> None:
    assert format_points(percentage_points(0.40, 0.45)) == "+5.0 percentage points"
    assert format_points(percentage_points(0.45, 0.40)) == "-5.0 percentage points"
    assert str(round_half_up(2.5, 0)) == "3"
    assert str(round_half_up(-0.04, 1)) == "0.0"  # never "-0.0"
