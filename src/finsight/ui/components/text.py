"""Wording and small text helpers shared by the pages."""

from __future__ import annotations

import re

CALCULATION = "LIVE FINANCIAL CALCULATION"
SEARCH = "LIVE KEYWORD DOCUMENT SEARCH"
RECORDED = "RECORDED AI RESPONSES"
REPOSITORY = "https://github.com/Rizzzyyy1/grounded-sec-research-assistant/blob/main"

#: Figures the pages offer: canonical name -> (label, kind). Kinds match the chart helpers.
FIGURES: dict[str, tuple[str, str]] = {
    "revenue": ("Revenue", "usd"),
    "net_income": ("Net income", "usd"),
    "operating_cash_flow": ("Operating cash flow", "usd"),
    "total_assets": ("Total assets", "usd"),
    "gross_margin": ("Gross margin", "ratio"),
    "operating_margin": ("Operating margin", "ratio"),
    "net_margin": ("Net margin", "ratio"),
    "roe": ("Return on equity", "ratio"),
    "roa": ("Return on assets", "ratio"),
    "current_ratio": ("Current ratio", "multiple"),
}


def plain_dollars(text: str) -> str:
    """Escape ``$`` so Streamlit shows amounts literally.

    Unescaped, two amounts in one answer ("from $211,915 million to $281,724 million") are taken as
    LaTeX delimiters and everything between them is rendered as a formula.
    """
    return text.replace("$", "\\$")


def plain_words(text: str) -> str:
    """Quoted text shown where Markdown is read: its own symbols must not turn into formatting."""
    return re.sub(r"([\\*_\[\]`#~<>|])", r"\\\1", text)


def link_to_repository(markdown: str, folder: str = "reports") -> str:
    """Links between report files work on GitHub but not inside the app, so point them there."""
    return re.sub(r"\]\(([\w-]+\.md)(#[\w-]+)?\)", rf"]({REPOSITORY}/{folder}/\1\2)", markdown)


def display(value: float, kind: str) -> str:
    """One figure in the unit used everywhere on the pages; plain text, not Markdown."""
    if kind == "ratio":
        return f"{value:.1%}"
    if kind == "multiple":
        return f"{value:.2f}x"
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value) / 1e9:,.1f}B"


#: A margin has no reason of its own when the figure it is made from is the one not reported.
_MADE_FROM = {"operating_margin": "operating_income", "gross_margin": "gross_profit"}


def why_missing(known_gaps: dict[str, str], figure: str) -> str:
    reason = known_gaps.get(figure) or known_gaps.get(_MADE_FROM.get(figure, ""))
    return reason or "It does not apply to this company or is not disclosed."


def excerpt(text: str, words: str, width: int = 90) -> str:
    """The part of a passage where the search words first appear, on one line."""
    flat = " ".join(text.split())
    places = [flat.lower().find(w) for w in words.lower().split() if len(w) > 2]
    first = min((p for p in places if p >= 0), default=0)
    start = flat.rfind(" ", 0, max(0, first - 20)) + 1 if first > 20 else 0
    end = start + width
    if end < len(flat):
        end = flat.rfind(" ", start, end) if " " in flat[start:end] else end
    return f"{'... ' if start else ''}{flat[start:end]}{' ...' if end < len(flat) else ''}"
