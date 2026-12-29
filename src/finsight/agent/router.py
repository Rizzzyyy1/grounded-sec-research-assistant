"""Deterministic tool router: an offline "agent" that needs no LLM.

It reads the question with the rule-based analyser and, for questions whose answer is a *number*
(reported figure, ratio, growth, comparison), calls the same tools an LLM agent would and writes
the answer from the tool output. Everything else (qualitative, fact lookup, change detection)
is delegated to a fallback pipeline.

Why it exists: it demonstrates and *measures* the core design claim - numbers come from
structured data through deterministic tools, not from text - with real data and no API key,
and it is the honest baseline the LLM agent has to beat on language flexibility (paraphrase,
multi-hop reasoning), not on arithmetic.

It never guesses quietly. A missing year becomes the latest one in the dataset and the answer says
so; a missing company or metric becomes a question back to the user.
"""

from __future__ import annotations

import dataclasses
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from finsight.agent.tools import (
    AgentContext,
    SourceRegistry,
    ToolError,
    available_years,
    dispatch,
    money,
)
from finsight.analytics.ratios import RATIOS
from finsight.core.logging import bind_trace_id
from finsight.core.schemas import (
    Answer,
    Citation,
    FiscalPeriod,
    QueryAnalysis,
    QueryType,
    ToolCallRecord,
)
from finsight.generation.citations import to_citations
from finsight.generation.prompts import DECLINE_ADVICE
from finsight.generation.verification import unverified_numbers
from finsight.ingestion.xbrl.concepts import CANONICAL_METRICS
from finsight.retrieval.query_analysis import mentions_investing

ROUTER_VERSION = "router-v2"
_NUMERIC_TYPES = {
    QueryType.NUMERIC, QueryType.COMPUTED_METRIC, QueryType.TREND, QueryType.COMPARISON,
}  # fmt: skip
_MAX_METRICS = 4
#: Shown when a comparison names companies but no figure; the answer lists what it chose.
_OVERVIEW = ("revenue", "net_income", "operating_margin", "net_margin")

