"""Evaluation and methodology: headline results with their limits, then the full tables."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from finsight.ui.components.text import link_to_repository, plain_dollars

st.set_page_config(page_title="FinSight - Evaluation", layout="wide")
st.title("Evaluation and methodology")

REPORTS = Path("reports")
summary = REPORTS / "evaluation_summary.md"
if summary.is_file():
    st.markdown(link_to_repository(plain_dollars(summary.read_text(encoding="utf-8"))))
else:
    st.info("The evaluation summary is not included in this copy.")

DETAILS = {
    "grading_comparison.md": "How the AI answers were re-graded",
    "RESULTS.md": "Full result tables, graded with the original rule",
}
for name, title in DETAILS.items():
    path = REPORTS / name
    if path.is_file():
        with st.expander(title):
            st.markdown(plain_dollars(path.read_text(encoding="utf-8")))

ablations = sorted(REPORTS.glob("ablation*.md"))
if ablations:
    with st.expander("Retrieval experiments on development questions"):
        for f in ablations:
            st.markdown(f"**{f.stem.replace('_', ' ')}**")
            st.markdown(plain_dollars(f.read_text(encoding="utf-8")))

runs = sorted((REPORTS / "runs").glob("*/summary.md"), reverse=True)
if runs:
    with st.expander("Recorded runs on this machine"):
        choice = st.selectbox("Run", runs, format_func=lambda p: p.parent.name)
        st.markdown(plain_dollars(choice.read_text(encoding="utf-8")))
