"""Write ``demo_data/``: the small, publishable data bundle behind the public demo.

Run from the repository root, after ``finsight ingest``, ``process`` and ``index``:

    python scripts/build_demo_bundle.py

The fact database is rebuilt from the saved SEC responses rather than copied. The working copy
records where each filing was saved on the developer's machine, and clearing that column in a copy
would leave the old bytes in the file. The build stops if a local path, a personal email address or a key-like string is left
anywhere, including inside the compressed Parquet and DuckDB files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import duckdb

from finsight.config.settings import Settings, get_settings
from finsight.config.universe import CompanySpec, Universe, load_universe
from finsight.evaluation.datasets import load_gold
from finsight.evaluation.regrade import Regraded, counts, regrade_run
from finsight.ingestion.edgar.filings import EdgarSource, find_filings_by_accession
from finsight.ingestion.edgar.saved import SavedSec
from finsight.ingestion.pipeline import HISTORY_YEARS
from finsight.ingestion.xbrl.facts import ParsedFacts, parse_company_facts
from finsight.ingestion.xbrl.store import FactStore
from finsight.processing.pipeline import read_chunks, write_chunks
from finsight.retrieval.query_analysis import QueryAnalyzer

DEFAULT_RUN = "20260923-053616-agent-ollama-test"
OUT = Path("demo_data")
_PRIVATE = {
    "a local path": re.compile(rb"/Users/|/home/[a-z]|[A-Z]:\\Users"),
    "a key-like string": re.compile(rb"sk-ant-|AKIA[0-9A-Z]{12}|gh[pous]_[A-Za-z0-9]{20}"),
}
_EMAIL = re.compile(rb"[A-Za-z0-9._%+-]+@(?:gmail|outlook|hotmail|yahoo|icloud|stonybrook)\.\w+")


class SecResponses(EdgarSource, Protocol):
    def get_company_facts(self, cik: str) -> dict[str, Any]: ...


def export_facts(
    source: Path, target: Path, universe: Universe, sec: SecResponses
) -> dict[str, int]:
    """Parse the facts again from the SEC's own responses, with the filing each one came from.

    Neither the source's ``facts`` nor its catalogue is trusted to be complete, because each was made
    by whichever version of the loader last ran for that company. Restatement history, which the
    demo does not use, is left out.
    """
    target.unlink(missing_ok=True)
    first_year = min(universe.fiscal_years) - HISTORY_YEARS
    old = duckdb.connect(str(source), read_only=True)
    try:
        with FactStore(target) as new:
            for c in universe.companies:
                row = old.execute(
                    "SELECT cik FROM companies WHERE ticker = ?", [c.ticker]
                ).fetchone()
                if row is None:
                    raise SystemExit(f"{c.ticker} is not in {source}")
                parsed = parse_company_facts(
                    sec.get_company_facts(row[0]), ticker=c.ticker,
                    fiscal_year_end=c.fiscal_year_end, min_fiscal_year=first_year,
                )  # fmt: skip
                new.replace_company_facts(c.ticker, ParsedFacts(facts=parsed.facts, versions=[]))
                new.upsert_company(c.ticker, cik=row[0], name=c.name, sector=c.sector,
                                   fiscal_year_end=c.fiscal_year_end)  # fmt: skip
                downloaded = {
                    accession: (sha256, size)
                    for accession, sha256, size in old.execute(
                        "SELECT accession, sha256, size_bytes FROM filings "
                        "WHERE ticker = ? AND sha256 IS NOT NULL",
                        [c.ticker],
                    ).fetchall()
                }
                catalogue_sources(new, c, row[0], sec, downloaded)
            return {t: new.count(t) for t in ("facts", "companies", "filings")}
    finally:
        old.close()


def catalogue_sources(
    store: FactStore,
    company: CompanySpec,
    cik: str,
    sec: SecResponses,
    downloaded: Mapping[str, tuple[str, int]],
) -> None:
    """List every downloaded report and every filing a fact cites, from SEC filing metadata.

    A year-end balance is repeated in the next quarterly report, so the newest value often cites a
    10-Q that was never downloaded. Those rows have no hash or size: they are for citation only.
    """
    wanted = store.uncatalogued_fact_accessions(company.ticker) | set(downloaded)
    found = find_filings_by_accession(
        sec, company.ticker, fiscal_year_end=company.fiscal_year_end, accessions=wanted, cik=cik
    )
    for ref in found:
        sha256, size = downloaded.get(ref.accession, (None, None))
        store.upsert_filing(ref, sha256=sha256, size_bytes=size)
    lost = set(downloaded) - {ref.accession for ref in found}
    if lost:
        raise SystemExit(f"{company.ticker}: no saved SEC metadata for {', '.join(sorted(lost))}")


def export_chunks(source: Path, target: Path) -> int:
    """Passages without the duplicate search text, which only building an index needs."""
    chunks = [c.model_copy(update={"embed_text": None}) for c in read_chunks(source)]
    write_chunks(chunks, target)
    return len(chunks)


def saved_answers(run: str, rows: list[Regraded]) -> dict[str, Any]:
    """Every question of one recorded run, with the original grade beside the revised one."""
    models = sorted({r.answer.model for r in rows if r.answer and r.answer.model.strip()})
    answers = [
        {
            "question": r.question,
            "text": r.answer.text if r.answer else "The model produced no answer.",
            "grade": r.verdict.grade.value,
            "reason": r.verdict.reason,
            "originally_correct": r.original,
            "failed_response": r.failed_response,
            "warnings": list(r.answer.warnings) if r.answer else [],
            "citations": [
                {
                    "source_id": c.source_id,
                    "ticker": c.ticker,
                    "fiscal_year": c.fiscal_year,
                    "url": c.url,
                }
                for c in (r.answer.citations if r.answer else ())
            ],
        }
        for r in rows
    ]
    return {"run": run, "model": ", ".join(models), "counts": counts(rows), "answers": answers}


def _readable_bytes(path: Path) -> bytes:
    """A file's bytes plus, for compressed formats, its decoded contents."""
    data = path.read_bytes()
    if path.suffix == ".parquet":
        data += "\n".join(c.model_dump_json() for c in read_chunks(path)).encode()
    elif path.suffix == ".duckdb":
        con = duckdb.connect(str(path), read_only=True)
        try:
            for (table,) in con.execute("SHOW TABLES").fetchall():
                rows = con.execute(f'SELECT * FROM "{table}"').fetchall()  # noqa: S608 - own schema
                data += "\n".join(map(str, rows)).encode()
        finally:
            con.close()
    return data


