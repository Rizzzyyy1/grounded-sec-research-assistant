"""Text helpers shared by the pages."""

from __future__ import annotations


def plain_dollars(text: str) -> str:
    """Escape ``$`` so Streamlit shows amounts literally.

    Unescaped, two amounts in one answer ("from $211,915 million to $281,724 million") are taken as
    LaTeX delimiters and everything between them is rendered as a formula.
    """
    return text.replace("$", "\\$")
