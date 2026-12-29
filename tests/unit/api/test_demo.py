"""The public demo: bundle export, LLM-free services and the in-process server."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import shutil
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest

from finsight.agent.tools import AgentContext
from finsight.api.demo import DEMO_LLM_PROVIDER, build_demo_services, start_demo
from finsight.config.universe import Universe
from finsight.core.exceptions import ConfigError
from finsight.core.schemas import Answer, FilingRef, FiscalPeriod, FormType
from finsight.evaluation.grading import Grade, Verdict
from finsight.evaluation.regrade import Regraded
from finsight.indexing.sparse_index import SparseIndex
from finsight.ingestion.xbrl.concepts import METRICS
from finsight.ingestion.xbrl.store import FactStore
from finsight.processing.pipeline import read_chunks, write_chunks

pytestmark = pytest.mark.unit
CIKS = {"AAPL": "0000000001", "MSFT": "0000000002", "JPM": "0000000003"}
LOCAL_PATH = "/Users/someone/finsight/data/raw/doc.htm"


@pytest.fixture
def bundle_script(repo_root: Path) -> ModuleType:
    path = repo_root / "scripts" / "build_demo_bundle.py"
    spec = importlib.util.spec_from_file_location("build_demo_bundle", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _source_facts(ctx: AgentContext, path: Path) -> None:
    """A fact database on disk whose filing catalogue records a private local path."""
    columns = "ticker, cik, metric, tag, value, unit, period_type, start_date, end_date, "
    columns += "fiscal_year, fiscal_period, form, filed, accession, derived"
    rows = ctx.facts.sql(f"SELECT {columns} FROM facts")
    with FactStore(path) as store:
        store._con.register("rows", rows)
        store._con.execute("INSERT INTO facts SELECT * FROM rows")
        for c in ctx.universe.companies:
            store.upsert_company(c.ticker, cik=CIKS.get(c.ticker, "0000000009"), name=c.name, sector=c.sector,
                                 fiscal_year_end=c.fiscal_year_end)  # fmt: skip
        for f in ctx.facts.filings().itertuples():
            ref = FilingRef(
                cik=f.cik, ticker=f.ticker, company=f.company, form=FormType(f.form),
                accession=f.accession, filed=f.filed.date(),
                period_of_report=f.period_of_report.date(), fiscal_year=int(f.fiscal_year),
                fiscal_period=FiscalPeriod(f.fiscal_period), primary_doc=f.primary_doc, url=f.url,
            )  # fmt: skip
            store.upsert_filing(ref, local_path=LOCAL_PATH)


class SavedResponses:
    """The same figures and filings as the SEC would return them, one answer per CIK."""

    def __init__(self, ctx: AgentContext) -> None:
        tags = {spec.name: spec.tags[0] for spec in METRICS}
        self.facts: dict[str, dict[str, Any]] = {}
        self.filings: dict[str, list[dict[str, str]]] = {}
        for f in ctx.facts.sql("SELECT * FROM facts").itertuples():
            row = {"end": f"{f.end_date:%Y-%m-%d}", "val": f.value, "form": f.form,
                   "filed": f"{f.filed:%Y-%m-%d}", "accn": f.accession}  # fmt: skip
            if f.period_type == "duration":
                row["start"] = f"{f.start_date:%Y-%m-%d}"
            empty = {"cik": 1, "facts": {"us-gaap": {}}}
            gaap = self.facts.setdefault(CIKS[f.ticker], empty)["facts"]["us-gaap"]
            gaap.setdefault(tags[f.metric], {"units": {f.unit: []}})["units"][f.unit].append(row)
        for r in ctx.facts.filings().itertuples():
            self.filings.setdefault(CIKS[r.ticker], []).append(
                {"accessionNumber": r.accession, "form": r.form, "primaryDocument": r.primary_doc,
                 "filingDate": f"{r.filed:%Y-%m-%d}", "reportDate": f"{r.period_of_report:%Y-%m-%d}"}
            )  # fmt: skip

    def ticker_to_cik(self, ticker: str) -> str:
        return CIKS[ticker]

    def get_company_facts(self, cik: str) -> dict[str, Any]:
        return self.facts[cik]

    def get_submissions(self, cik: str) -> dict[str, Any]:
        rows = self.filings.get(cik, [])
        recent = {k: [r[k] for r in rows] for k in (rows[0] if rows else {})}
        return {"name": "Example Inc.", "filings": {"recent": recent, "files": []}}

    def get_submissions_page(self, name: str) -> dict[str, Any]:
        raise AssertionError(f"no older page {name} is expected")


def _with_facts(ctx: AgentContext) -> Universe:
    companies = tuple(c for c in ctx.universe.companies if c.ticker in ctx.facts.tickers())
    return ctx.universe.model_copy(update={"companies": companies})


@pytest.fixture
def demo_root(
    ctx: AgentContext, tmp_path: Path, repo_root: Path, bundle_script: ModuleType
) -> Path:
    root = tmp_path / "repo"
    bundle = root / "demo_data"
    bundle.mkdir(parents=True)
    (root / "configs").mkdir()
    shutil.copy(repo_root / "configs" / "universe.yaml", root / "configs")
    chunks = list(ctx.retriever.catalogue.values())
    write_chunks(chunks, bundle / "chunks.parquet")
    index = SparseIndex()
    index.build(chunks)
    index.save(bundle / "bm25")
    _source_facts(ctx, tmp_path / "source.duckdb")
    bundle_script.export_facts(
        tmp_path / "source.duckdb", bundle / "facts.duckdb", _with_facts(ctx), SavedResponses(ctx)
    )
    return root


def test_exported_facts_keep_the_data_but_not_local_paths(
    demo_root: Path, tmp_path: Path, bundle_script: ModuleType
) -> None:
    with FactStore(tmp_path / "source.duckdb") as src:
        expected = (src.count("facts"), src.count("filings"))
        assert src.filings()["local_path"].eq(LOCAL_PATH).all()
    with FactStore(demo_root / "demo_data" / "facts.duckdb") as out:
        assert (out.count("facts"), out.count("filings")) == expected
        assert out.filings()["local_path"].isna().all()
    bundle_script.assert_nothing_private(demo_root / "demo_data")


def test_a_wrong_stored_fact_is_corrected_from_the_sec_responses(
    ctx: AgentContext, tmp_path: Path, bundle_script: ModuleType
) -> None:
    """The working database may have been written by an older loader; the bundle must not copy it."""
    _source_facts(ctx, tmp_path / "s.duckdb")
    with FactStore(tmp_path / "s.duckdb") as store:
        store._con.execute("UPDATE facts SET value = 1 WHERE ticker = 'AAPL'")
    universe = _with_facts(ctx)
    bundle_script.export_facts(
        tmp_path / "s.duckdb", tmp_path / "out.duckdb", universe, SavedResponses(ctx)
    )
    with FactStore(tmp_path / "out.duckdb") as out:
        fact = out.get_fact("AAPL", "revenue", 2024)
    assert fact is not None and fact.value == 391_035e6


def test_every_fact_gets_its_filing_even_if_the_old_catalogue_lacks_it(
    ctx: AgentContext, tmp_path: Path, bundle_script: ModuleType
) -> None:
    """The first real build failed here: new facts were paired with an older list of filings."""
    _source_facts(ctx, tmp_path / "s.duckdb")
    with FactStore(tmp_path / "s.duckdb") as store:
        store._con.execute("DELETE FROM filings")
    out_path = tmp_path / "out.duckdb"
    bundle_script.export_facts(
        tmp_path / "s.duckdb", out_path, _with_facts(ctx), SavedResponses(ctx)
    )
    with FactStore(out_path) as out:
        assert all(not out.uncatalogued_fact_accessions(t) for t in out.tickers())
        listed = out.filings()
        assert listed["url"].str.startswith("https://www.sec.gov/Archives/").all()
        assert listed["sha256"].isna().all()  # none was downloaded, so none claims to be searchable


def test_a_filing_the_sec_does_not_list_is_left_unlinked_not_guessed(
    ctx: AgentContext, tmp_path: Path, bundle_script: ModuleType
) -> None:
    _source_facts(ctx, tmp_path / "s.duckdb")
    sec = SavedResponses(ctx)
    gone = sec.filings[CIKS["AAPL"]].pop()["accessionNumber"]
    out_path = tmp_path / "out.duckdb"
    bundle_script.export_facts(tmp_path / "s.duckdb", out_path, _with_facts(ctx), sec)
    with FactStore(out_path) as out:
        assert out.uncatalogued_fact_accessions("AAPL") <= {gone}
        assert gone not in set(out.filings()["accession"])
        assert out.count("facts") == ctx.facts.count("facts")  # the figures themselves are kept


def test_a_downloaded_report_without_sec_metadata_stops_the_build(
    ctx: AgentContext, tmp_path: Path, bundle_script: ModuleType
) -> None:
    _source_facts(ctx, tmp_path / "s.duckdb")
    with FactStore(tmp_path / "s.duckdb") as store:
        store._con.execute("UPDATE filings SET sha256 = 'x', size_bytes = 1")
    sec = SavedResponses(ctx)
    sec.filings.clear()
    with pytest.raises(SystemExit, match="no saved SEC metadata"):
        bundle_script.export_facts(
            tmp_path / "s.duckdb", tmp_path / "out.duckdb", _with_facts(ctx), sec
        )


def test_two_builds_have_the_same_content(demo_root: Path, bundle_script: ModuleType) -> None:
    first = bundle_script.content_hashes(demo_root / "demo_data")
    assert set(first) == {"facts", "companies", "filings", "passages"}
    assert bundle_script.content_hashes(demo_root / "demo_data") == first


def test_a_local_path_anywhere_stops_the_build(tmp_path: Path, bundle_script: ModuleType) -> None:
    (tmp_path / "x.json").write_text(LOCAL_PATH)
    with pytest.raises(SystemExit, match="not publishable"):
        bundle_script.assert_nothing_private(tmp_path)


def test_a_local_path_inside_a_compressed_file_is_found(
    ctx: AgentContext, tmp_path: Path, bundle_script: ModuleType
) -> None:
    chunk = next(iter(ctx.retriever.catalogue.values()))
    filler = "ordinary words about revenue " * 200
    write_chunks([chunk.model_copy(update={"text": filler + LOCAL_PATH})], tmp_path / "c.parquet")
    with pytest.raises(SystemExit, match="a local path"):
        bundle_script.assert_nothing_private(tmp_path)


def test_exported_passages_drop_only_the_search_text(
    ctx: AgentContext, tmp_path: Path, bundle_script: ModuleType
) -> None:
    chunks = list(ctx.retriever.catalogue.values())
    write_chunks(chunks, tmp_path / "in.parquet")
    assert bundle_script.export_chunks(tmp_path / "in.parquet", tmp_path / "out.parquet") == 5
    out = read_chunks(tmp_path / "out.parquet")
    assert [(c.id, c.text, c.metadata) for c in out] == [(c.id, c.text, c.metadata) for c in chunks]
    assert all(c.embed_text is None for c in out)


def test_saved_answers_keep_failures_and_both_grades(bundle_script: ModuleType) -> None:
    def row(question: str, text: str | None, original: bool | None, grade: Grade) -> Regraded:
        answer = None if text is None else Answer(question=question, text=text, model="m")
        return Regraded(question, question, answer, original, Verdict(grade, "why"))

    saved = bundle_script.saved_answers(
        "run-1",
        [
            row("a", "42", True, Grade.CORRECT),
            row("b", "32.6%", True, Grade.INCORRECT),
            row("c", '{"name": "search"}', None, Grade.NOT_EVALUATED),
            row("d", None, False, Grade.INCORRECT),
        ],
    )
    assert saved["model"] == "m" and saved["counts"]["incorrect"] == 2
    assert [a["text"] for a in saved["answers"][:3]] == ["42", "32.6%", '{"name": "search"}']
    assert [a["originally_correct"] for a in saved["answers"]] == [True, True, None, False]
    assert [a["failed_response"] for a in saved["answers"]] == [False, False, True, False]
    assert "no answer" in saved["answers"][3]["text"]


def test_manifest_lists_every_file_with_its_checksum(
    tmp_path: Path, bundle_script: ModuleType
) -> None:
    (tmp_path / "a.txt").write_text("abc")
    bundle_script.write_manifest(tmp_path, {"facts": 1})
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["rows"] == {"facts": 1}
    assert manifest["files"]["a.txt"] == {"bytes": 3, "sha256": hashlib.sha256(b"abc").hexdigest()}


def test_demo_never_configures_an_llm_even_with_credentials(
    demo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-only")
    services = build_demo_services(demo_root)
    assert not services.llm_available and services.default_mode == "router"
    assert services.llm_provider == DEMO_LLM_PROVIDER
    services.ctx.facts.close()


def test_missing_bundle_says_how_to_build_it(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="build_demo_bundle"):
        build_demo_services(tmp_path)


def test_demo_answers_over_http(demo_root: Path) -> None:
    url = start_demo(demo_root)
    ready = httpx.get(f"{url}/readyz").json()
    assert ready["status"] == "ready" and ready["index_chunks"] == 5
    # At INFO, httpx writes request addresses, and with them what a visitor searched for.
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)

    def ask(question: str) -> dict[str, object]:
        response = httpx.post(f"{url}/v1/query", json={"question": question})
        assert response.status_code == 200
        return dict(response.json()["answer"])

    assert "$391,035 million" in str(ask("What was Apple's revenue in fiscal 2024?")["text"])
    assert ask("What manufacturing risks does Apple describe?")["citations"]
