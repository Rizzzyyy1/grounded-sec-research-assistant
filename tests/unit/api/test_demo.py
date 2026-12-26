"""The public demo: bundle export, LLM-free services and the in-process server."""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path
from types import ModuleType

import httpx
import pytest

from finsight.agent.tools import AgentContext
from finsight.api.demo import DEMO_LLM_PROVIDER, build_demo_services, start_demo
from finsight.core.exceptions import ConfigError
from finsight.core.schemas import FilingRef, FiscalPeriod, FormType
from finsight.indexing.sparse_index import SparseIndex
from finsight.ingestion.xbrl.store import FactStore
from finsight.processing.pipeline import write_chunks

pytestmark = pytest.mark.unit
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
        for f in ctx.facts.filings().itertuples():
            ref = FilingRef(
                cik=f.cik, ticker=f.ticker, company=f.company, form=FormType(f.form),
                accession=f.accession, filed=f.filed.date(),
                period_of_report=f.period_of_report.date(), fiscal_year=int(f.fiscal_year),
                fiscal_period=FiscalPeriod(f.fiscal_period), primary_doc=f.primary_doc, url=f.url,
            )  # fmt: skip
            store.upsert_filing(ref, local_path=LOCAL_PATH)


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
    bundle_script.export_facts(tmp_path / "source.duckdb", bundle / "facts.duckdb")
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


def test_a_local_path_anywhere_stops_the_build(tmp_path: Path, bundle_script: ModuleType) -> None:
    (tmp_path / "x.json").write_text(LOCAL_PATH)
    with pytest.raises(SystemExit, match="not publishable"):
        bundle_script.assert_nothing_private(tmp_path)


def test_saved_answers_keep_every_question_including_failures(
    tmp_path: Path, bundle_script: ModuleType
) -> None:
    ok = {"text": "42", "model": "m", "warnings": [], "citations": []}
    rows = [
        {"question": "a", "correct": True, "error": None, "answer": ok},
        {"question": "b", "correct": False, "error": "timeout", "answer": None},
    ]
    (tmp_path / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    saved = bundle_script.saved_answers(tmp_path)
    assert saved["model"] == "m"
    assert [a["correct"] for a in saved["answers"]] == [True, False]
    assert "timeout" in saved["answers"][1]["text"]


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

    def ask(question: str) -> dict[str, object]:
        response = httpx.post(f"{url}/v1/query", json={"question": question})
        assert response.status_code == 200
        return dict(response.json()["answer"])

    assert "$391,035 million" in str(ask("What was Apple's revenue in fiscal 2024?")["text"])
    assert ask("What manufacturing risks does Apple describe?")["citations"]
