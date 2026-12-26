"""Write ``demo_data/``: the small, publishable data bundle behind the public demo.

Run from the repository root, after ``finsight ingest``, ``process`` and ``index``:

    python scripts/build_demo_bundle.py

The fact database is rebuilt rather than copied. The working copy records where each filing was
saved on the developer's machine, and clearing that column in a copy would leave the old bytes in
the file. The build stops if a local path, a personal email address or a key-like string is left
anywhere, including inside the compressed Parquet and DuckDB files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from finsight.config.settings import Settings, get_settings
from finsight.config.universe import load_universe
from finsight.evaluation.datasets import load_gold
from finsight.evaluation.regrade import Regraded, counts, regrade_run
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


def export_facts(source: Path, target: Path) -> dict[str, int]:
    """Copy what the demo reads into a new database, without local file paths.

    ``fact_versions`` (restatement history) is left empty: nothing in the demo uses it.
    """
    target.unlink(missing_ok=True)
    FactStore(target).close()  # creates the schema
    con = duckdb.connect(str(target))
    try:
        quoted = str(source).replace("'", "''")
        con.execute(f"ATTACH '{quoted}' AS src (READ_ONLY)")
        con.execute("INSERT INTO facts SELECT * FROM src.facts")
        con.execute("INSERT INTO companies SELECT * FROM src.companies")
        con.execute("INSERT INTO filings SELECT * REPLACE (NULL AS local_path) FROM src.filings")
        con.execute("DETACH src")
        con.execute("CHECKPOINT")
    finally:
        con.close()
    with FactStore(source) as old, FactStore(target) as new:
        for table in ("facts", "companies", "filings"):
            if old.count(table) != new.count(table):
                raise SystemExit(f"{table}: {new.count(table)} rows exported, {old.count(table)} expected")
        return {t: new.count(t) for t in ("facts", "companies", "filings")}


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
                {"source_id": c.source_id, "ticker": c.ticker, "fiscal_year": c.fiscal_year, "url": c.url}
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


def write_manifest(out: Path, rows: dict[str, int]) -> None:
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "manifest.json")
    manifest = {
        "description": "Data behind the FinSight public demo. Public SEC filings only.",
        "source": "SEC EDGAR: XBRL company facts and 10-K documents",
        "terms": "https://www.sec.gov/about/webmaster-frequently-asked-questions",
        "built_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "built_by": "scripts/build_demo_bundle.py",
        "rows": rows,
        "files": {
            str(p.relative_to(out)): {
                "bytes": p.stat().st_size,
                "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            }
            for p in files
        },
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def build(settings: Settings, run: str, out: Path) -> dict[str, int]:
    out.mkdir(parents=True, exist_ok=True)
    rows = export_facts(settings.fact_db_path, out / "facts.duckdb")
    rows["passages"] = export_chunks(settings.processed_dir / "chunks.parquet", out / "chunks.parquet")
    shutil.copytree(settings.index_dir / "bm25", out / "bm25", dirs_exist_ok=True)

    gold = {e.id: e for e in load_gold(settings.eval_dir / "gold_v1.jsonl")}
    analyzer = QueryAnalyzer(load_universe(settings.configs_dir / "universe.yaml"))
    with FactStore(out / "facts.duckdb") as facts:
        regraded = regrade_run(settings.runs_dir / run, gold, facts, analyzer)
    rows["saved_answers"] = len(regraded)
    (out / "saved_answers.json").write_text(
        json.dumps(saved_answers(run, regraded), indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    write_manifest(out, rows)
    assert_nothing_private(out)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default=DEFAULT_RUN, help="run folder under reports/runs/")
    args = parser.parse_args()
    rows = build(get_settings(), args.run, OUT)
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"wrote {OUT}/ ({size / 1e6:.0f} MB): {rows}")
    print("privacy check passed: no local paths, personal email addresses or keys")


if __name__ == "__main__":
    main()
