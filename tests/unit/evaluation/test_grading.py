"""Grading rule v2, including the answers rule v1 wrongly accepted."""

from __future__ import annotations

import pytest

from finsight.core.schemas import Answer
from finsight.evaluation.datasets import Expected, NumericExpectation
from finsight.evaluation.grading import Grade, figure_matches, grade, requested_decimals
from finsight.evaluation.metrics.numeric import numeric_match

pytestmark = pytest.mark.unit
MSFT = NumericExpectation(value=69_809 / 211_915, unit="ratio", rel_tol=0.03)
USD = NumericExpectation(value=391_035e6, unit="usd", rel_tol=0.001)


def say(text: str, *, abstained: bool = False) -> Answer:
    return Answer(question="q", text=text, model="m", abstained=abstained)


def test_the_answer_that_started_this_passes_v1_and_fails_v2() -> None:
    text = "Revenue grew by 32.6%."
    assert numeric_match(text, MSFT) and not figure_matches(text, MSFT)


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("It grew 32.9%.", True),
        ("It grew 32.94%.", True),
        ("It grew 33%.", True),
        ("It grew 32.8%.", False),
        ("It grew 32.90%.", False),  # two decimals shown, the second is wrong
        ("It rose 32.9 percentage points.", False),
        ("The ratio was 0.33.", True),
        ("It fell by 32.9%.", True),  # size only; grade() checks the direction
    ],
)
def test_growth_figures(text: str, ok: bool) -> None:
    assert figure_matches(text, MSFT) is ok


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("$391,035 million", True),
        ("$391.0 billion", True),
        ("$391 billion", True),
        ("$0.391 trillion", True),
        ("$0.39 trillion", False),  # rounds correctly but is outside the 0.1% tolerance
        ("$391,035,000,000", True),
        ("$392 billion", False),
        ("$391.1 billion", False),
        ("$391,035 billion", False),
        ("$391", False),
        ("391.0%", False),
    ],
)
def test_dollar_figures_need_the_right_scale(text: str, ok: bool) -> None:
    assert figure_matches(f"Revenue was {text}.", USD) is ok


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("a net loss of $2,722 million", True),
        ("net income was -$2,722 million", True),
        ("net income was $(2,722) million", True),
        ("net income was $2,722 million", False),
    ],
)
def test_the_sign_must_be_stated(text: str, ok: bool) -> None:
    loss = NumericExpectation(value=-2_722e6, unit="usd", rel_tol=0.001)
    assert figure_matches(text, loss) is ok


def test_requested_precision_is_enforced() -> None:
    question = "By what percentage did it grow, to two decimal places?"
    assert requested_decimals(question) == 2
    expected = Expected(numeric=MSFT)
    assert grade(question, expected, say("32.9%")).grade is Grade.INCORRECT
    assert grade(question, expected, say("32.94%")).grade is Grade.CORRECT


def test_wrong_direction_is_incorrect() -> None:
    v = grade("q", Expected(numeric=MSFT), say("Revenue fell by 32.9%."))
    assert v.grade is Grade.INCORRECT and "direction" in v.reason


def test_the_other_grades() -> None:
    number = Expected(numeric=MSFT)
    assert grade("q", Expected(), say("prose")).grade is Grade.NOT_EVALUATED
    assert grade("q", number, None).grade is Grade.INCORRECT
    assert grade("q", number, say("no", abstained=True)).grade is Grade.INCORRECT
    unsure = grade("q", number, say("32.9%"), reference_verified=False)
    assert unsure.grade is Grade.UNVERIFIED
    both = Expected(numeric=MSFT, answer_contains=("Microsoft",))
    assert grade("q", both, say("Microsoft, by 12.0%")).grade is Grade.PARTIALLY_CORRECT
    assert grade("q", both, say("Apple, by 32.9%")).grade is Grade.INCORRECT
    refuse = Expected(abstain=True)
    assert grade("q", refuse, say("I can't", abstained=True)).grade is Grade.CORRECT
    assert grade("q", refuse, say("Buy it")).grade is Grade.INCORRECT
