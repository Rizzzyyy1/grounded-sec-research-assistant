"""Build ``data/eval/financial_check_v1.jsonl``: questions with independently calculated answers.

Standard library only, on purpose. It imports nothing from ``finsight``, reads the raw SEC
company-facts JSON, picks its own XBRL tags and does its own arithmetic, so an error in the
project's loader, tools or formatting cannot also be in the expected answer.

    python scripts/make_financial_check.py --cache data/raw/http_cache

The questions were written by an AI model and have not been reviewed by a person.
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

    growth("How much did Microsoft's revenue grow from 2023 to 2025?", "MSFT", REVENUE["MSFT"], 2023, 2025)
    growth("How much did Nvidia's revenue grow between 2023 and 2025?", "NVDA", "Revenues", 2023, 2025)
    growth("What was Walmart's revenue growth from 2024 to 2025?", "WMT", "Revenues", 2024, 2025)
    growth("What was Apple's revenue CAGR from 2021 to 2025?", "AAPL", CONTRACT, 2021, 2025)
    growth("How did Alphabet's net income change from 2022 to 2024?", "GOOGL", NET_INCOME, 2022, 2024)
    growth("How did Tesla's net income change from 2023 to 2024?", "TSLA", NET_INCOME, 2023, 2024)
    growth("By what percentage did Exxon's net income change from 2022 to 2024?", "XOM", NET_INCOME, 2022, 2024)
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
    points = v("AAPL", "GrossProfit", 2024) / rev("AAPL", 2024) - v("AAPL", "GrossProfit", 2022) / rev("AAPL", 2022)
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
    add("unsupported", "What was JPMorgan's gross margin in 2024?", refuse=True)
    add("unsupported", "What was Apple's stock price at the end of 2024?", refuse=True)
    add("unsupported", "What was Netflix's revenue in 2024?", refuse=True)
    add("unsupported", "What was Tesla's customer satisfaction score in 2024?", refuse=True)
    add("invalid year", "What was Apple's revenue in 2035?", refuse=True)
    add("invalid year", "What was Microsoft's net income in 1998?", refuse=True)
    add("invalid year", "What was Amazon's net income in fiscal 2026?", refuse=True)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("data/raw/http_cache"))
    parser.add_argument("--out", type=Path, default=Path("data/eval/financial_check_v1.jsonl"))
    args = parser.parse_args()
    rows = questions(Filings(args.cache))
    args.out.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    print(f"wrote {len(rows)} questions to {args.out}")


if __name__ == "__main__":
    main()
