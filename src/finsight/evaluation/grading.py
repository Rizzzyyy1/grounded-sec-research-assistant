"""Grading rule v2: a stated figure must be right at the precision it is stated to.

Rule v1 (:func:`finsight.evaluation.metrics.numeric.numeric_match`) accepts any number within a
*relative* tolerance. For growth rates that tolerance is 3%, so "32.6%" passed when the figures
give 32.9%. Rule v2 keeps v1 as an outer bound and also requires the figure to

* equal the expected value rounded (half up) to the number of decimals shown;
* show at least the decimals the question asks for;
* carry the right kind of unit - a percentage is not a percentage-point change, and a dollar
  amount needs its scale ("$391,035 million", "$391.0 billion" or all the digits);
* have the right sign, read from a minus sign, brackets or words such as "fell".

v1 is kept unchanged: published scores were produced with it and must stay reproducible.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from finsight.analytics.growth import round_half_up
from finsight.core.schemas import Answer
from finsight.evaluation.datasets import Expected, NumericExpectation

GRADER_VERSION = "v2"


class Grade(StrEnum):
    CORRECT = "correct"
    INCORRECT = "incorrect"
    #: Comparisons only: names the right company but gives no correct figure for it.
    PARTIALLY_CORRECT = "partially_correct"
    #: A reference answer exists but could not be confirmed independently, so nothing is claimed.
    UNVERIFIED = "unverified"
    #: No reference answer exists (open-ended text questions).
    NOT_EVALUATED = "not_evaluated"


@dataclass(frozen=True)
class Verdict:
    grade: Grade
    reason: str


@dataclass(frozen=True)
class Stated:
    """One figure as written: ``unit`` is percent, points, multiple, usd or plain."""

    text: str
    value: float
    decimals: int
    unit: str
    scale: float
    negative: bool


_FIGURE = re.compile(
    r"(?P<open>\()?(?P<sign>[-\u2212])?\s?(?P<usd>\$)?\s?(?P<open2>\()?(?P<sign2>[-\u2212])?"
    r"(?P<num>\d(?:[\d,]*\d)?(?:\.\d+)?)(?P<close>\))?\s*"
    r"(?P<tail>percentage points?|pp\b|%|percent\b|per cent\b|trillion\b|billion\b|million\b"
    r"|thousand\b|bn\b|x\b)?(?P<close2>\))?",
    re.IGNORECASE,
)
_SCALES = {"trillion": 1e12, "billion": 1e9, "bn": 1e9, "million": 1e6, "thousand": 1e3}
_LABEL = re.compile(r"\[[^\]]*\]")
_DOWN = re.compile(
    r"\b(?:fell|fall|fallen|declin\w+|decreas\w+|drop\w*|down|shrank|shrunk|lower|loss|lost"
    r"|negative)\b",
    re.IGNORECASE,
)
_DECIMALS_ASKED = re.compile(r"\b(?:to )?(one|two|three|1|2|3) decimal", re.IGNORECASE)
_WORDS = {"one": 1, "two": 2, "three": 3}


def requested_decimals(question: str) -> int | None:
    m = _DECIMALS_ASKED.search(question)
    return None if m is None else _WORDS.get(m[1].lower()) or int(m[1])


def stated_figures(text: str) -> list[tuple[Stated, str]]:
    """Every figure in ``text`` with the sentence it appears in; citation labels are ignored."""
    out: list[tuple[Stated, str]] = []
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", _LABEL.sub(" ", text)):
        for m in _FIGURE.finditer(sentence):
            digits = m["num"].replace(",", "")
            tail = (m["tail"] or "").lower()
            decimals = len(digits.partition(".")[2])
            if tail.startswith("percentage") or tail == "pp":
                unit = "points"
            elif tail in {"%", "percent", "per cent"}:
                unit = "percent"
            elif tail == "x":
                unit = "multiple"
            elif m["usd"]:
                unit = "usd"
            else:
                unit = "plain"
            bracketed = bool(m["open2"]) or (bool(m["open"]) and bool(m["usd"]))
            negative = bool(m["sign"] or m["sign2"]) or (bracketed and unit in {"usd", "percent"})
            scale = _SCALES.get(tail, 1.0)
            figure = Stated(m[0].strip(), float(digits), decimals, unit, scale, negative)
            out.append((figure, sentence))
    return out


def _target(  # noqa: PLR0911 - one early return per unit rule
    figure: Stated, expected: NumericExpectation
) -> float | None:
    """The expected value in the unit the figure is written in, or None when the units disagree."""
    if expected.unit == "ratio":
        if figure.unit == "percent":
            return expected.value * 100
        if figure.unit == "multiple" or (figure.unit == "plain" and figure.scale == 1.0):
            # A bare fraction needs two decimals to mean anything: "0" or "1" is not a ratio.
            return expected.value if figure.decimals >= 2 else None
        return None
    if figure.unit not in {"usd", "plain"}:
        return None
    if expected.unit == "usd_per_share":
        return expected.value if figure.scale == 1.0 else None
    if figure.scale == 1.0 and "," not in figure.text:
        return None  # "$391" is not $391 billion: the scale is missing
    return expected.value / figure.scale


def _signed(figure: Stated, sentence: str, expected: float) -> float:
    if figure.negative:
        return -figure.value
    if expected < 0 and _DOWN.search(sentence):
        return -figure.value  # "fell by 5.0%" states -5.0%
    return figure.value


def figure_matches(
    text: str, expected: NumericExpectation, *, min_decimals: int | None = None
) -> bool:
    for figure, sentence in stated_figures(text):
        target = _target(figure, expected)
        if target is None or (min_decimals is not None and figure.decimals < min_decimals):
            continue
        value = _signed(figure, sentence, expected.value)
        limit = abs(target) * expected.rel_tol
        if abs(value - target) > max(limit, 1e-12):
            continue
        if round_half_up(target, figure.decimals) == round_half_up(value, figure.decimals):
            return True
    return False


def _says_it_fell(text: str, expected: NumericExpectation) -> bool:
    """The right size with the wrong direction: "fell by 32.9%" when it rose by 32.9%."""
    if expected.value <= 0 or expected.unit != "ratio":
        return False
    down = re.compile(
        r"\b(?:fell|declined|decreased|dropped|shrank)\s+(?:by\s+)?(?:about\s+)?"
        r"[\d.,]+\s*(?:%|percent)",
        re.IGNORECASE,
    )
    return bool(down.search(text))


def grade(  # noqa: PLR0911 - an ordered list of rules reads best as early returns
    question: str, expected: Expected, answer: Answer | None, *, reference_verified: bool = True
) -> Verdict:
    """Grade one answer against its reference. Never raises on a missing or malformed answer."""
    if not expected.abstain and expected.numeric is None and not expected.answer_contains:
        return Verdict(Grade.NOT_EVALUATED, "no reference answer exists for this question")
    if answer is None:
        return Verdict(Grade.INCORRECT, "the system produced no answer")
    if expected.abstain:
        if answer.abstained:
            return Verdict(Grade.CORRECT, "declined, as it should")
        return Verdict(Grade.INCORRECT, "answered a question it should decline")
    if not reference_verified:
        return Verdict(Grade.UNVERIFIED, "the reference answer could not be confirmed")
    if answer.abstained:
        return Verdict(Grade.INCORRECT, "declined a question that has an answer")
    if missing := _missing_names(answer.text, expected.answer_contains):
        return Verdict(Grade.INCORRECT, f"does not name {', '.join(missing)}")
    if expected.numeric is None:
        return Verdict(Grade.CORRECT, "names the expected company")
    decimals = requested_decimals(question)
    if figure_matches(answer.text, expected.numeric, min_decimals=decimals):
        if _says_it_fell(answer.text, expected.numeric):
            return Verdict(Grade.INCORRECT, "states the right size but the wrong direction")
        return Verdict(Grade.CORRECT, "states the expected figure, correctly rounded")
    shown = _describe(expected.numeric)
    if expected.answer_contains:
        return Verdict(Grade.PARTIALLY_CORRECT, f"right company, but the figure should be {shown}")
    return Verdict(Grade.INCORRECT, f"no stated figure rounds to the expected {shown}")


def _missing_names(text: str, names: Sequence[str]) -> list[str]:
    lowered = text.lower()
    return [n for n in names if n.lower() not in lowered]


def _describe(expected: NumericExpectation) -> str:
    if expected.unit == "ratio":
        return f"{round_half_up(expected.value * 100, 2)}%"
    if expected.unit == "usd_per_share":
        return f"${round_half_up(expected.value, 2)}"
    return f"${round_half_up(expected.value / 1e6, 0):,} million"
