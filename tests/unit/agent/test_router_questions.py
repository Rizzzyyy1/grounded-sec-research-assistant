"""Plain-language questions through the router: phrasing, missing years, growth and refusals."""

from __future__ import annotations

import dataclasses
from datetime import date

import pytest

from finsight.agent.router import ToolRouterAgent
from finsight.agent.tools import AgentContext, ToolError, dispatch
from finsight.core.schemas import Answer

pytestmark = pytest.mark.unit


@pytest.fixture
def router(ctx: AgentContext) -> ToolRouterAgent:
    return ToolRouterAgent(ctx, lambda q: Answer(question=q, text="quoted text", model="rag"))


@pytest.mark.parametrize(
    "question",
    [
        "What was Apple's revenue in 2024?",
        "AAPL revenue FY24",
        "How much did Apple make in sales in fiscal 2024?",
        "apple's total net sales for fiscal year 2024",
        "What is Apple's latest revenue?",
        "How much revenue did Apple have?",
        "Apple revenue",
    ],
)
def test_phrasings_of_one_question_give_one_answer(router: ToolRouterAgent, question: str) -> None:
    a = router.answer(question)
    assert not a.abstained and "$391,035 million" in a.text


def test_growth_shows_years_figures_formula_and_both_sources(router: ToolRouterAgent) -> None:
    a = router.answer("How much did Apple's revenue grow from 2022 to 2024?")
    for part in ("17.6%", "fiscal 2022", "fiscal 2024", "$332,380 million", "$391,035 million"):
        assert part in a.text
    assert "(end - start) / start" in a.text and "8.5% a year" in a.text
    assert {c.fiscal_year for c in a.citations} == {2022, 2024}
    assert [c.name for c in a.tool_calls] == ["compute_growth"]


def test_a_ratio_that_did_not_move_is_called_unchanged(router: ToolRouterAgent) -> None:
    a = router.answer("How did Apple's gross margin change from 2022 to 2024?")
    assert "was unchanged, to the precision shown" in a.text  # constant in the fixture


def test_over_time_covers_every_year_in_the_dataset(router: ToolRouterAgent) -> None:
    a = router.answer("How has Apple's revenue changed over time?")
    assert "fiscal 2022 to fiscal 2024" in a.text


def test_a_plain_comparison_uses_a_year_both_companies_have(router: ToolRouterAgent) -> None:
    a = router.answer("Compare Apple and Microsoft")
    assert "Fiscal 2024" in a.text and "$391,035 million" in a.text and "$245,122 million" in a.text
    assert {c.ticker for c in a.citations} == {"AAPL", "MSFT"}


@pytest.mark.parametrize(
    ("question", "reason"),
    [
        ("What was the revenue in 2024?", "needs_clarification"),
        ("What was Netflix's revenue in 2024?", "needs_clarification"),
        ("What was Apple's revenue in 2030?", "tool_error"),
        ("What was Apple's stock price in 2024?", "not_in_filings"),
        ("What was Apple's customer satisfaction score in 2024?", "unsupported_metric"),
        ("Will Apple's revenue grow next year?", "unsupported_request"),
        ("Who won the world cup?", "unsupported_request"),
        ("Tell me a joke", "unsupported_request"),
    ],
)
def test_what_cannot_be_answered_is_refused_not_guessed(
    router: ToolRouterAgent, question: str, reason: str
) -> None:
    a = router.answer(question)
    assert a.abstained and a.abstain_reason == reason
    assert "$" not in a.text


def test_product_revenue_never_returns_the_company_total(router: ToolRouterAgent) -> None:
    a = router.answer("What was Apple's iPhone revenue in 2024?")
    assert "$391,035" not in a.text and "whole companies" in a.text


def test_growth_tool_rejects_reversed_years(ctx: AgentContext) -> None:
    with pytest.raises(ToolError):
        dispatch(ctx, "compute_growth",
                 {"ticker": "AAPL", "metric": "revenue", "start_year": 2024, "end_year": 2022})  # fmt: skip


