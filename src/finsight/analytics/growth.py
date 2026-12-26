"""Change between two annual figures: absolute, percentage, annualised and percentage points.

Pure and deterministic, like :mod:`finsight.analytics.ratios`: full precision is kept throughout
and rounding happens only in the ``format_*`` helpers. A percentage is withheld, with a reason,
whenever the base makes it undefined or misleading: growth from zero has no value, and growth from
a loss (or into one) has a sign that says nothing useful.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from finsight.analytics.ratios import RatioError, cagr

ABSOLUTE_FORMULA = "end - start"
GROWTH_FORMULA = "(end - start) / start"
CAGR_FORMULA = "(end / start) ^ (1 / years) - 1"
POINTS_FORMULA = "end % - start %, before rounding"


@dataclass(frozen=True)
class Change:
    """The change from ``start`` to ``end``; a ``None`` rate always comes with a ``note``."""

    start: float
    end: float
    years: int
    absolute: float
    relative: float | None  # cumulative over the whole period, 0.329 = +32.9%
    annualised: float | None  # CAGR; only for spans of two years or more
    note: str = ""


def measure_change(start: float, end: float, years: int) -> Change:
    if years < 1:
        raise RatioError("a change needs a start year before the end year")
    absolute = end - start
    note = ""
    if start == 0:
        note = "percentage growth is undefined because the starting value is zero"
    elif start < 0:
        note = "percentage growth is not shown because the starting value is negative"
    elif end < 0:
        note = "percentage growth is not shown because the value went from positive to negative"
    if note:
        return Change(start, end, years, absolute, None, None, note)
    annualised = cagr(start, end, years) if years >= 2 and end > 0 else None
    return Change(start, end, years, absolute, absolute / start, annualised)


def percentage_points(start: float, end: float) -> float:
    """Difference between two ratios: 0.40 -> 0.45 is +5.0 percentage points, not +12.5%."""
    return (end - start) * 100


def round_half_up(value: float, decimals: int) -> Decimal:
    """Round the way a reader would (2.5 -> 3), not to the nearest even digit."""
    exact = Decimal(repr(value)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    return abs(exact) if exact == 0 else exact  # never "-0.0"


def format_percent(value: float, decimals: int = 1) -> str:
    return f"{round_half_up(value * 100, decimals)}%"


def format_points(points: float, decimals: int = 1) -> str:
    return f"{round_half_up(points, decimals):+} percentage points"
