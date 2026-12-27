"""Recorded AI answers from one evaluation run - every question, unfiltered."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from finsight.ui.components.text import RECORDED, plain_dollars

st.set_page_config(page_title="FinSight - Recorded AI answers", layout="wide")
st.title("Recorded AI answers")

SAVED = Path("demo_data") / "saved_answers.json"
GRADES = {
    "correct": "Correct",
    "partially_correct": "Partially correct",
    "incorrect": "Incorrect",
    "unverified": "Unverified",
    "not_evaluated": "Not evaluated",
}

if not SAVED.is_file():
    st.info("No recorded answers are included in this copy.")
    st.stop()

saved = json.loads(SAVED.read_text(encoding="utf-8"))
answers, counts = saved["answers"], saved["counts"]
graded = [a for a in answers if a["originally_correct"] is not None]
before = sum(a["originally_correct"] for a in graded)

st.warning(
    f"**{RECORDED}.** Nothing on this page is generated live. A small AI model ({saved['model']}) "
    "wrote these answers during testing, and they are shown exactly as written."
)
shown = [(label, counts[g]) for g, label in GRADES.items() if counts[g]]
for column, (label, count) in zip(st.columns(len(shown)), shown, strict=True):
    column.metric(label, count)
st.markdown(
    f"All {len(answers)} questions from one run are here. **{counts['correct']} of the {len(graded)} with a "
    f"reference answer are correct.** An earlier, looser rule counted {before}, because it accepted growth "
    "rates that were slightly wrong. The other answers were never checked, so nothing is claimed about "
    "them. These questions were reused while the system was being fixed, so this is not an independent test."
)

failures = [a for a in answers if a["failed_response"]]
flagged = [a for a in answers if a["warnings"] and not a["failed_response"]]
st.markdown(
    f"* **Incorrect** ({counts['incorrect']}): the answer disagrees with the SEC figures.\n"
    f"* **Unsupported** ({len(flagged)}): an automatic check found a figure or statement without a source. "
    "The answer can have any grade.\n"
    f"* **Model failures** ({len(failures)}): the model wrote no answer at all. They count as not evaluated."
)

FILTERS = {f"All ({len(answers)})": answers}
FILTERS |= {
    f"{label} ({counts[g]})": [a for a in answers if a["grade"] == g]
    for g, label in GRADES.items()
    if counts[g]
}
FILTERS |= {f"Unsupported ({len(flagged)})": flagged, f"Model failures ({len(failures)})": failures}
choice = st.radio("Show", list(FILTERS), horizontal=True)
for a in FILTERS[choice]:
    label = GRADES[a["grade"]] + (", model failure" if a["failed_response"] else "")
    with st.expander(plain_dollars(f"{label}: {a['question']}")):
        if a["failed_response"]:
            # A warning, not an error: this happened during testing, and the page itself works.
            st.warning(
                "**Recorded model failure.** During testing the model printed an internal command "
                "instead of an answer. This is what it printed:"
            )
            st.code(a["text"], language=None)
        else:
            st.markdown(plain_dollars(a["text"]))
        st.caption(
            plain_dollars(
                f"Grade: {GRADES[a['grade']]}. {a['reason'][0].upper()}{a['reason'][1:]}."
            )
        )
        if a["originally_correct"] and a["grade"] != "correct":
            st.caption("The original, looser rule marked this answer correct.")
        for c in a["citations"]:
            st.markdown(
                f"* [{c['source_id']}: {c['ticker']} FY{c['fiscal_year']}, sec.gov]({c['url']})"
            )
        if a["warnings"] and not a["failed_response"]:
            st.info("**Unsupported.** An automatic check could not match this to a source:")
        for w in a["warnings"]:
            st.caption(plain_dollars(f"Automatic check: {w}"))
