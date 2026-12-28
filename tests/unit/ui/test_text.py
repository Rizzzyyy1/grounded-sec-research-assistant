"""Small text helpers of the pages."""

from __future__ import annotations

import pytest

from finsight.ui.components.text import (
    REPOSITORY,
    excerpt,
    link_to_repository,
    plain_words,
    why_missing,
)

pytestmark = pytest.mark.unit
PASSAGE = (
    "We sell chips.  " + "Demand is strong. " * 12 + "New export controls may limit sales in China."
)


def test_an_excerpt_shows_where_the_words_appear() -> None:
    text = excerpt(PASSAGE, "export controls")
    assert "export controls may limit" in text and text.startswith("... ") and len(text) < 110


def test_an_excerpt_starts_at_the_beginning_when_no_word_is_found() -> None:
    assert excerpt(PASSAGE, "dividends").startswith("We sell chips. Demand")
    assert excerpt("Short.", "x") == "Short."
    assert excerpt("a" * 200, "zz").endswith(" ...")


def test_symbols_in_quoted_text_stay_symbols() -> None:
    assert plain_words("*[a](b)_") == r"\*\[a\](b)\_"


def test_a_missing_margin_gives_the_reason_of_the_figure_behind_it() -> None:
    gaps = {"operating_income": "J&J does not report an operating income line."}
    assert why_missing(gaps, "operating_margin") == gaps["operating_income"]
    assert "not disclosed" in why_missing(gaps, "current_ratio")


def test_links_between_reports_open_on_github() -> None:
    text = link_to_repository("[all](financial_check.md) and [SEC](https://www.sec.gov/x.md)")
    assert (
        text
        == f"[all]({REPOSITORY}/reports/financial_check.md) and [SEC](https://www.sec.gov/x.md)"
    )
