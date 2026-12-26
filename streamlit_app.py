"""Entrypoint of the public demo (Streamlit Community Cloud, or ``streamlit run`` locally).

Runs the API inside this process and shows the ordinary FinSight pages on top of it.
See docs/DEMO.md.
"""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from finsight.api.demo import start_demo

ROOT = Path(__file__).resolve().parent
UI = ROOT / "src" / "finsight" / "ui"


@st.cache_resource(show_spinner="Loading 60 annual reports. This happens once after the app wakes up...")
def demo_url() -> str:
    return start_demo(ROOT)


os.environ["FINSIGHT_API_URL"] = demo_url()

st.navigation(
    [
        st.Page(UI / "pages" / "1_Ask.py", title="Research assistant", default=True),
        st.Page(UI / "pages" / "2_Company_Explorer.py", title="Company overview"),
        st.Page(UI / "pages" / "3_Compare.py", title="Company comparison"),
        st.Page(UI / "pages" / "4_Filing_Search.py", title="SEC filing search"),
        st.Page(UI / "pages" / "5_Saved_AI_Answers.py", title="Recorded AI answers"),
        st.Page(UI / "pages" / "6_Evaluation.py", title="Evaluation and methodology"),
    ]
).run()
