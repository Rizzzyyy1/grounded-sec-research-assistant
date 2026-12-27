"""Company overview: one fiscal year's headline figures, the trend, and the filings behind them."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from finsight.ui.client import ApiClient, ApiError
from finsight.ui.components.charts import CONFIG, lines, money_bars
from finsight.ui.components.text import CALCULATION, FIGURES, display, plain_dollars, why_missing

st.set_page_config(page_title="FinSight - Company overview", layout="wide")
st.title("Company overview")
st.caption(f"**{CALCULATION}S** from reported SEC data")

MONEY = [m for m, (_label, kind) in FIGURES.items() if kind == "usd"]
RATIOS = [m for m, (_label, kind) in FIGURES.items() if kind != "usd"]
MARGINS = ["gross_margin", "operating_margin", "net_margin"]

api = ApiClient()
try:
    companies = {c["ticker"]: c for c in api.companies() if c["fiscal_years"]}
    left, right = st.columns([3, 1])
    ticker = left.selectbox(
        "Company", list(companies), format_func=lambda t: f"{companies[t]['name']} ({t})"
    )
    company = companies[ticker]
    years = company["fiscal_years"]
    year = right.selectbox("Fiscal year", years[::-1], format_func=lambda y: f"FY{y}")
    reported = api.financials(ticker, MONEY)["metrics"]
    ratios = api.ratios(ticker, RATIOS)["ratios"]
except ApiError as exc:
    st.error("This company's figures could not be loaded. Please reload the page.")
    st.caption(f"Details: {exc}")
    st.stop()

series = {m: {p["fiscal_year"]: p for p in points} for m, points in reported.items()}
series |= {m: {p["fiscal_year"]: p for p in s["points"]} for m, s in ratios.items()}
revenue = series["revenue"].get(year)
st.caption(
    f"{company['sector']}. FY{year} ended {revenue['period_end'] if revenue else 'on an unknown date'}. "
    f"The latest year in this dataset is FY{years[-1]}; newer filings may exist."
)
if company["caution"] and year in company["caution_years"]:
    st.warning(plain_dollars(company["caution"]))

for column, metric in zip(
    st.columns(4), ["revenue", "net_income", "operating_margin", "net_margin"], strict=True
):
    label, kind = FIGURES[metric]
    point = series[metric].get(year)
    if point is None:
        column.metric(label, "N/A", help="This company does not report it for this year.")
        continue
    change = None
    if year - 1 in series[metric]:
        try:
            g = api.growth(ticker, metric, year - 1, year)
            change = g["total_growth"] or g["change_in_points"]
        except ApiError:
            change = None  # the figure itself is still right; only the comparison is missing
    column.metric(
        label,
        display(point["value"], kind),
        f"{change.replace('percentage points', 'pts')} vs FY{year - 1}" if change else None,
    )

left, right = st.columns(2)
rows = [
    {"year": y, "series": FIGURES[m][0], "value": p["value"]}
    for m in ("revenue", "net_income")
    for y, p in sorted(series[m].items())
]
with left:
    st.subheader("Revenue and net income")
    st.caption(f"US dollars, billions. FY{year} is shaded.")
    if rows:
        st.plotly_chart(money_bars(rows, chosen=year), key="money", config=CONFIG)
rows = [
    {"year": y, "series": FIGURES[m][0], "value": p["value"]}
    for m in MARGINS
    for y, p in sorted(series[m].items())
]
with right:
    st.subheader("Margins")
    st.caption(f"Share of revenue. FY{year} is shaded.")
    if rows:
        st.plotly_chart(lines(rows, kind="ratio", chosen=year), key="margins", config=CONFIG)
    else:
        st.info("Margins are not available for this company.")

st.subheader("All figures")
table = {
    FIGURES[m][0]: {
        f"FY{y}": display(series[m][y]["value"], FIGURES[m][1]) if y in series[m] else "-"
        for y in years
    }
    for m in FIGURES
}
st.dataframe(pd.DataFrame(table).T)
missing = [m for m in FIGURES if not series[m]]
for m in missing:
    st.caption(f"{FIGURES[m][0]}: not reported. {why_missing(company['known_gaps'], m)}")

with st.expander("Formulas and SEC sources"):
    for m in RATIOS:
        st.markdown(f"* **{FIGURES[m][0]}** = `{ratios[m]['formula']}`")
    for m in MONEY:
        point = series[m].get(year)
        if point and point["source_url"]:
            st.markdown(f"* {FIGURES[m][0]}, FY{year}: [filing on sec.gov]({point['source_url']})")
