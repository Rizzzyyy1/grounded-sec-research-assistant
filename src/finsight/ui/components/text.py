"""Wording and small text helpers shared by the pages."""

from __future__ import annotations

CALCULATION = "LIVE FINANCIAL CALCULATION"
SEARCH = "LIVE KEYWORD DOCUMENT SEARCH"
RECORDED = "RECORDED AI RESPONSES"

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


def display(value: float, kind: str) -> str:
    """One figure in the unit used everywhere on the pages; plain text, not Markdown."""
    if kind == "ratio":
        return f"{value:.1%}"
    if kind == "multiple":
        return f"{value:.2f}x"
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value) / 1e9:,.1f}B"