_GROWTH = re.compile(
    r"\b(?:gr[eo]w\w*|cagr|increase[ds]?|rise|rose|declin\w+|(?:go|went) (?:up|down)|up or down"
    r"|change in|percent(?:age)? change)\b",
    re.IGNORECASE,
)
#: "for the last three years", "each year": every value is wanted, not one or a growth rate.
_EACH_YEAR = re.compile(
    r"\b(?:last|past|previous) (\w+) (?:fiscal |financial )?years\b|\b(?:each|every|by) year\b", re.IGNORECASE
)  # fmt: skip
_EXTREME = re.compile(
    r"\b(?:lowest|highest|best|worst|peak|record|smallest|largest)\b", re.IGNORECASE
)
_NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5}
_DIFFERENCE = re.compile(
    r"\bhow much (?:bigger|higher|larger|greater|more|smaller|lower|less)\b|\bdifference\b|\bgap\b",
    re.IGNORECASE,
)
_ANNUALISED = re.compile(
    r"\b(?:cagr|compound|annuali[sz]ed|per year|a year|average annual)\b", re.IGNORECASE
)
_SPAN = re.compile(
    r"\b(?:over time|over the (?:last|past)|history|historical|long[- ]term trend|changed)\b", re.IGNORECASE
)  # fmt: skip
_SINCE = re.compile(r"\bsince\b", re.IGNORECASE)
_LOWEST = re.compile(r"\b(?:lowest|least|smallest|lower|worst|smaller)\b", re.IGNORECASE)
_EVERYONE = re.compile(
    r"\b(?:highest|largest|most|biggest|best|lowest|least|smallest|worst|rank)\b", re.IGNORECASE
)
_QUARTER = re.compile(r"\b(?:q([1-4])|(first|second|third|fourth) quarter)\b", re.IGNORECASE)
_ANY_QUARTER = re.compile(r"\bquarter(?:ly)?\b", re.IGNORECASE)
_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4}
#: Market data is never in an annual report, so quoting the nearest passage would mislead.
_MARKET_DATA = re.compile(
    r"\b(?:(?:stock|share) price|market cap(?:itali[sz]ation)?|trading at|stock quote)\b", re.IGNORECASE
)  # fmt: skip
_MARKET_DATA_IN_FILINGS = re.compile(
    r"\b(?:risks?|volatil\w+|affect\w*|repurchase\w*|average price|disclos\w+)\b", re.IGNORECASE
)
#: What is left of "Compare Apple and Microsoft for me, please" once the names are removed.
_FILLER = re.compile(
    r"\b(?:compare|comparison|between|and|or|with|to|vs|versus|against|of|the|me|for|please|show|"
    r"financials?|financially|performance|results|side|by|in|fiscal|year|fy|how|do|does|companies|"
    r"company|20\d\d|a|s|can|you)\b",
    re.IGNORECASE,
)
#: The structured data holds company totals only. Answering "AWS revenue" with Amazon's total would
#: be a wrong number with a real citation, so these questions go to the filing text instead.
_SEGMENT = re.compile(
    r"\b(?:segments?|divisions?|products?|regions?|iphones?|ipads?|mac|services|cloud|aws|azure|office|"
    r"advertising|youtube|data cent(?:er|re)s?|gaming|automotive|china|europe|americas|asia|"
    r"international|domestic|outside|overseas|abroad|foreign|(?:share|percentage|proportion) of|online|e-?commerce|subscriptions?|sam's club)\b",
    re.IGNORECASE,
)
SEGMENT_NOTE = (
    "The structured figures here cover whole companies, not segments, products or regions, so this "
    "answer quotes the filings instead."
)
#: A year the analyser does not treat as covered ("in 2030", "fiscal 1998").
_OTHER_YEAR = re.compile(r"\b(?:in|for|fiscal|fy|year|since)\s+((?:19|20)\d\d)\b", re.IGNORECASE)
#: What a 10-K talks about. The text path only runs for questions that touch one of these, or ask who,
#: where, when or why about a named company: anything else (opinions, forecasts, small talk) would get an unrelated quote.
_FILING_TOPIC = re.compile(
    r"\b(?:risks?|business\w*|compet\w+|customers?|suppl\w+|products?|services?|brands?|segments?|"
    r"regions?|sales|revenue|income|expens\w+|costs?|margins?|cash|debt|obligations?|dividends?|"
    r"buybacks?|repurchase\w*|outstanding|investments?|interest|pay|paid|spend\w*|oil|capital|tax\w*|inventor\w+|assets?|liabilit\w+|leases?|properties|"
    r"headquarters|stores?|factor(?:y|ies)|manufactur\w+|employees?|workforce|hiring|audit\w*|board|"
    r"directors?|executives?|governance|legal|litigation|lawsuits?|proceedings|cases?|regulat\w+|"
    r"antitrust|patents?|cyber\w*|privacy|climate|emissions|energy|acqui\w+|merger|divest\w*|"
    r"separat\w+|restructur\w+|strateg\w+|research|development|artificial intelligence|ai|cloud|"
    r"advertis\w+|demand|pricing|inflation|currency|interest rates?|liquidity|controls?|10-?k|"
    r"filings?|annual report|say|says|said|describes?|disclos\w+|report(?:ed|s)?|discuss\w*|"
    r"explain\w*|mentions?|sells?|owns?|make money|operates?)\b",
    re.IGNORECASE,
)
#: Asks for a quantity. With no figure this system knows, a keyword quote would supply some other one.
_QUANTITY = re.compile(
    r"\b(?:scores?|ratings?|rankings?|percentage|number of|count|average|how many)\b", re.IGNORECASE
)
_ASKS_WHO_OR_WHY = re.compile(r"^\W*(?:who|where|when|why)\b", re.IGNORECASE)
UNSUPPORTED = (
    "I can look up reported figures, compare companies and quote their annual reports, but I can't "
    "tell which of those this question needs. I don't give opinions, ratings or forecasts. Try "
    '"What was Apple\'s net income in 2024?" or "What risks did Nvidia disclose about '
    'export controls?"'
)
NO_SUCH_FIGURE = (
    "I don't have that figure. I can calculate reported totals such as revenue, net income, cash flow, "
    "assets, debt, margins and returns. The filing search page may find where a report mentions it."
)
NO_MARKET_DATA = (
    "Share prices and market values are not in annual reports, so I can't answer that here. I can "
    "show reported figures such as revenue, net income, margins or diluted earnings per share."
)


