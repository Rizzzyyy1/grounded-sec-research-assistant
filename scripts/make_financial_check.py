"""Build ``financial_check_v1`` and ``v2``: questions with independently calculated answers.

Standard library only, on purpose. It imports nothing from ``finsight``, reads the raw SEC
company-facts JSON, picks its own XBRL tags and does its own arithmetic, so an error in the
project's loader, tools or formatting cannot also be in the expected answer.

    python scripts/make_financial_check.py --cache data/raw/http_cache

``v1`` was used while the router was being fixed. ``v2`` was written afterwards, against a committed
version, and run once. The questions were written by an AI model and have not been reviewed by a person.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

CIK = {
    "AAPL": 320193, "MSFT": 789019, "NVDA": 1045810, "GOOGL": 1652044, "AMZN": 1018724,
    "TSLA": 1318605, "JPM": 19617, "XOM": 34088, "JNJ": 200406, "PG": 80424, "WMT": 104169,
    "KO": 21344,
}  # fmt: skip
CONTRACT = "RevenueFromContractWithCustomerExcludingAssessedTax"
REVENUE = {
    "AAPL": CONTRACT, "MSFT": CONTRACT, "AMZN": CONTRACT, "JNJ": CONTRACT, "PG": "Revenues",
    "NVDA": "Revenues", "GOOGL": "Revenues", "TSLA": "Revenues", "JPM": "Revenues",
    "XOM": "Revenues", "WMT": "Revenues", "KO": "Revenues",
}  # fmt: skip
NET_INCOME, OPERATING, ASSETS = "NetIncomeLoss", "OperatingIncomeLoss", "Assets"
CASH_FLOW = "NetCashProvidedByUsedInOperatingActivities"


class Filings:
    """Annual values exactly as printed in 10-Ks; the latest 10-K wins if a value was restated."""

    def __init__(self, cache: Path) -> None:
        self.cache = cache
        self.loaded: dict[str, Any] = {}
        self.used: list[dict[str, Any]] = []

    def get(self, url: str) -> Any:
        if url not in self.loaded:
            name = hashlib.sha256(url.encode()).hexdigest()
            self.loaded[url] = json.loads((self.cache / name[:2] / f"{name}.body").read_text())
        return self.loaded[url]

    def __call__(self, ticker: str, tag: str, year: int) -> float:
        cik = f"CIK{CIK[ticker]:010d}"
        recent = self.get(f"https://data.sec.gov/submissions/{cik}.json")["filings"]["recent"]
        # The fiscal year is the year its period ends in (true for all twelve companies). The end
        # date moves by a few days for 52/53-week years, so match near the latest 10-K's date.
        latest = date.fromisoformat(recent["reportDate"][recent["form"].index("10-K")])
        year_end = latest.replace(year=year)
        facts = self.get(f"https://data.sec.gov/api/xbrl/companyfacts/{cik}.json")["facts"]
        rows = [
            r
            for r in facts["us-gaap"][tag]["units"]["USD"]
            if r["form"] == "10-K"
            and abs((date.fromisoformat(r["end"]) - year_end).days) <= 10
            and ("start" not in r or 350 <= _days(r["start"], r["end"]) <= 380)
        ]
        best = max(rows, key=lambda r: r["filed"])
        self.used.append(
            {"ticker": ticker, "tag": tag, "fiscal_year": year, "value": best["val"],
             "period_end": best["end"], "accession": best["accn"]}
        )  # fmt: skip
        return float(best["val"])


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _round(value: float, places: int) -> str:
    step = Decimal(1).scaleb(-places)
    return f"{Decimal(repr(value)).quantize(step, ROUND_HALF_UP):,}"


def usd(value: float) -> str:
    return f"{'-' if value < 0 else ''}${_round(abs(value) / 1e6, 0)} million"


def pct(ratio: float) -> str:
    return f"{_round(ratio * 100, 1)}%"


def cagr(start: float, end: float, years: int) -> str:
    return pct((end / start) ** (1 / years) - 1)


def questions(v: Filings) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    def add(kind: str, question: str, *expected: str, refuse: bool = False) -> None:
        out.append({"id": f"fin-{len(out) + 1:03d}", "kind": kind, "question": question,
                    "expected": list(expected), "refuse": refuse, "evidence": v.used[:]})  # fmt: skip
        v.used.clear()

    def rev(ticker: str, year: int) -> float:
        return v(ticker, REVENUE[ticker], year)

    # ---- direct lookups, one or more per company
    for name, ticker, year in [
        ("Apple", "AAPL", 2023), ("Microsoft", "MSFT", 2024), ("Nvidia", "NVDA", 2025),
        ("Alphabet", "GOOGL", 2025), ("Amazon", "AMZN", 2022), ("Tesla", "TSLA", 2024),
        ("JPMorgan", "JPM", 2024), ("Exxon", "XOM", 2024), ("Johnson & Johnson", "JNJ", 2024),
        ("Procter & Gamble", "PG", 2024), ("Walmart", "WMT", 2025), ("Coca-Cola", "KO", 2024),
    ]:  # fmt: skip
        add("lookup", f"What was {name}'s revenue in fiscal {year}?", usd(rev(ticker, year)))
    add("lookup", "What was Amazon's net income in 2025?", usd(v("AMZN", NET_INCOME, 2025)))
    add("lookup", "Amazon operating cash flow 2025", usd(v("AMZN", CASH_FLOW, 2025)))
    add("lookup", "What was Tesla's net income in 2023?", usd(v("TSLA", NET_INCOME, 2023)))
    add("lookup", "What were Coca-Cola's total assets in 2023?", usd(v("KO", ASSETS, 2023)))
    add("lookup", "Amazon's net income in 2022", usd(v("AMZN", NET_INCOME, 2022)))

    # ---- growth, changes and CAGR
    def growth(question: str, ticker: str, tag: str, start: int, end: int) -> None:
        a, b = v(ticker, tag, start), v(ticker, tag, end)
        parts = [usd(a), usd(b), pct(abs(b / a - 1))]
        if end - start > 1:
            parts.append(cagr(a, b, end - start))
        add("growth", question, *parts)

    growth(
        "How much did Microsoft's revenue grow from 2023 to 2025?",
        "MSFT",
        REVENUE["MSFT"],
        2023,
        2025,
    )
    growth(
        "How much did Nvidia's revenue grow between 2023 and 2025?", "NVDA", "Revenues", 2023, 2025
    )
    growth("What was Walmart's revenue growth from 2024 to 2025?", "WMT", "Revenues", 2024, 2025)
    growth("What was Apple's revenue CAGR from 2021 to 2025?", "AAPL", CONTRACT, 2021, 2025)
    growth(
        "How did Alphabet's net income change from 2022 to 2024?", "GOOGL", NET_INCOME, 2022, 2024
    )
    growth("How did Tesla's net income change from 2023 to 2024?", "TSLA", NET_INCOME, 2023, 2024)
    growth(
        "By what percentage did Exxon's net income change from 2022 to 2024?",
        "XOM",
        NET_INCOME,
        2022,
        2024,
    )
    growth("How has Coca-Cola's revenue changed over time?", "KO", "Revenues", 2021, 2025)
    a, b = v("AMZN", NET_INCOME, 2022), v("AMZN", NET_INCOME, 2023)
    add("growth", "How much did Amazon's net income grow from 2022 to 2023?",
        usd(a), usd(b), usd(b - a), "starting value is negative")  # fmt: skip

    # ---- percentages
    add("ratio", "What was Microsoft's operating margin in 2024?",
        pct(v("MSFT", OPERATING, 2024) / rev("MSFT", 2024)))  # fmt: skip
    add("ratio", "What was Apple's gross margin in 2023?",
        pct(v("AAPL", "GrossProfit", 2023) / rev("AAPL", 2023)))  # fmt: skip
    add("ratio", "What was Amazon's net margin in fiscal 2025?",
        pct(v("AMZN", NET_INCOME, 2025) / rev("AMZN", 2025)))  # fmt: skip
    add("ratio", "What was Procter & Gamble's net margin in 2025?",
        pct(v("PG", NET_INCOME, 2025) / rev("PG", 2025)))  # fmt: skip
    add("ratio", "What was Tesla's current ratio in 2024?",
        _round(v("TSLA", "AssetsCurrent", 2024) / v("TSLA", "LiabilitiesCurrent", 2024), 2))  # fmt: skip
    points = v("AAPL", "GrossProfit", 2024) / rev("AAPL", 2024) - v(
        "AAPL", "GrossProfit", 2022
    ) / rev("AAPL", 2022)
    add("ratio", "How did Apple's gross margin change from 2022 to 2024?",
        f"{_round(points * 100, 1)} percentage points")  # fmt: skip

    # ---- several companies
    def highest(question: str, year: int, tickers: dict[str, str], tag: str | None) -> None:
        values = {n: v(t, tag or REVENUE[t], year) for n, t in tickers.items()}
        top = max(values, key=lambda n: values[n])
        add("comparison", question, top, *map(usd, values.values()))
        out[-1]["first"] = top

    highest("Which had higher revenue in 2024, Apple or Microsoft?", 2024,
            {"Apple": "AAPL", "Microsoft": "MSFT"}, None)  # fmt: skip
    highest("Who had the higher net income in 2023, Alphabet or Amazon?", 2023,
            {"Alphabet": "GOOGL", "Amazon": "AMZN"}, NET_INCOME)  # fmt: skip
    highest("Compare net income for Amazon and Walmart in 2025", 2025,
            {"Amazon": "AMZN", "Walmart": "WMT"}, NET_INCOME)  # fmt: skip
    highest("Compare Coca-Cola and Procter & Gamble revenue in 2024", 2024,
            {"Procter": "PG", "Coca-Cola": "KO"}, None)  # fmt: skip

    # ---- no year given: the newest completed fiscal year, named in the answer
    for question, ticker, tag, year in [
        ("What was Amazon's latest net income?", "AMZN", NET_INCOME, 2025),
        ("What is Apple's revenue?", "AAPL", CONTRACT, 2025),
        ("What was Nvidia's most recent annual revenue?", "NVDA", "Revenues", 2026),
        ("Microsoft net income", "MSFT", NET_INCOME, 2026),
        ("How much did Tesla make in sales?", "TSLA", "Revenues", 2025),
    ]:
        add("missing year", question, usd(v(ticker, tag, year)), f"fiscal {year}")

    # ---- must be refused, without a figure
    for kind, question in [
        ("unsupported", "What was JPMorgan's gross margin in 2024?"),
        ("unsupported", "What was Apple's stock price at the end of 2024?"),
        ("unsupported", "What was Netflix's revenue in 2024?"),
        ("unsupported", "What was Tesla's customer satisfaction score in 2024?"),
        ("invalid year", "What was Apple's revenue in 2035?"),
        ("invalid year", "What was Microsoft's net income in 1998?"),
        ("invalid year", "What was Amazon's net income in fiscal 2026?"),
    ]:
        add(kind, question, refuse=True)
    return out


class UnseenSet:
    """The second set. Expected text per row, plus the arithmetic behind it in words."""

    def __init__(self, v: Filings) -> None:
        self.v = v
        self.out: list[dict[str, Any]] = []

    def add(self, kind: str, question: str, how: str, *expected: str, refuse: bool = False) -> None:
        self.out.append({"id": f"fin2-{len(self.out) + 1:03d}", "kind": kind, "question": question,
                    "calculation": how, "expected": list(expected), "refuse": refuse,
                    "evidence": self.v.used[:]})  # fmt: skip
        self.v.used.clear()

    def one(self, question: str, ticker: str, tag: str, year: int, kind: str = "lookup") -> None:
        self.add(kind, question, "as filed", usd(self.v(ticker, tag, year)))

    def change(self, question: str, ticker: str, tag: str, start: int, end: int) -> None:
        a, b = self.v(ticker, tag, start), self.v(ticker, tag, end)
        parts = [usd(a), usd(b), usd(b - a), pct(abs(b / a - 1))]
        how = f"({b:.0f} - {a:.0f}) / {a:.0f}"
        if end - start > 1:
            parts.append(cagr(a, b, end - start))
            how += f"; ({b:.0f} / {a:.0f}) ^ (1 / {end - start}) - 1"
        self.add("change", question, how, *parts)

    def share(
        self, question: str, ticker: str, top: str, bottom: str, year: int, *, kind: str = "ratio"
    ) -> None:
        a, b = self.v(ticker, top, year), self.v(ticker, bottom, year)
        self.add(kind, question, f"{a:.0f} / {b:.0f}", pct(a / b))

    def between(self, question: str, year: int, first: tuple[str, str, str], second: tuple[str, str, str],
                gap: bool = False) -> None:  # fmt: skip
        a, b = (self.v(t, tag, year) for _name, t, tag in (first, second))
        top = first[0] if a > b else second[0]
        extra = [usd(abs(a - b))] if gap else []
        self.add("comparison", question, f"{a:.0f} against {b:.0f}", usd(a), usd(b), *extra)
        self.out[-1]["first"] = top


def _statement_lines(s: UnseenSet) -> None:
    """Operating income, assets, liabilities, revenue, net income."""
    s.one("Tell me Alphabet's operating income for 2025", "GOOGL", OPERATING, 2025)
    s.one("What operating profit did Walmart report in fiscal 2024?", "WMT", OPERATING, 2024)
    s.one("Coca-Cola operating income FY23", "KO", OPERATING, 2023)
    s.one("What was Tesla's operating income in 2025?", "TSLA", OPERATING, 2025)
    s.one("What were total assets at Exxon in 2025?", "XOM", ASSETS, 2025)
    s.one("Johnson & Johnson's total assets for fiscal 2023", "JNJ", ASSETS, 2023)
    s.one("How much did Microsoft have in total assets in 2025?", "MSFT", ASSETS, 2025)
    s.one("What are JPMorgan's total liabilities for 2025?", "JPM", "Liabilities", 2025)
    s.one("What were Apple's total liabilities in 2024?", "AAPL", "Liabilities", 2024)
    s.one("Nvidia total liabilities fiscal 2026", "NVDA", "Liabilities", 2026)
    s.one("What did Procter & Gamble earn in net income in 2026?", "PG", NET_INCOME, 2026)
    s.one("What was the net income of Exxon in 2021?", "XOM", NET_INCOME, 2021)
    s.one("How much revenue did JPMorgan bring in during 2025?", "JPM", REVENUE["JPM"], 2025)
    s.one("P&G sales 2023", "PG", REVENUE["PG"], 2023)
    s.one("How much did J&J spend on research and development in 2025?", "JNJ",
        "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost", 2025)  # fmt: skip
    s.one("What did Meta's rival Alphabet spend on research and development in 2023?", "GOOGL",
        "ResearchAndDevelopmentExpense", 2023)  # fmt: skip
    s.one(
        "Capital expenditure at Amazon in 2025", "AMZN", "PaymentsToAcquireProductiveAssets", 2025
    )


def _changes(s: UnseenSet) -> None:
    """Changes."""
    s.change(
        "How much did Apple's net income change from 2023 to 2025?", "AAPL", NET_INCOME, 2023, 2025
    )
    s.change(
        "By how much did Alphabet's revenue increase from 2023 to 2025?",
        "GOOGL",
        "Revenues",
        2023,
        2025,
    )
    s.change(
        "What was the change in Amazon's operating income between 2023 and 2025?",
        "AMZN",
        OPERATING,
        2023,
        2025,
    )
    s.change(
        "How did Coca-Cola's net income change from 2024 to 2025?", "KO", NET_INCOME, 2024, 2025
    )
    s.change("What was JPMorgan's revenue growth from 2022 to 2025?", "JPM", "Revenues", 2022, 2025)
    s.change("Procter & Gamble's revenue CAGR from 2022 to 2026", "PG", "Revenues", 2022, 2026)
    s.change("How much did Exxon's revenue fall from 2022 to 2024?", "XOM", "Revenues", 2022, 2024)
    s.change("Did Walmart's net income go up or down in 2025?", "WMT", NET_INCOME, 2024, 2025)
    s.change(
        "How fast did Nvidia's net income grow from 2024 to 2026?", "NVDA", NET_INCOME, 2024, 2026
    )
    s.change(
        "What was the percentage change in Tesla's revenue in 2025?", "TSLA", "Revenues", 2024, 2025
    )
    s.change(
        "How did total assets at Microsoft change from 2022 to 2025?", "MSFT", ASSETS, 2022, 2025
    )
    s.change("What was the growth in J&J's revenue from 2024 to 2025?", "JNJ", CONTRACT, 2024, 2025)


def _edge_cases(s: UnseenSet) -> None:
    """Negative values and zero denominators."""
    s.one("What was Amazon's pretax income in 2022?", "AMZN",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        2022, "negative value")  # fmt: skip
    s.one("JPMorgan operating cash flow 2024", "JPM", CASH_FLOW, 2024, "negative value")
    a, b = s.v("AMZN", NET_INCOME, 2022), s.v("AMZN", NET_INCOME, 2024)
    s.add("negative value", "By what percentage did Amazon's net income grow from 2022 to 2024?",
        "no percentage: the starting value is below zero", usd(a), usd(b), "starting value is negative")  # fmt: skip
    a, b = s.v("AMZN", NET_INCOME, 2021), s.v("AMZN", NET_INCOME, 2022)
    s.add("negative value", "How did Amazon's net income change from 2021 to 2022?",
        "no percentage: the value went below zero", usd(a), usd(b), usd(b - a),
        "from positive to negative")  # fmt: skip
    a, b = s.v("GOOGL", "PaymentsOfDividends", 2023), s.v("GOOGL", "PaymentsOfDividends", 2024)
    s.add("zero denominator", "How much did Alphabet's dividends grow from 2023 to 2024?",
        "no percentage: division by zero", usd(b), "starting value is zero")  # fmt: skip


def _ratios(s: UnseenSet) -> None:
    """Ratios."""
    s.share(
        "What was Nvidia's gross margin in fiscal 2026?", "NVDA", "GrossProfit", "Revenues", 2026
    )
    s.share("How profitable was Coca-Cola in 2025?", "KO", NET_INCOME, "Revenues", 2025)
    s.share("JPMorgan net margin 2023", "JPM", NET_INCOME, "Revenues", 2023)
    s.share("What was Walmart's operating margin in 2026?", "WMT", OPERATING, "Revenues", 2026)
    s.share(
        "What return on equity did Microsoft earn in 2025?",
        "MSFT",
        NET_INCOME,
        "StockholdersEquity",
        2025,
    )
    a = s.v("TSLA", OPERATING, 2022) / s.v("TSLA", "Revenues", 2022)
    b = s.v("TSLA", OPERATING, 2025) / s.v("TSLA", "Revenues", 2025)
    s.add("ratio", "How did Tesla's operating margin change from 2022 to 2025?",
        f"{b * 100:.4f} - {a * 100:.4f}", pct(a), pct(b),
        f"{_round(abs(b - a) * 100, 1)} percentage points")  # fmt: skip


def _comparisons(s: UnseenSet) -> None:
    """Several companies or years."""
    s.between("Did Microsoft or Alphabet have more operating income in 2025?", 2025,
            ("Microsoft", "MSFT", OPERATING), ("Alphabet", "GOOGL", OPERATING))  # fmt: skip
    s.between("How much more revenue did Exxon have than JPMorgan in 2025?", 2025,
            ("Exxon", "XOM", "Revenues"), ("JPMorgan", "JPM", "Revenues"), gap=True)  # fmt: skip
    s.between("Compare total assets of Coca-Cola and P&G in 2025", 2025,
            ("Procter", "PG", ASSETS), ("Coca-Cola", "KO", ASSETS))  # fmt: skip
    s.between("Which made less net income in 2025, Tesla or Walmart?", 2025,
            ("Tesla", "TSLA", NET_INCOME), ("Walmart", "WMT", NET_INCOME))  # fmt: skip
    s.out[-1]["first"] = "Tesla"
    everyone = {t: s.v(t, NET_INCOME, 2025) for t in CIK}
    best = max(everyone, key=lambda t: everyone[t])
    s.add("comparison", "Which company had the highest net income in 2025?",
        f"largest of {len(everyone)}", usd(everyone[best]))  # fmt: skip
    s.out[-1]["first"] = {"GOOGL": "Alphabet", "AAPL": "Apple", "MSFT": "Microsoft"}[best]
    years = {y: s.v("XOM", NET_INCOME, y) for y in range(2021, 2026)}
    s.add("multi-year", "What was Exxon's best year for net income?", "largest of 2021 to 2025",
        usd(max(years.values())), f"fiscal {max(years, key=lambda y: years[y])}")  # fmt: skip
    s.add("multi-year", "Show Apple's revenue for each year since 2022", "as filed",
        *[usd(s.v("AAPL", CONTRACT, y)) for y in range(2022, 2026)])  # fmt: skip


def _latest_year(s: UnseenSet) -> None:
    """Latest year."""
    s.one("What is the latest total assets figure for Walmart?", "WMT", ASSETS, 2026, "latest year")
    s.out[-1]["expected"].append("fiscal 2026")
    s.one(
        "Give me Johnson & Johnson's most recent net income", "JNJ", NET_INCOME, 2025, "latest year"
    )
    s.out[-1]["expected"].append("fiscal 2025")
    s.one(
        "How much operating income does Procter & Gamble have?",
        "PG",
        OPERATING,
        2026,
        "latest year",
    )
    s.out[-1]["expected"].append("fiscal 2026")


def _refusals(s: UnseenSet) -> None:
    """Must be refused, without a figure."""
    for kind, question in [
        ("unsupported", "What was Coca-Cola's EBITDA in 2024?"),
        ("unsupported", "What was Exxon's net promoter score in 2023?"),
        ("unsupported", "What was Nvidia's market cap in 2025?"),
        ("unsupported", "What was Boeing's net income in 2024?"),
        ("missing data", "What was Exxon's gross margin in 2025?"),
        ("missing data", "What was J&J's operating income in 2024?"),
        ("missing data", "What was JPMorgan's inventory in 2025?"),
        ("different bases", "How much did Nvidia's EPS grow from 2022 to 2024?"),
        ("invalid year", "What was Tesla's revenue in 2005?"),
        ("invalid year", "What will Microsoft's revenue be in 2028?"),
        ("invalid year", "What was Walmart's net income in fiscal 2027?"),
    ]:
        s.add(kind, question, "no figure should be given", refuse=True)


def unseen_questions(v: Filings) -> list[dict[str, Any]]:
    s = UnseenSet(v)
    for section in (
        _statement_lines,
        _changes,
        _edge_cases,
        _ratios,
        _comparisons,
        _latest_year,
        _refusals,
    ):
        section(s)
    return s.out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("data/raw/http_cache"))
    parser.add_argument("--out", type=Path, default=Path("data/eval"))
    args = parser.parse_args()
    filings = Filings(args.cache)
    for name, rows in (("v1", questions(filings)), ("v2", unseen_questions(filings))):
        path = args.out / f"financial_check_{name}.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        print(f"wrote {len(rows)} questions to {path}")


if __name__ == "__main__":
    main()
