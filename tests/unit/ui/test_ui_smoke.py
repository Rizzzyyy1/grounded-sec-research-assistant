"""Streamlit pages render against a stubbed API client (no server, no network)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from finsight.ui.client import ApiError

pytestmark = pytest.mark.unit
UI = Path(__file__).resolve().parents[3] / "src" / "finsight" / "ui"

ANSWER = {
    "answer": {
        "question": "q", "text": "Apple's revenue for fiscal 2024 was $391,035 million.", "abstained": False,
        "abstain_reason": None, "model": "router-v1", "query_type": "numeric", "latency_ms": 12.0,
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}, "warnings": [],
        "citations": [{"source_id": "S1", "kind": "passage", "ticker": "AAPL", "form": "10-K", "fiscal_year": 2024,
                       "item": "7", "url": "https://sec.gov/x", "quote": "Net sales were $391,035 million.",
                       "metric": None}],
        "tool_calls": [{"name": "get_financial_metric", "arguments": {"ticker": "AAPL"}, "latency_ms": 3.0, "is_error": False}],
    },
    "mode": "router", "disclaimer": "Not investment advice.",
}  # fmt: skip


class StubClient:
    def __init__(self, *_a: Any, **_k: Any) -> None: ...

    def ready(self) -> dict[str, Any]:
        return {"status": "ready", "index_chunks": 23221, "embedding_model": "bge", "companies_with_facts": 12,
                "llm_credentials": False, "llm_provider": "none: llm_provider=auto but no Claude credentials",
                "default_mode": "router"}  # fmt: skip

    def query(self, question: str, mode: str = "auto") -> dict[str, Any]:
        return ANSWER

    def companies(self) -> list[dict[str, Any]]:
        return [
            {
                "ticker": t,
                "name": f"{t} Inc.",
                "sector": "IT",
                "fiscal_year_end": "09-30",
                "known_gaps": {},
                "caution": None,
                "caution_years": [],
                "fiscal_years": [2023, 2024],
                "latest_year_ended": "2024-09-28",
            }
            for t in ("AAPL", "MSFT")
        ]

    def financials(
        self, ticker: str, metrics: list[str], years: str | None = None
    ) -> dict[str, Any]:
        pts = [
            {
                "fiscal_year": y,
                "fiscal_period": "FY",
                "value": 1e9 * y,
                "unit": "USD",
                "period_end": f"{y}-09-28",
                "xbrl_tag": "Revenues",
                "derived": False,
                "source_url": "https://sec.gov/x",
            }
            for y in (2023, 2024)
        ]
        return {"ticker": ticker, "metrics": dict.fromkeys(metrics, pts)}

    def ratios(self, ticker: str, names: list[str], years: str | None = None) -> dict[str, Any]:
        pts = [{"fiscal_year": y, "value": 0.4 + y / 1e5, "formatted": "40%"} for y in (2023, 2024)]
        return {
            "ticker": ticker,
            "ratios": {
                n: {"label": n, "formula": "a / b", "points": pts, "skipped": {}} for n in names
            },
        }

    def growth(self, ticker: str, metric: str, start: int, end: int) -> dict[str, Any]:
        return {"total_growth": "5.0%", "change_in_points": None}

    def search(
        self, query: str, ticker: str | None = None, year: int | None = None, k: int = 8
    ) -> list[dict[str, Any]]:
        if query == "nothing here":
            return []
        return [{"ticker": "AAPL", "form": "10-K", "fiscal_year": 2024, "item": "1A",
                 "item_title": "Risk Factors", "source_url": "https://sec.gov/x",
                 "text": "Costs of $5 and $6."}]  # fmt: skip


@pytest.fixture(autouse=True)
def _stub_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("finsight.ui.client.ApiClient", StubClient)


def run(script: str) -> AppTest:
    at = AppTest.from_file(str(UI / script), default_timeout=30)
    return at.run()


def test_home_shows_status_and_the_router_warning() -> None:
    at = run("app.py")
    assert not at.exception
    assert [m.value for m in at.metric][:2] == ["23,221", "12"]
    assert any("No LLM is available" in w.value and "--llm ollama" in w.value for w in at.warning)


def ask(at: AppTest, question: str) -> AppTest:
    at.text_input[0].set_value(question)
    return press(at, "Ask")


def press(at: AppTest, label: str) -> AppTest:
    return next(b for b in at.button if b.label == label).click().run()


def shown(at: AppTest) -> str:
    """All text on the page, for assertions about wording."""
    kinds = (at.markdown, at.caption, at.info, at.warning, at.error)
    return "\n".join(str(e.value) for kind in kinds for e in kind)


# ------------------------------------------------------------------ research assistant
def test_ask_page_shows_which_llm_serves_agent_mode() -> None:
    at = run("pages/1_Ask.py")
    assert any("Agent/auto LLM" in c.value for c in at.sidebar.caption)


def test_ask_page_offers_agent_mode_only_when_an_llm_is_available() -> None:
    assert "agent" not in run("pages/1_Ask.py").sidebar.selectbox[0].options


def test_ask_page_labels_the_three_kinds_of_content() -> None:
    text = shown(run("pages/1_Ask.py"))
    for label in (
        "LIVE FINANCIAL CALCULATIONS", "LIVE KEYWORD DOCUMENT SEARCH", "RECORDED AI RESPONSES"
    ):  # fmt: skip
        assert f"**{label}**" in text


def test_ask_page_renders_answer_sources_and_trace() -> None:
    at = ask(run("pages/1_Ask.py"), "What was Apple's revenue in fiscal 2024?")
    assert not at.exception
    assert any("\\$391,035 million" in m.value for m in at.markdown)  # escaped: not a formula
    assert "**LIVE FINANCIAL CALCULATION**" in shown(at)
    assert any("[S1] AAPL 10-K FY2024" in e.label for e in at.expander)
    assert any("How this was worked out" in e.label for e in at.expander)


def test_an_example_question_is_asked_with_one_click() -> None:
    at = press(run("pages/1_Ask.py"), "Compare Apple and Microsoft")
    assert not at.exception and at.text_input[0].value == "Compare Apple and Microsoft"
    assert any("391,035 million" in m.value for m in at.markdown)


def test_an_empty_question_gets_a_hint_not_an_error() -> None:
    at = ask(run("pages/1_Ask.py"), "")
    assert not at.exception and not at.error and "Type a question first" in shown(at)


def stub_answer(monkeypatch: pytest.MonkeyPatch, **changes: Any) -> None:
    class Changed(StubClient):
        def query(self, question: str, mode: str = "auto") -> dict[str, Any]:
            return {**ANSWER, "answer": {**ANSWER["answer"], **changes}}

    monkeypatch.setattr("finsight.ui.client.ApiClient", Changed)


def test_quoted_text_is_not_presented_as_a_calculation_or_as_ai(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_answer(monkeypatch, tool_calls=[], model="extractive-v1")
    text = shown(ask(run("pages/1_Ask.py"), "What risks does Apple describe?"))
    assert "**LIVE KEYWORD DOCUMENT SEARCH**" in text and "They may not answer it" in text
    assert "**LIVE FINANCIAL CALCULATION**" not in text


def test_a_refusal_is_shown_without_an_answer_label(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_answer(monkeypatch, abstained=True, abstain_reason="out_of_scope", text="No advice.")
    at = ask(run("pages/1_Ask.py"), "Should I buy Apple?")
    assert [w.value for w in at.warning] == ["No advice."]
    assert "**LIVE FINANCIAL CALCULATION**" not in shown(at)


def test_ask_page_renders_a_fact_citation_without_a_form_or_item(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fact-kind Citation (agent/tools.py::_register_fact) has no form/item - only a passage
    does. Regression: the page unconditionally read c['form']/c['item'] and crashed on this."""
    citation = {
        "source_id": "S1", "kind": "fact", "ticker": "AAPL", "fiscal_year": 2024,
        "url": "https://sec.gov/x", "quote": "Revenue: $391,035 million (XBRL tag Revenues)",
        "metric": "revenue", "form": None, "item": None,
    }  # fmt: skip
    stub_answer(monkeypatch, citations=[citation])
    at = ask(run("pages/1_Ask.py"), "What was Apple's revenue in fiscal 2024?")
    assert not at.exception
    assert any("[S1] AAPL FY2024 - revenue (XBRL)" in e.label for e in at.expander)