def test_net_income_on_a_mixed_basis_carries_a_caution(ctx: AgentContext) -> None:
    def ask(years: tuple[int, ...], question: str) -> str:
        companies = tuple(
            c.model_copy(update={"caution": "Not comparable.", "caution_years": years})
            for c in ctx.universe.companies
        )
        universe = ctx.universe.model_copy(update={"companies": companies})
        world = dataclasses.replace(ctx, universe=universe)
        return (
            ToolRouterAgent(world, lambda q: Answer(question=q, text="", model="rag"))
            .answer(question)
            .text
        )

    assert "Caution: Not comparable." in ask((2024,), "What was Apple's net margin in 2024?")
    assert "Caution" not in ask((2024,), "What was Apple's revenue in 2024?")
    assert "Caution" not in ask((2022,), "What was Apple's net margin in 2024?")


def test_per_share_growth_across_a_stock_split_is_refused(ctx: AgentContext) -> None:
    for year, value in ((2022, 3.85), (2024, 1.19)):
        ctx.facts._con.execute(
            "INSERT INTO facts SELECT ticker, cik, 'eps_diluted', 'EarningsPerShareDiluted', ?, "
            "'USD/shares', 'duration', start_date, end_date, fiscal_year, fiscal_period, form, filed, "
            "accession, derived FROM facts WHERE ticker = 'AAPL' AND metric = 'revenue' "
            "AND fiscal_year = ?",
            [value, year],
        )
    companies = tuple(
        c.model_copy(update={"split_dates": (date(2023, 6, 1),)}) for c in ctx.universe.companies
    )
    world = dataclasses.replace(
        ctx, universe=ctx.universe.model_copy(update={"companies": companies})
    )
    router = ToolRouterAgent(world, lambda q: Answer(question=q, text="", model="rag"))
    growth = router.answer("How did Apple's earnings per share change from 2022 to 2024?")
    assert growth.abstained and "stock split" in growth.text and "%" not in growth.text
    assert "before Apple's stock split of" in router.answer("What was Apple's EPS in 2022?").text
    assert "stock split" not in router.answer("What was Apple's EPS in 2024?").text


@pytest.mark.parametrize(
    "question",
    ["How is Apple performing?", "How did Apple do last year?", "Apple financial results"],
)
def test_a_general_question_about_one_company_shows_its_main_figures(
    router: ToolRouterAgent, question: str
) -> None:
    a = router.answer(question)
    assert "$391,035 million" in a.text and "four common ones" in a.text


def test_a_text_question_without_a_company_asks_which_one(router: ToolRouterAgent) -> None:
    a = router.answer("What are the main risk factors?")
    assert a.abstain_reason == "needs_clarification" and "This demo covers" in a.text


def test_refusals_say_the_right_thing(router: ToolRouterAgent) -> None:
    assert "investment advice" in router.answer("Should I buy Apple?").text
    assert "investment advice" not in router.answer("Write me a poem about money").text


def test_several_years_and_extremes_use_every_year_asked_for(router: ToolRouterAgent) -> None:
    table = router.answer("Give me Apple's revenue for the last two years.").text
    assert "| 2023 |" in table and "| 2024 |" in table and "| 2022 |" not in table
    lowest = router.answer("What was Apple's lowest revenue since 2022?").text
    assert lowest.startswith("Apple's lowest revenue from fiscal 2022 to 2024 was $332,380 million")


def test_up_or_down_and_how_much_bigger_are_answered_directly(router: ToolRouterAgent) -> None:
    assert "grew by" in router.answer("Did Apple's revenue go up or down in 2024?").text
    bigger = router.answer("How much bigger was Apple's revenue than Microsoft's in 2024?").text
    assert "The difference is $145,913 million." in bigger


def test_a_share_of_sales_is_not_answered_with_total_sales(router: ToolRouterAgent) -> None:
    a = router.answer("What share of Apple's sales come from outside the United States?")
    assert "$391,035" not in a.text and "whole companies" in a.text
