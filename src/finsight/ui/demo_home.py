"""Home page of the public demo: what it does, and what is live versus saved."""

from __future__ import annotations

import streamlit as st

from finsight.ui.client import ApiClient, ApiError

st.set_page_config(page_title="FinSight demo", page_icon="📊", layout="wide")
st.title("FinSight")
st.markdown(
    "Ask questions about 12 large US companies. Figures come from the structured data companies "
    "file with the SEC, and text answers quote the annual reports they came from."
)

try:
    info = ApiClient().ready()
except ApiError as exc:
    st.error(f"The demo could not load its data: {exc}")
    st.stop()

col1, col2 = st.columns(2)
col1.metric("Companies", info["companies_with_facts"])
col2.metric("Searchable passages", f"{info['index_chunks']:,}")

st.subheader("Try these on the Ask page")
st.markdown(
    """
* By what percentage did Nvidia's revenue grow from fiscal 2023 to fiscal 2025?
* Which company had the higher net margin in fiscal 2024, Coca-Cola or Walmart, and what was it?
* Should I buy Tesla stock? *(it declines)*
"""
)

st.subheader("What runs live here")
st.markdown(
    """
* **Live:** figures, ratios, comparisons and charts, calculated from SEC data by tested code.
* **Live, but basic:** text questions. Without an AI model, this demo finds passages by keyword
  and quotes them, so some answers will miss the point.
* **Saved:** answers written by a small AI model (Llama 3.2 3B) during evaluation, mistakes
  included. See *Saved AI answers*.
"""
)
st.caption("Not investment advice. Verify every figure against the cited source.")
