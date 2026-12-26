"""Write ``demo_data/``: the small, publishable data bundle behind the public demo.

Run once from the repository root, after ``finsight ingest``, ``process`` and ``index``:

    python scripts/build_demo_bundle.py

The fact database is rebuilt rather than copied. The working copy records where each filing was
saved on the developer's machine, and clearing that column in a copy would leave the old bytes in
the file.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

import duckdb

from finsight.config.settings import Settings, get_settings
from finsight.ingestion.xbrl.store import FactStore

DEFAULT_RUN = "20260923-053616-agent-ollama-test"
OUT = Path("demo_data")
PRIVATE_MARKERS = (b"/Users/", b"/home/", b"C:\\Users")


def export_facts(source: Path, target: Path) -> None:
    """Copy every table into a new database, without local file paths."""
    target.unlink(missing_ok=True)
    FactStore(target).close()  # creates the schema
    con = duckdb.connect(str(target))
    try:
        quoted = str(source).replace("'", "''")
        con.execute(f"ATTACH '{quoted}' AS src (READ_ONLY)")
        for table in ("facts", "fact_versions", "companies"):
            con.execute(f"INSERT INTO {table} SELECT * FROM src.{table}")  # noqa: S608
        con.execute("INSERT INTO filings SELECT * REPLACE (NULL AS local_path) FROM src.filings")
        con.execute("DETACH src")
        con.execute("CHECKPOINT")
    finally:
        con.close()


def saved_answers(run_dir: Path) -> dict[str, Any]:
    """Every question of one recorded run, keeping only what the page shows."""
    lines = (run_dir / "results.jsonl").read_text(encoding="utf-8").splitlines()
    results = [json.loads(line) for line in lines if line.strip()]
    answers, models = [], set()
    for r in results:
        answer = r["answer"] or {}
        if answer.get("model"):
            models.add(answer["model"])
        answers.append(
            {
                "question": r["question"],
                "correct": r["correct"],
                "text": answer.get("text") or f"No answer: {r['error']}",
                "warnings": answer.get("warnings", []),
                "citations": [
                    {k: c[k] for k in ("source_id", "ticker", "fiscal_year", "url")}
                    for c in answer.get("citations", [])
                ],
            }
        )
    return {"run": run_dir.name, "model": ", ".join(sorted(models)), "answers": answers}


def assert_nothing_private(folder: Path) -> None:
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        data = path.read_bytes()
        for marker in PRIVATE_MARKERS:
            if marker in data:
                raise SystemExit(f"{path} contains a local path; not publishable")


def build(settings: Settings, run: str, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    export_facts(settings.fact_db_path, out / "facts.duckdb")
    shutil.copyfile(settings.processed_dir / "chunks.parquet", out / "chunks.parquet")
    shutil.copytree(settings.index_dir / "bm25", out / "bm25", dirs_exist_ok=True)
    payload = saved_answers(settings.runs_dir / run)
    (out / "saved_answers.json").write_text(
        json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    assert_nothing_private(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default=DEFAULT_RUN, help="run folder under reports/runs/")
    args = parser.parse_args()
    build(get_settings(), args.run, OUT)
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"wrote {OUT}/ ({size / 1e6:.0f} MB); no local paths found")


if __name__ == "__main__":
    main()