def assert_nothing_private(folder: Path) -> None:
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        data = _readable_bytes(path)
        found = [what for what, pattern in _PRIVATE.items() if pattern.search(data)]
        if _EMAIL.search(data):
            found.append("a personal email address")
        if found:
            raise SystemExit(f"{path} contains {' and '.join(found)}; not publishable")


def content_hashes(folder: Path) -> dict[str, str]:
    """Hashes of what the files say, not how they are stored, so two builds can be compared."""

    def digest(lines: list[str]) -> str:
        return hashlib.sha256("\n".join(sorted(lines)).encode()).hexdigest()

    out: dict[str, str] = {}
    if (folder / "facts.duckdb").is_file():
        con = duckdb.connect(str(folder / "facts.duckdb"), read_only=True)
        try:
            for table in ("facts", "companies", "filings"):
                rows = con.execute(f"SELECT * FROM {table}").fetchall()  # noqa: S608 - own schema
                out[table] = digest([str(r) for r in rows])
        finally:
            con.close()
    if (folder / "chunks.parquet").is_file():
        out["passages"] = digest(
            [c.model_dump_json() for c in read_chunks(folder / "chunks.parquet")]
        )
    return out


def write_manifest(out: Path, rows: dict[str, int]) -> None:
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "manifest.json")
    manifest = {
        "description": "Data behind the FinSight public demo. Public SEC filings only.",
        "source": "SEC EDGAR: XBRL company facts and 10-K documents",
        "terms": "https://www.sec.gov/about/webmaster-frequently-asked-questions",
        "built_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "built_by": "scripts/build_demo_bundle.py",
        "rows": rows,
        "content_sha256": content_hashes(out),
        "files": {
            str(p.relative_to(out)): {
                "bytes": p.stat().st_size,
                "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            }
            for p in files
        },
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def build(settings: Settings, run: str, out: Path, sec_cache: Path) -> dict[str, int]:
    out.mkdir(parents=True, exist_ok=True)
    universe = load_universe(settings.configs_dir / "universe.yaml")
    rows = export_facts(settings.fact_db_path, out / "facts.duckdb", universe, SavedSec(sec_cache))
    rows["passages"] = export_chunks(
        settings.processed_dir / "chunks.parquet", out / "chunks.parquet"
    )
    shutil.copytree(settings.index_dir / "bm25", out / "bm25", dirs_exist_ok=True)

    gold = {e.id: e for e in load_gold(settings.eval_dir / "gold_v1.jsonl")}
    analyzer = QueryAnalyzer(universe)
    with FactStore(out / "facts.duckdb") as facts:
        regraded = regrade_run(settings.runs_dir / run, gold, facts, analyzer)
    rows["saved_answers"] = len(regraded)
    (out / "saved_answers.json").write_text(
        json.dumps(saved_answers(run, regraded), indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    write_manifest(out, rows)
    assert_nothing_private(out)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default=DEFAULT_RUN, help="run folder under reports/runs/")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--sec-cache", type=Path, help="saved SEC responses (data/raw/http_cache)")
    args = parser.parse_args()
    out: Path = args.out
    settings = get_settings()
    rows = build(settings, args.run, out, args.sec_cache or settings.raw_dir / "http_cache")
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"wrote {out}/ ({size / 1e6:.0f} MB): {rows}")
    print("privacy check passed: no local paths, personal email addresses or keys")


if __name__ == "__main__":
    main()
