"""Company comparison: up to four companies on one figure, for a year they share."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from finsight.ui.client import ApiClient, ApiError
from finsight.ui.components.charts import CONFIG, lines
from finsight.ui.components.text import CALCULATION, FIGURES, display, plain_dollars, why_missing

st.set_page_config(page_title="FinSight - Company comparison", layout="wide")
st.title("Company comparison")
st.caption(f"**{CALCULATION}S** from reported SEC data")

api = ApiClient()
try:
    companies = {c["ticker"]: c for c in api.companies() if c["fiscal_years"]}
except ApiError as exc:
    st.error("The company list could not be loaded. Please reload the page.")
    st.caption(f"Details: {exc}")
    st.stop()

left, right = st.columns([3, 1])
chosen = left.multiselect(
    "Companies (two to four)", list(companies), default=list(companies)[:3], max_selections=4,
    format_func=lambda t: companies[t]["name"],
)  # fmt: skip
metric = right.selectbox("Figure", list(FIGURES), format_func=lambda m: FIGURES[m][0])
if len(chosen) < 2:
    st.info("Pick at least two companies.")
    st.stop()

label, kind = FIGURES[metric]
values: dict[str, dict[int, float]] = {}
try:
    for t in chosen:
        if kind == "usd":
            points = api.financials(t, [metric])["metrics"][metric]
        else:
            points = api.ratios(t, [metric])["ratios"][metric]["points"]
        values[t] = {p["fiscal_year"]: p["value"] for p in points}
except ApiError as exc:
    st.error("Some figures could not be loaded. Please try another selection.")
    st.caption(f"Details: {exc}")
    st.stop()

for t in [t for t in chosen if not values[t]]:
    reason = why_missing(companies[t]["known_gaps"], metric)
    st.info(f"{companies[t]['name']} does not report {label.lower()}. {reason}")
have = [t for t in chosen if values[t]]
shared = sorted(set.intersection(*(set(values[t]) for t in have))) if have else []
if len(have) < 2 or not shared:
    st.stop()

chart = st.container()  # above the year menu, which decides the shaded year
year = st.selectbox("Rank by fiscal year", shared[::-1], format_func=lambda y: f"FY{y}")
rows = [
    {"year": y, "series": t, "value": v}
    for t in have
    for y, v in sorted(values[t].items())
    if y in shared
]
with chart:
    st.caption(f"{label}{', US dollars, billions' if kind == 'usd' else ''}. FY{year} is shaded.")
    st.plotly_chart(lines(rows, kind=kind, chosen=year), key="compare", config=CONFIG)
ranked = sorted(have, key=lambda t: -values[t][year])
st.dataframe(
    pd.DataFrame(
        [
            {
                "Rank": i,
                "Company": f"{companies[t]['name']} ({t})",
                f"{label}, FY{year}": display(values[t][year], kind),
                "Fiscal year ends (MM-DD)": companies[t]["fiscal_year_end"],
            }
            for i, t in enumerate(ranked, start=1)
        ]
    ),
    hide_index=True,
)
st.caption(
    f"Only years all of these companies have are shown, up to FY{shared[-1]}. Companies close their "
    "books in different months, so the same fiscal year can cover different calendar periods."
)
if metric in {"net_income", "net_margin", "roe", "roa"}:
    for t in have:
        if companies[t]["caution"] and year in companies[t]["caution_years"]:
            st.warning(plain_dollars(companies[t]["caution"]))
