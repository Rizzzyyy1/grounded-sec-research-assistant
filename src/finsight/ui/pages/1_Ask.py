"""Research assistant: a question, an answer with its method named, and the SEC sources."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from finsight.ui.client import ApiClient, ApiError
from finsight.ui.components.citations import show_sources
from finsight.ui.components.text import CALCULATION, RECORDED, SEARCH, plain_dollars

st.set_page_config(page_title="FinSight - Research assistant", layout="wide")

#: Short labels, because a button cuts off a long one. The full question appears in the box.
EXAMPLES = {
    "Microsoft's revenue growth, 2023 to 2025": "How much did Microsoft's revenue grow from 2023 to 2025?",
    "Compare Apple and Microsoft": "Compare Apple and Microsoft",
    "Nvidia's latest net income": "What was Nvidia's latest net income?",
    "Amazon's revenue over time": "How has Amazon's revenue changed over time?",
    "J&J's legal proceedings in 2024": "What legal proceedings did Johnson & Johnson report in 2024?",
    "Should I put my savings in Tesla?": "Should I put my savings in Tesla?",
}


def use_example(question: str) -> None:
    st.session_state["question"] = question
    st.session_state["run"] = True


st.title("FinSight")
st.markdown(
    "Ask about the finances of 12 large US companies. Figures come from the structured data they file "
    "with the SEC, are calculated by tested code, and link to the filing they came from."
)

api = ApiClient()
try:
    ready, companies = api.ready(), api.companies()
except ApiError as exc:
    st.error("The research service is not available right now. Please reload the page in a minute.")
    st.caption(f"Details: {exc}")
    st.stop()

llm_provider = ready.get("llm_provider", "unknown")
llm_available = ready.get("llm_credentials", True)
is_demo = "public demo" in llm_provider

for column, (name, what) in zip(
    st.columns(3),
    [
        (f"{CALCULATION}S", "Figures, growth, ratios and comparisons, worked out as you ask."),
        (SEARCH, "Text answers quote annual reports found by keyword. No AI writes them."),
        (RECORDED, "Earlier answers from a small AI model, mistakes included, on their own page."),
    ],
    strict=True,
):
    with column.container(border=True, height="stretch"):
        st.markdown(f"**{name}**")
        st.caption(what)

mode = "auto"
if not is_demo:
    mode = st.sidebar.selectbox(
        "Mode", ["auto", "router", "rag", *(["agent"] if llm_available else [])],
        help="'agent' and 'auto' use whichever LLM `finsight serve` was started with.",
    )  # fmt: skip
    st.sidebar.caption(f"Agent/auto LLM: **{llm_provider}**")

st.markdown("**Try an example**")
labels = list(EXAMPLES)
for pair in zip(labels[::2], labels[1::2], strict=True):
    for column, example in zip(st.columns(2), pair, strict=True):
        column.button(example, on_click=use_example, args=(EXAMPLES[example],), width="stretch")

with st.form("ask"):
    question = st.text_input(
        "Your question", key="question", max_chars=500,
        placeholder="For example: What was Apple's operating margin in 2024?",
    )  # fmt: skip
    asked = st.form_submit_button("Ask", type="primary")

with st.expander("Companies and years covered"):
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Company": c["name"],
                    "Ticker": c["ticker"],
                    "Annual figures": f"FY{c['fiscal_years'][0]} to FY{c['fiscal_years'][-1]}",
                    "Latest year ended": c["latest_year_ended"],
                }
                for c in companies
                if c["fiscal_years"]
            ]
        ),
        hide_index=True,
    )
    st.caption(
        "Text search covers the annual reports for FY2021 to FY2025. This is a fixed snapshot: "
        "companies may have filed newer reports since."
    )

if not (asked or st.session_state.pop("run", False)):
    st.stop()
if len(question.strip()) < 3:
    st.info("Type a question first, or pick one of the examples.")
    st.stop()

with st.spinner("Working on it..."):
    try:
        result = api.query(question.strip(), mode)
    except ApiError as exc:
        st.error(
            "That question could not be answered because of an error. Please try rephrasing it."
        )
        st.caption(f"Details: {exc}")
        st.stop()

answer = result["answer"]
if answer["abstained"]:
    if answer["abstain_reason"] == "needs_clarification":
        st.info(plain_dollars(answer["text"]))
    else:
        st.warning(plain_dollars(answer["text"]))
else:
    by_tools = bool(answer["tool_calls"])
    st.caption(f"**{CALCULATION if by_tools else SEARCH}**")
    if not by_tools and answer["model"].startswith("extractive"):
        st.caption(
            "Sentences quoted from the filings because they share words with your question. They may "
            "not answer it: check the sources."
        )
    st.markdown(plain_dollars(answer["text"]))
    show_sources(answer["citations"])

if answer["warnings"]:
    with st.expander("Automatic checks flagged something"):
        for w in answer["warnings"]:
            st.markdown(f"* {plain_dollars(w)}")
if answer["tool_calls"]:
    with st.expander("How this was worked out"):
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Step": t["name"],
                        "Inputs": str(t["arguments"]),
                        "Milliseconds": round(t["latency_ms"]),
                        "Failed": t["is_error"],
                    }
                    for t in answer["tool_calls"]
                ]
            ),
            hide_index=True,
        )
cost, ms = answer["usage"]["cost_usd"], answer["latency_ms"]
st.caption(
    f"Answered in {'less than 1' if ms < 1 else f'{ms:.0f}'} ms"
    + (f" - model cost \\${cost:.4f}" if cost else "")
    + f". {plain_dollars(result['disclaimer'])}"
)
