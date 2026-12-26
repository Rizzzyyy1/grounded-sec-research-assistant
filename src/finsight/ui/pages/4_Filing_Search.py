"""SEC filing explorer: keyword or hybrid search over the text of the annual reports."""

from __future__ import annotations

import streamlit as st

from finsight.ui.client import ApiClient, ApiError
from finsight.ui.components.text import SEARCH, plain_dollars

st.set_page_config(page_title="FinSight - SEC filing search", layout="wide")
st.title("SEC filing search")

ALL = "All"
TEXT_YEARS = (2025, 2024, 2023, 2022, 2021)

api = ApiClient()
try:
    companies = {c["ticker"]: c["name"] for c in api.companies()}
    embedding = str(api.ready().get("embedding_model", ""))
except ApiError as exc:
    st.error("Filing search is not available right now. Please reload the page.")
    st.caption(f"Details: {exc}")
    st.stop()
st.caption(f"**{SEARCH if embedding.startswith('none') else 'LIVE DOCUMENT SEARCH'}** in 60 annual reports (10-K)")

with st.form("search"):
    words = st.text_input("Words to look for", max_chars=300, placeholder="export controls")
    left, right = st.columns(2)
    ticker = left.selectbox(
        "Company", [ALL, *companies], format_func=lambda t: companies.get(t, "All companies")
    )
    year = right.selectbox(
        "Fiscal year", [ALL, *TEXT_YEARS], format_func=lambda y: "All years" if y == ALL else f"FY{y}"
    )
    go = st.form_submit_button("Search", type="primary")

if not go:
    st.stop()
if len(words.strip()) < 3:
    st.info("Type at least three characters.")
    st.stop()
try:
    found = api.search(
        words.strip(), None if ticker == ALL else ticker, None if year == ALL else int(year)
    )
except ApiError as exc:
    st.error("That search could not be completed. Please try other words.")
    st.caption(f"Details: {exc}")
    st.stop()
if not found:
    st.info("No passages contain those words. Try fewer or more general words.")
    st.stop()

st.caption(
    f"{len(found)} closest passages, best match first. Ranking is by wording: on 15 test questions the "
    "expected section was among the top eight 8 times, so read the source before relying on a result."
)
for p in found:
    title = f"{companies.get(p['ticker'], p['ticker'])}, {p['form']} FY{p['fiscal_year']}, Item {p['item']}"
    with st.expander(f"{title} - {p['item_title']}" if p["item_title"] else title):
        st.markdown(plain_dollars(p["text"]))
        st.markdown(f"[Open the filing on sec.gov]({p['source_url']})")
