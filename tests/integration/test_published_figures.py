"""The parsed fact store must agree with figures published in the companies' own 10-Ks.

Integration test: it needs the real store built by `finsight ingest`, so it is skipped on a
fresh clone / in CI. Expected values are USD millions copied from the filed financial statements.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from finsight.core.schemas import FiscalPeriod
from finsight.ingestion.xbrl.store import FactStore

pytestmark = pytest.mark.integration

FORMER_XOM_CIK = "0000034088"  # Exxon Mobil Corporation, before the 2026 reorganisation
PUBLISHED = [
    ("AAPL", "revenue", 2024, 391_035),
    ("AAPL", "net_income", 2024, 93_736),
    ("AAPL", "gross_profit", 2024, 180_683),
    ("AAPL", "total_assets", 2024, 364_980),
    ("MSFT", "revenue", 2024, 245_122),
    ("MSFT", "net_income", 2024, 88_136),
    ("NVDA", "revenue", 2024, 60_922),
    ("NVDA", "net_income", 2024, 29_760),
    ("JPM", "net_income", 2023, 49_552),
    ("AMZN", "revenue", 2023, 574_785),
    ("WMT", "revenue", 2024, 648_125),
    ("GOOGL", "revenue", 2023, 307_394),
    ("TSLA", "revenue", 2023, 96_773),
    ("JNJ", "revenue", 2023, 85_159),
]


DB = Path(__file__).resolve().parents[2] / "data" / "processed" / "facts.duckdb"


@pytest.fixture(scope="module")
def store() -> Iterator[FactStore]:
    if not DB.is_file():
        pytest.skip("fact store not built; run `finsight ingest` first")
    with FactStore(DB) as opened:
        yield opened


@pytest.mark.parametrize(("ticker", "metric", "year", "millions"), PUBLISHED)
def test_matches_published_figure(
    store: FactStore, ticker: str, metric: str, year: int, millions: int
) -> None:
    fact = store.get_fact(ticker, metric, year)
    assert fact is not None, f"{ticker} {metric} FY{year} missing"
    assert fact.value / 1e6 == pytest.approx(millions, abs=1)


def test_derived_q4_matches_the_published_quarter(store: FactStore) -> None:
    q4 = store.get_fact("AAPL", "revenue", 2024, FiscalPeriod.Q4)
    assert q4 is not None
    assert q4.derived
    assert q4.value / 1e6 == pytest.approx(94_930, abs=1)


def test_xom_history_survives_the_holding_company_reorganisation(store: FactStore) -> None:
    """The ticker now belongs to a new holding company with a new CIK and no 10-K history.

    What has to survive is one searchable annual report per year and the figures for each. The
    catalogue also lists quarterly reports, which only link a figure to its source, so the number
    of rows for XOM says nothing about this.
    """
    years = [2021, 2022, 2023, 2024, 2025]
    reports = store.sql(
        "SELECT fiscal_year, form, cik, url FROM filings "
        "WHERE ticker = 'XOM' AND sha256 IS NOT NULL ORDER BY fiscal_year"
    )
    assert reports["fiscal_year"].tolist() == years
    assert set(reports["form"]) == {"10-K"}
    assert set(reports["cik"]) == {FORMER_XOM_CIK}
    assert reports["url"].str.contains("/data/34088/").all()
    for year in years:
        for metric in ("revenue", "net_income", "total_assets"):
            fact = store.get_fact("XOM", metric, year)
            assert fact is not None and fact.cik == FORMER_XOM_CIK, f"{metric} FY{year}"


def test_every_listed_filing_is_there_for_a_reason(store: FactStore) -> None:
    """A row is a searchable report or the source of a figure; nothing else, and none twice."""
    unused = store.sql(
        "SELECT ticker, accession FROM filings WHERE sha256 IS NULL "
        "AND accession NOT IN (SELECT accession FROM facts) "
        "AND accession NOT IN (SELECT accession FROM fact_versions)"
    )
    assert unused.empty
    assert store.filings()["accession"].is_unique