#: "How is Walmart performing?" names no figure but plainly wants the main ones.
_PERFORMANCE = re.compile(
    r"\bhow (?:did|is|has|was|are|were|have)\b[^?.!]*\b(?:do|doing|done|perform\w*|growing|going)\b"
    r"|\bis [^?.!]{2,30} growing\b|\bhow (?:big|large) (?:is|was)\b|\b(?:the|key|main) numbers\b"
    r"|\bfinancial (?:results?|performance|position|summary|overview|picture|snapshot)\b"
    r"|\bfinancials\b|^\W*tell me about [\w&.' ]{2,30}\??\s*$",
    re.IGNORECASE,
)


class _Clarify(Exception):
    """The question needs one more detail; the message says which."""


@dataclass
class _Run:
    """State of one answer: its own citation registry, tool trace, evidence and notes."""

    ctx: AgentContext
    calls: list[ToolCallRecord] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter()

        def record(summary: str, *, is_error: bool = False) -> None:
            self.calls.append(
                ToolCallRecord(name=name, arguments=args, result_summary=summary, is_error=is_error,
                               latency_ms=(time.perf_counter() - started) * 1000)
            )  # fmt: skip

        try:
            out = dispatch(self.ctx, name, args)
        except ToolError as exc:
            record(str(exc), is_error=True)
            raise
        record(out.text[:200].replace("\n", " "))
        self.evidence.extend(out.evidence)
        payload: dict[str, Any] = json.loads(out.text)
        return payload

    def company(self, ticker: str) -> str:
        c = self.ctx.universe.company(ticker)
        return c.aliases[0] if c.aliases else c.name

    def years(self, ticker: str, metric: str) -> list[int]:
        years = available_years(self.ctx, ticker, metric)
        if not years:
            reason = self.ctx.universe.company(ticker).known_gaps.get(metric)
            detail = f" ({reason.rstrip('.')})" if reason else ""
            raise ToolError(f"{self.company(ticker)} does not report {_words(metric)}{detail}")
        return years

    def year_end(self, ticker: str, year: int) -> str:
        """When the fiscal year closed, taken from the data because the dates drift by a few days."""
        with self.ctx.db_lock:
            fact = self.ctx.facts.get_fact(ticker, "net_income", year)
        return "" if fact is None else f"{fact.end.day} {fact.end:%B %Y}"

    def assume_latest(self, ticker: str, year: int) -> None:
        ended = self.year_end(ticker, year)
        when = f" (year ended {ended})" if ended else ""
        note = (
            f"No year was given, so this uses {self.company(ticker)}'s fiscal {year}{when}, the latest "
            "annual figure in this dataset. Newer filings may exist."
        )
        if note not in self.notes:
            self.notes.append(note)


def _words(metric: str) -> str:
    return metric.replace("_", " ")


def _cited(formatted: str, cite_as: str | None) -> str:
    return f"{formatted} {cite_as}" if cite_as else formatted


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


