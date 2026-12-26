"""Saved answers from one recorded evaluation run of the LLM agent - every question, unfiltered."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from finsight.ui.components.text import plain_dollars

st.set_page_config(page_title="Saved AI answers - FinSight", page_icon="📊", layout="wide")
st.title("Saved AI answers")

SAVED = Path("demo_data") / "saved_answers.json"
LABELS = {True: "✅ Correct", False: "❌ Incorrect", None: "➖ Not scored"}

if not SAVED.is_file():
    st.info("None yet - run `python scripts/build_demo_bundle.py`.")
    st.stop()

saved = json.loads(SAVED.read_text(encoding="utf-8"))
answers = saved["answers"]
scored = [a for a in answers if a["correct"] is not None]
n_correct = sum(a["correct"] for a in scored)

st.caption(f"Model: {saved['model']} - recorded run: {saved['run']} - nothing here runs live.")
st.markdown(
    f"All {len(answers)} questions from one evaluation run are shown, including the failures. "
    f"The {len(scored)} questions with a checkable answer were scored automatically: "
    f"**{n_correct} of {len(scored)} correct**. This question set was looked at while fixing the "
    "agent, so the score is not from untouched data."
)

choice = st.radio("Show", ["All", *LABELS.values()], horizontal=True)
for a in answers:
    label = LABELS[a["correct"]]
    if choice not in ("All", label):
        continue
    with st.expander(plain_dollars(f"{label} - {a['question']}")):
        st.markdown(plain_dollars(a["text"]))
        for c in a["citations"]:
            source = f"{c['ticker']} FY{c['fiscal_year']}"
            st.markdown(f"[{c['source_id']}: {source}]({c['url']})")
        for w in a["warnings"]:
            st.warning(plain_dollars(w))
