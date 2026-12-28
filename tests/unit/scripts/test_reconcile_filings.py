"""The reconciliation report: an unlisted or unsupported citation must never look resolved."""

from __future__ import annotations

import importlib.util
import json
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

from finsight.core.schemas import FilingRef, FinancialFact, FiscalPeriod, FormType
from finsight.ingestion.edgar.cache import ResponseCache
from finsight.ingestion.edgar.client import company_facts_url
from finsight.ingestion.xbrl.facts import ParsedFacts
from finsight.ingestion.xbrl.store import FactStore

pytestmark = pytest.mark.unit
CIK = "0000320193"
QUARTERLY = "0000320193-26-000020"


@pytest.fixture
def script(repo_root: Path) -> ModuleType:
    path = repo_root / "scripts" / "reconcile_filings.py"
    spec = importlib.util.spec_from_file_location("reconcile_filings", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fact(metric: str, tag: str, value: float, *, derived: bool = False) -> FinancialFact:
    return FinancialFact(
        ticker="AAPL", cik=CIK, metric=metric, tag=tag, value=value, derived=derived, unit="USD",
        period_type="instant", end=date(2025, 9, 27), fiscal_year=2025,
        fiscal_period=FiscalPeriod.FY, form=FormType.TEN_Q, filed=date(2026, 7, 31),
        accession=QUARTERLY,
    )  # fmt: skip


def _store(path: Path, *, listed: bool, liabilities: float = 285_508e6) -> None:
    facts = [
        _fact("total_assets", "Assets", 359_241e6),
        _fact("total_equity", "StockholdersEquity", 73_733e6),
        _fact("total_liabilities", "derived:assets-equity", liabilities, derived=True),
    ]
    with FactStore(path) as store:
        store.replace_company_facts("AAPL", ParsedFacts(facts=facts, versions=[]))
        if listed:
            store.upsert_filing(
                FilingRef(
                    cik=CIK, ticker="AAPL", company="Apple Inc.", form=FormType.TEN_Q,
                    accession=QUARTERLY, filed=date(2026, 7, 31),
                    period_of_report=date(2026, 6, 27), fiscal_year=2026,
                    fiscal_period=FiscalPeriod.Q3, primary_doc="aapl-20260627.htm",
                    url="https://www.sec.gov/Archives/edgar/data/320193/000032019326000020/aapl-20260627.htm",
                )
            )  # fmt: skip


def _sec(cache: Path, assets: float) -> None:
    base = {"accn": QUARTERLY, "end": "2025-09-27", "form": "10-Q", "filed": "2026-07-31"}
    values = {"Assets": assets, "StockholdersEquity": 73_733e6}
    tags = {t: {"units": {"USD": [{**base, "val": v}]}} for t, v in values.items()}
    body = json.dumps({"facts": {"us-gaap": tags}})
    ResponseCache(cache).put(company_facts_url(CIK), body.encode())


def test_a_newly_listed_filing_is_reported_as_resolved(script: ModuleType, tmp_path: Path) -> None:
    _store(tmp_path / "before.duckdb", listed=False)
    _store(tmp_path / "facts.duckdb", listed=True)
    _sec(tmp_path / "cache", 359_241e6)
    text, ok = script.reconcile(tmp_path / "before.duckdb", tmp_path, tmp_path / "cache")
    assert ok and "| 3 of 3 | 0 of 3 |" in text and "aapl-20260627.htm" in text


def test_an_unlisted_filing_or_another_value_fails(script: ModuleType, tmp_path: Path) -> None:
    _store(tmp_path / "before.duckdb", listed=False)
    _store(tmp_path / "facts.duckdb", listed=False)
    _sec(tmp_path / "cache", 1.0)
    text, ok = script.reconcile(tmp_path / "before.duckdb", tmp_path, tmp_path / "cache")
    assert not ok and "**unresolved**" in text and "Figures that fail the check" in text


def test_a_calculated_figure_must_equal_its_reported_inputs(
    script: ModuleType, tmp_path: Path
) -> None:
    _store(tmp_path / "facts.duckdb", listed=True, liabilities=1.0)
    _sec(tmp_path / "cache", 359_241e6)
    text, ok = script.reconcile(tmp_path / "facts.duckdb", tmp_path, tmp_path / "cache")
    assert not ok and "AAPL total_liabilities FY2025" in text