class ToolRouterAgent:
    def __init__(self, ctx: AgentContext, fallback: Callable[[str], Answer]) -> None:
        analyzer = ctx.retriever.analyzer
        if analyzer is None:
            raise ValueError("the router needs a retriever with a query analyzer")
        self._ctx, self._analyzer, self._fallback = ctx, analyzer, fallback

    # ------------------------------------------------------------------ public
    def answer(self, question: str) -> Answer:
        started, trace_id = time.perf_counter(), bind_trace_id()
        analysis = self._analyzer.analyze(question)
        run = _Run(dataclasses.replace(self._ctx, registry=SourceRegistry()))

        def finish(text: str, *, citations: tuple[Citation, ...] = (), **kw: Any) -> Answer:
            return Answer(
                question=question, text=text, tool_calls=tuple(run.calls), citations=citations,
                query_type=analysis.query_type, model=ROUTER_VERSION, prompt_version=ROUTER_VERSION,
                trace_id=trace_id, latency_ms=(time.perf_counter() - started) * 1000, **kw,
            )  # fmt: skip

        summary = bool(
            analysis.tickers and not analysis.metrics and _PERFORMANCE.search(question)
            and not _SEGMENT.search(question)
        )  # fmt: skip
        numeric = summary or (
            analysis.query_type in _NUMERIC_TYPES and not self._is_about_text(analysis)
        )
        if refusal := self._refuse(analysis, numeric=numeric):
            text, reason = refusal
            return finish(text, abstained=True, abstain_reason=reason)
        if not numeric:
            return self._fallback(question).model_copy(update={"trace_id": trace_id})
        if analysis.metrics and analysis.tickers and _SEGMENT.search(question):
            quoted = self._fallback(question)
            text = f"{SEGMENT_NOTE}\n\n{quoted.text}" if not quoted.abstained else quoted.text
            return quoted.model_copy(update={"trace_id": trace_id, "text": text})

        try:
            if summary and len(analysis.tickers) == 1 and _GROWTH.search(question):
                text = self._growth(analysis, run, analysis.tickers[0], "revenue")
            else:
                text = self._overview(analysis, run) if summary else self._route(analysis, run)
        except _Clarify as exc:
            return finish(str(exc), abstained=True, abstain_reason="needs_clarification")
        except ToolError as exc:
            return finish(f"I can't answer that from this dataset: {exc}.", abstained=True,
                          abstain_reason="tool_error")  # fmt: skip
        warnings = tuple(f"unverified figure: {n}" for n in unverified_numbers(text, run.evidence))
        cited = to_citations(run.ctx.registry.context())
        for ticker in dict.fromkeys(c.ticker for c in cited if c.metric == "net_income"):
            company = self._ctx.universe.company(ticker)
            years = {c.fiscal_year for c in cited if c.ticker == ticker}
            if company.caution and years & set(company.caution_years):
                run.notes.append(f"Caution: {company.caution}")
        self._note_splits(run, cited)
        return finish("\n\n".join([text, *run.notes]), citations=cited, warnings=warnings)

    def _refuse(  # noqa: PLR0911 - one early return per kind of refusal
        self, a: QueryAnalysis, *, numeric: bool
    ) -> tuple[str, str] | None:
        """The refusal and its reason, or None for a question this system can try to answer."""
        question = a.query
        if a.query_type is QueryType.OUT_OF_SCOPE:
            if mentions_investing(question):
                return DECLINE_ADVICE, "out_of_scope"
            return UNSUPPORTED, "unsupported_request"
        if _MARKET_DATA.search(question) and not _MARKET_DATA_IN_FILINGS.search(question):
            return NO_MARKET_DATA, "not_in_filings"
        if numeric:
            return None
        if not _FILING_TOPIC.search(question) and not (
            a.tickers and _ASKS_WHO_OR_WHY.search(question)
        ):
            return UNSUPPORTED, "unsupported_request"
        if not a.metrics and _QUANTITY.search(question):
            return NO_SUCH_FIGURE, "unsupported_metric"
        if not a.tickers:
            # Without a company the search would quote whichever filing happens to share a word.
            return self._ask_for_company(a), "needs_clarification"
        return None

    @staticmethod
    def _later_splits(run: _Run, ticker: str, year: int) -> list[date]:
        """Stock splits after the filing a year's earnings per share come from."""
        with run.ctx.db_lock:
            fact = run.ctx.facts.get_fact(ticker, "eps_diluted", year)
        splits = run.ctx.universe.company(ticker).split_dates
        return [s for s in splits if fact and s > fact.filed]

    def _note_splits(self, run: _Run, cited: tuple[Citation, ...]) -> None:
        """Per-share values are shown as filed, so say when a later split changed their basis."""
        for c in cited:
            if c.metric != "eps_diluted" or c.fiscal_year is None:
                continue
            later = self._later_splits(run, c.ticker, c.fiscal_year)
            if later:
                run.notes.append(
                    f"Caution: the fiscal {c.fiscal_year} per-share figure is as filed, before "
                    f"{run.company(c.ticker)}'s stock split of {later[0].day} {later[0]:%B %Y}. It is not "
                    "comparable with later years."
                )

    # ------------------------------------------------------------------ routing
    def _is_about_text(self, a: QueryAnalysis) -> bool:
        """A trend or comparison with no figure in it ("compare their cloud strategies")."""
        if a.metrics or a.query_type not in {QueryType.TREND, QueryType.COMPARISON}:
            return False
        return a.query_type is QueryType.TREND or not self._names_only(a)

    def _names_only(self, a: QueryAnalysis) -> bool:
        rest = a.query
        for ticker in a.tickers:
            names = sorted(self._ctx.universe.company(ticker).all_names, key=len, reverse=True)
            for name in names:
                rest = re.sub(re.escape(name), " ", rest, flags=re.IGNORECASE)
        return not re.search(r"\w{2,}", _FILLER.sub(" ", rest))

    def _route(self, a: QueryAnalysis, run: _Run) -> str:
        if not a.fiscal_years and (other := _OTHER_YEAR.search(a.query)):
            raise ToolError(f"it has no figures for fiscal {other[1]}")
        if a.query_type is QueryType.COMPARISON and len(a.tickers) >= 2 and not a.metrics:
            return self._overview(a, run)
        if not a.tickers:
            if a.metrics and _EVERYONE.search(a.query):
                return self._ranking(a, run, list(self._ctx.universe.tickers))
            raise _Clarify(self._ask_for_company(a))
        if len(a.tickers) >= 2:
            if _GROWTH.search(a.query):
                return self._growth_ranking(a, run)
            return self._ranking(a, run, list(a.tickers))
        if a.query_type is QueryType.COMPARISON and len(a.fiscal_years) < 2:
            known = run.company(a.tickers[0])
            raise _Clarify(f"I only recognised {known}. {self._coverage()} Which one should I compare it with?")  # fmt: skip
        return self._one_company(a, run)

    def _one_company(self, a: QueryAnalysis, run: _Run) -> str:
        ticker, metrics = a.tickers[0], a.metrics[:_MAX_METRICS]
        if not metrics:
            raise _Clarify("Which figure would you like? For example revenue, net income or operating margin.")  # fmt: skip
        if len(a.metrics) > _MAX_METRICS:
            run.notes.append(f"Only the first {_MAX_METRICS} figures are shown.")
        if (
            _EACH_YEAR.search(a.query)
            or (_EXTREME.search(a.query) and len(a.fiscal_years) != 1)
            or (_EXTREME.search(a.query) and _SINCE.search(a.query))
        ):
            return "\n\n".join(self._by_year(a, run, ticker, m) for m in metrics)
        trend = a.query_type is QueryType.TREND or len(a.fiscal_years) >= 2
        if a.query_type is not QueryType.TREND and _GROWTH.search(a.query):
            trend = True
        show = self._growth if trend else self._value
        return "\n\n".join(show(a, run, ticker, m) for m in metrics)

    def _by_year(self, a: QueryAnalysis, run: _Run, ticker: str, metric: str) -> str:
        """One metric for several years, leading with the extreme one when the question asks for it."""
        years = run.years(ticker, metric)
        if a.fiscal_years:
            last = years[-1] if len(a.fiscal_years) == 1 else a.fiscal_years[-1]
            years = [y for y in years if a.fiscal_years[0] <= y <= last]
        elif (m := _EACH_YEAR.search(a.query)) and m[1]:
            word = m[1].lower()
            count = int(word) if word.isdigit() else _NUMBER_WORDS.get(word, len(years))
            years = years[-count:] if count else years
        if not years:
            raise ToolError(f"it has no {_words(metric)} for those years")
        found: list[tuple[int, float, str]] = []
        label = _words(metric)
        if metric in RATIOS:
            for year in years:
                p = run.call(
                    "compute_ratio", {"ticker": ticker, "ratio": metric, "fiscal_year": year}
                )
                label = p["label"]
                found.append((year, p["value"], _cited(p["formatted"], p["cite_as"])))
        else:
            p = run.call("get_financial_metric",
                         {"ticker": ticker, "metric": metric, "fiscal_years": years})  # fmt: skip
            label = p["label"]
            found = [
                (v["fiscal_year"], v["value"],
                 _cited(v["formatted"], v["source_id"] and f"[{v['source_id']}]"))
                for v in sorted(p["values"], key=lambda v: v["fiscal_year"])
            ]  # fmt: skip
        name = run.company(ticker)
        lines = [f"| Fiscal year | {name} {_lower(label)} |", "|---|---|"]
        lines += [f"| {year} | {shown} |" for year, _value, shown in found]
        run.notes.append(f"This dataset covers fiscal {run.years(ticker, metric)[0]} to "
                         f"{run.years(ticker, metric)[-1]}. Newer filings may exist.")  # fmt: skip
        if not _EXTREME.search(a.query):
            return "\n".join(lines)
        if metric == "eps_diluted" and any(self._later_splits(run, ticker, y) for y in years):
            raise ToolError(
                f"{name}'s stock split puts its earnings per share for these years on different bases, "
                "so they can't be ranked. Net income can"
            )
        low = bool(_LOWEST.search(a.query))
        year, _value, shown = (min if low else max)(found, key=lambda f: f[1])
        lead = f"{name}'s {'lowest' if low else 'highest'} {_lower(label)} from fiscal {years[0]} to {years[-1]}"
        return f"{lead} was {shown}, in fiscal {year}.\n\n" + "\n".join(lines)

    def _coverage(self) -> str:
        names = [c.aliases[0] if c.aliases else c.name for c in self._ctx.universe.companies]
        return f"This demo covers {_join(names)}."

    def _ask_for_company(self, a: QueryAnalysis) -> str:
        if a.query_type is QueryType.COMPARISON or re.search(r"\bwhich compan", a.query, re.I):
            return f"Which companies should I compare? {self._coverage()}"
        return f"I couldn't match a company I have data for. {self._coverage()}"

    # ------------------------------------------------------------------ one figure
    def _value(self, a: QueryAnalysis, run: _Run, ticker: str, metric: str) -> str:
        quarter = _QUARTER.search(a.query)
        if quarter or _ANY_QUARTER.search(a.query):
            return self._quarter(a, run, ticker, metric, quarter)
        year = a.fiscal_years[-1] if a.fiscal_years else None
        if year is None:
            year = run.years(ticker, metric)[-1]
            run.assume_latest(ticker, year)
        self._check_year(run, ticker, metric, year)
        if metric in RATIOS:
            return self._ratio(run, ticker, metric, year)
        payload = run.call("get_financial_metric",
                           {"ticker": ticker, "metric": metric, "fiscal_years": [year]})  # fmt: skip
        v = payload["values"][0]
        return self._reported(run, ticker, payload["label"], f"fiscal {year}", v)

    @staticmethod
    def _reported(run: _Run, ticker: str, label: str, period: str, v: dict[str, Any]) -> str:
        cite = f"[{v['source_id']}]" if v["source_id"] else None
        origin = "derived from XBRL" if v["derived_by_finsight"] else "XBRL"
        return (
            f"{run.company(ticker)}'s {_lower(label)} for {period} was "
            f"{_cited(v['formatted'], cite)} ({origin} {v['xbrl_tag']}, {v['form']} accession "
            f"{v['accession']})."
        )

    def _quarter(
        self, a: QueryAnalysis, run: _Run, ticker: str, metric: str, match: re.Match[str] | None
    ) -> str:
        if match is None or not a.fiscal_years or metric in RATIOS:
            raise _Clarify(
                "For a quarterly figure, please give the quarter and fiscal year, for example "
                '"Apple\'s revenue in Q2 2024". Ratios are available for full years only.'
            )
        number = int(match[1]) if match[1] else _ORDINALS[match[2].lower()]
        period, year = FiscalPeriod(f"Q{number}"), a.fiscal_years[-1]
        payload = run.call("get_financial_metric", {"ticker": ticker, "metric": metric,
                           "fiscal_years": [year], "period": period.value})  # fmt: skip
        v = payload["values"][0]
        return self._reported(run, ticker, payload["label"], f"{period.value} of fiscal {year}", v)

    def _ratio(self, run: _Run, ticker: str, ratio: str, year: int) -> str:
        p = run.call("compute_ratio", {"ticker": ticker, "ratio": ratio, "fiscal_year": year})
        inputs = "; ".join(
            f"{i['metric']} = {_cited(i['formatted'], i['source_id'] and '[' + i['source_id'] + ']')}"
            for i in p["inputs"]
        )
        return (f"{run.company(ticker)}'s {_lower(p['label'])} in fiscal {year} was {p['formatted']} "
                f"({p['formula']}; {inputs}).")  # fmt: skip

    @staticmethod
    def _check_year(run: _Run, ticker: str, metric: str, year: int) -> None:
        years = run.years(ticker, metric)
        if year not in years:
            span = ", ".join(str(y) for y in years)
            raise ToolError(
                f"{run.company(ticker)}'s {_words(metric)} is available for fiscal {span}"
            )

    # ------------------------------------------------------------------ change over time
    def _period(self, a: QueryAnalysis, years: list[int]) -> tuple[int, int, str]:
        """(first, last, note) for a growth question, saying which years were assumed."""
        asked = a.fiscal_years
        if len(asked) >= 2:
            return asked[0], asked[-1], ""
        if len(asked) == 1 and _SINCE.search(a.query):
            return asked[0], years[-1], f"\"Since {asked[0]}\" is measured to fiscal {years[-1]}, the latest year in this dataset."  # fmt: skip
        if len(asked) == 1:
            return asked[0] - 1, asked[0], ""
        if len(years) < 2:
            raise ToolError("growth needs two years of data")
        if _SPAN.search(a.query) or _ANNUALISED.search(a.query):
            return years[0], years[-1], f"No years were given, so this covers every year in the dataset, fiscal {years[0]} to {years[-1]}. Newer filings may exist."  # fmt: skip
        return years[-2], years[-1], f"No years were given, so this compares the latest two in the dataset, fiscal {years[-2]} and {years[-1]}. Newer filings may exist."  # fmt: skip

    def _growth(self, a: QueryAnalysis, run: _Run, ticker: str, metric: str) -> str:
        first, last, note = self._period(a, run.years(ticker, metric))
        p = run.call("compute_growth", {"ticker": ticker, "metric": metric,
                     "start_year": first, "end_year": last})  # fmt: skip
        if note and note not in run.notes:
            run.notes.append(note)
        name, label = run.company(ticker), _lower(p["label"])
        start = _cited(p["start"]["formatted"], p["start"]["cite_as"])
        end = _cited(p["end"]["formatted"], p["end"]["cite_as"])
        span = f"from fiscal {first} to fiscal {last}"
        values = f"from {start} to {end}"
        if "change_in_points" in p:
            return (f"{name}'s {label} {_moved(p['change_in_points'], 'rose')} {span}, {values} "
                    f"({p['points_formula']}).")  # fmt: skip
        if "total_growth" not in p:
            reason = p.get("growth_unavailable", "")
            extra = f" {reason[0].upper()}{reason[1:]}." if reason else ""
            return f"{name}'s {label} changed by {p['absolute_change']} {span}, {values}.{extra}"
        change = p["absolute_change"]
        if p["years"] == 1:
            return (f"{name}'s {label} {_moved(p['total_growth'])} year over year {span}, {values}, "
                    f"a difference of {change} ({p['growth_formula']}).")  # fmt: skip
        return (
            f"{name}'s {label} {_moved(p['total_growth'])} in total {span}, {values}, a difference "
            f"of {change} ({p['growth_formula']}). That averages {p['annual_growth']} a year, compounded "
            f"({p['annual_formula']})."
        )

    # ------------------------------------------------------------------ several companies
    def _common_year(self, a: QueryAnalysis, run: _Run, tickers: list[str], metric: str) -> int:
        if a.fiscal_years:
            return a.fiscal_years[-1]
        shared: set[int] | None = None
        for t in tickers:
            try:
                years = set(run.years(t, metric))
            except ToolError:
                continue  # not reported by this company; compare_companies says why
            shared = years if shared is None else shared & years
        if not shared:
            raise ToolError(f"no fiscal year has {_words(metric)} for these companies")
        year = max(shared)
        if len(tickers) == 1:
            run.assume_latest(tickers[0], year)
            return year
        run.notes.append(
            f"No year was given, so this uses fiscal {year}, the latest year these companies share "
            "in this dataset. Newer filings may exist."
        )
        return year

    def _ranking(self, a: QueryAnalysis, run: _Run, tickers: list[str]) -> str:
        parts = []
        for metric in a.metrics[:_MAX_METRICS]:
            year = self._common_year(a, run, tickers, metric)
            p = run.call("compare_companies",
                         {"tickers": tickers, "metric": metric, "fiscal_year": year})  # fmt: skip
            rows = p["ranking"]
            low = bool(_LOWEST.search(a.query))
            best, others = (rows[-1], rows[:-1]) if low else (rows[0], rows[1:])
            word = {(False, True): "higher", (False, False): "highest",
                    (True, True): "lower", (True, False): "lowest"}[(low, len(rows) == 2)]  # fmt: skip
            rest = ", ".join(
                f"{run.company(r['ticker'])} {_cited(r['formatted'], r['cite_as'])}" for r in others
            )
            text = (f"{run.company(best['ticker'])} had the {word} {_lower(p['label'])} in fiscal {year}: "
                    f"{_cited(best['formatted'], best['cite_as'])} (versus {rest}).")  # fmt: skip
            if len(rows) == 2 and metric in CANONICAL_METRICS and _DIFFERENCE.search(a.query):
                gap = money(rows[0]["value"] - rows[1]["value"], CANONICAL_METRICS[metric].unit)
                run.evidence.append(gap)
                text += f" The difference is {gap}."
            parts.append(text + self._left_out(run, p["skipped"]))
            self._note_year_ends(run, [r["ticker"] for r in rows], year)
        return "\n\n".join(dict.fromkeys(parts))

    @staticmethod
    def _left_out(run: _Run, skipped: dict[str, str]) -> str:
        if not skipped:
            return ""
        return f" Not included because the figure is not reported: {_join([run.company(t) for t in skipped])}."

    @staticmethod
    def _note_year_ends(run: _Run, tickers: list[str], year: int) -> None:
        ends = {run.company(t): run.year_end(t, year) for t in tickers}
        months = {e.split(" ", 1)[1] for e in ends.values() if e}
        if len(months) < 2:
            return
        listed = "; ".join(f"{n} {e}" for n, e in ends.items() if e)
        note = f"Fiscal {year} ended on different dates: {listed}."
        if note not in run.notes:
            run.notes.append(note)

    def _growth_ranking(self, a: QueryAnalysis, run: _Run) -> str:
        if not a.metrics:
            raise _Clarify("Which figure should I compare growth in? For example revenue or net income.")  # fmt: skip
        metric, tickers = a.metrics[0], list(a.tickers)
        shared = set.intersection(*(set(run.years(t, metric)) for t in tickers))
        if len(shared) < 2:
            raise ToolError(f"these companies do not share two years of {_words(metric)}")
        first, last, note = self._period(a, sorted(shared))
        if note:
            run.notes.append(note)
        rows = [run.call("compute_growth", {"ticker": t, "metric": metric, "start_year": first,
                         "end_year": last}) for t in tickers]  # fmt: skip
        lines = [f"{rows[0]['label']} change from fiscal {first} to fiscal {last}:"]
        for p in rows:
            change = p.get("total_growth") or p.get("change_in_points") or p["absolute_change"]
            lines.append(
                f"* {run.company(p['ticker'])}: {change}, from "
                f"{_cited(p['start']['formatted'], p['start']['cite_as'])} to "
                f"{_cited(p['end']['formatted'], p['end']['cite_as'])}"
            )
        self._note_year_ends(run, tickers, last)
        return "\n".join([lines[0], "", *lines[1:]])

    def _overview(self, a: QueryAnalysis, run: _Run) -> str:
        tickers = list(a.tickers)
        year = self._common_year(a, run, tickers, "revenue")
        head = " | ".join(run.company(t) for t in tickers)
        lines = [f"| Fiscal {year} | {head} |", "|---" * (len(tickers) + 1) + "|"]
        for metric in _OVERVIEW:
            cells, label = [], _words(metric)
            for t in tickers:
                name = "compute_ratio" if metric in RATIOS else "get_financial_metric"
                args: dict[str, Any] = {"ticker": t}
                if metric in RATIOS:
                    args |= {"ratio": metric, "fiscal_year": year}
                else:
                    args |= {"metric": metric, "fiscal_years": [year]}
                try:
                    p = run.call(name, args)
                except ToolError:
                    cells.append("not reported")
                    continue
                label = p["label"]
                if metric in RATIOS:
                    cells.append(_cited(p["formatted"], p["cite_as"]))
                else:
                    v = p["values"][0]
                    cells.append(_cited(v["formatted"], v["source_id"] and f"[{v['source_id']}]"))
            lines.append(f"| {label[0].upper()}{label[1:]} | {' | '.join(cells)} |")
        run.notes.append("You didn't name a figure, so this shows four common ones.")
        self._note_year_ends(run, tickers, year)
        return "\n".join(lines)


def _moved(change: str, up: str = "grew") -> str:
    """ "+5.0%" -> "grew by 5.0%"; "-2.9%" -> "fell by 2.9%"."""
    size = change.lstrip("+-")
    if not re.search(r"[1-9]", size):
        return "was unchanged, to the precision shown,"
    return f"{'fell' if change.startswith('-') else up} by {size}"


def _lower(label: str) -> str:
    """Lower-case a label's first letter unless it is an acronym ("R&D expense")."""
    return label if label[:2].isupper() or "&" in label[:3] else label[0].lower() + label[1:]