@pytest.mark.parametrize("page", ["1_Ask", "2_Company_Explorer", "3_Compare", "4_Filing_Search"])
def test_an_unreachable_service_gives_a_readable_message(
    page: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Down(StubClient):
        def ready(self) -> dict[str, Any]:
            raise ApiError("cannot reach the API")

        def companies(self) -> list[dict[str, Any]]:
            raise ApiError("cannot reach the API")

    monkeypatch.setattr("finsight.ui.client.ApiClient", Down)
    at = run(f"pages/{page}.py")
    assert not at.exception and len(at.error) == 1


# ------------------------------------------------------------------ the other pages
def test_overview_shows_the_latest_year_with_changes() -> None:
    at = run("pages/2_Company_Explorer.py")
    assert not at.exception and at.selectbox[1].value == 2024
    revenue = at.metric[0]
    assert (revenue.label, revenue.value, revenue.delta) == (
        "Revenue",
        "$2,024.0B",
        "5.0% vs FY2023",
    )


def test_overview_first_year_has_no_change_to_show() -> None:
    at = run("pages/2_Company_Explorer.py")
    at.selectbox[1].set_value(2023).run()
    assert not at.exception and not at.metric[0].delta


def test_compare_ranks_companies_and_needs_two() -> None:
    at = run("pages/3_Compare.py")
    assert not at.exception and list(at.dataframe[0].value["Rank"]) == [1, 2]
    assert "Revenue, FY2024" in at.dataframe[0].value
    at.selectbox[1].set_value(2023).run()
    assert "Revenue, FY2023" in at.dataframe[0].value and "FY2023 is shaded" in shown(at)
    at.multiselect[0].set_value(["AAPL"]).run()
    assert not at.exception and "at least two companies" in shown(at)


def test_filing_search_lists_passages_and_handles_no_match() -> None:
    at = run("pages/4_Filing_Search.py")
    at.text_input[0].set_value("export controls")
    press(at, "Search")
    assert not at.exception and "AAPL Inc., 10-K FY2024, Item 1A" in at.expander[0].label
    assert "Costs of \\$5" in at.expander[0].label  # tells results from the same section apart
    at.text_input[0].set_value("nothing here")
    press(at, "Search")
    assert "No passages contain those words" in shown(at)


@pytest.mark.parametrize(("choice", "sent"), [("All years", None), ("FY2023", 2023)])
def test_filing_search_sends_the_chosen_year(
    choice: str, sent: int | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[int | None] = []

    class Recorder(StubClient):
        def search(
            self, query: str, ticker: str | None = None, year: int | None = None, k: int = 8
        ) -> list[dict[str, Any]]:
            asked.append(year)
            return super().search(query, ticker, year, k)

    monkeypatch.setattr("finsight.ui.client.ApiClient", Recorder)
    at = run("pages/4_Filing_Search.py")
    at.text_input[0].set_value("export controls")
    at.selectbox[1].set_value(choice)
    press(at, "Search")
    assert not at.exception and asked == [sent]


def test_evaluation_page_handles_no_reports_yet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # no reports/ directory here
    at = run("pages/6_Evaluation.py")
    assert not at.exception and len(at.info) == 1


def test_saved_answers_page_labels_them_and_shows_both_scores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert len(run("pages/5_Saved_AI_Answers.py").info) == 1  # no bundle yet

    def answer(question: str, grade: str, original: bool | None, **extra: Any) -> dict[str, Any]:
        return {"question": question, "text": "From $1 to $2.", "grade": grade, "reason": "because",
                "originally_correct": original, "failed_response": False, "warnings": [],
                "citations": [], **extra}  # fmt: skip

    saved = {
        "run": "r1", "model": "m1",
        "counts": {"correct": 1, "incorrect": 1, "partially_correct": 0, "unverified": 0,
                   "not_evaluated": 1},
        "answers": [
            answer("right", "correct", True),
            answer("wrong", "incorrect", True, warnings=["unverified figure: 1.0"]),
            answer("open", "not_evaluated", None, failed_response=True, text='{"name": "x"}'),
        ],
    }  # fmt: skip
    (tmp_path / "demo_data").mkdir()
    (tmp_path / "demo_data" / "saved_answers.json").write_text(json.dumps(saved))
    at = run("pages/5_Saved_AI_Answers.py")
    assert not at.exception
    text = shown(at)
    assert "**RECORDED AI RESPONSES.** Nothing on this page is generated live" in text
    assert "**1 of the 2 with a reference answer are correct.**" in text
    assert "looser rule counted 2" in text and "original, looser rule marked" in text
    assert [e.label for e in at.expander] == [
        "Correct: right", "Incorrect: wrong", "Not evaluated, model failure: open"
    ]  # fmt: skip
    assert [c.value for c in at.code] == ['{"name": "x"}']  # what it printed is still there
    # A failure during testing is a warning. An error would say that this page is broken.
    assert not at.error and any("Recorded model failure" in w.value for w in at.warning)
    options = at.radio[0].options
    assert options[0] == "All (3)" and {"Unsupported (1)", "Model failures (1)"} <= set(options)
    at.radio[0].set_value("Unsupported (1)").run()
    assert [e.label for e in at.expander] == ["Incorrect: wrong"]
    assert any("could not match this to a source" in i.value for i in at.info)


def test_a_damaged_answers_file_is_still_an_application_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "demo_data").mkdir()
    (tmp_path / "demo_data" / "saved_answers.json").write_text("{")
    assert run("pages/5_Saved_AI_Answers.py").exception
