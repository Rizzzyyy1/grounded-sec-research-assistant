"""Check the finished ``demo_data/`` bundle: integrity, coverage, units, sources and privacy.

    python scripts/check_demo_data.py [--rebuilt other_bundle] [--out report.json]

Reads the files as any outside user could, with DuckDB and PyArrow only, and imports nothing from
``finsight``. With ``--rebuilt`` it also checks that a second build holds the same data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb
import pyarrow.parquet as pq


def storage_format(path: Path) -> int:
    """The format number in a DuckDB file's header. 64 is the one every DuckDB from 1.0 can read."""
    with path.open("rb") as f:
        return int.from_bytes(f.read(20)[12:20], "little")


def check_filings(one: Callable[[str], int], need: Callable[[bool, str], None]) -> dict[str, int]:
    """Every recent figure must link to a listed SEC filing that agrees with it."""
    unlinked = one(
        "SELECT count(*) FROM facts WHERE fiscal_period = 'FY' AND fiscal_year >= 2021 "
        "AND accession NOT IN (SELECT accession FROM filings WHERE url LIKE 'https://www.sec.gov/%')"
    )
    need(unlinked == 0, f"{unlinked} annual facts since 2021 without a filing link")
    no_filing = "accession NOT IN (SELECT accession FROM filings)"
    recent = one(f"SELECT count(*) FROM facts WHERE fiscal_year >= 2021 AND {no_filing}")  # noqa: S608
    need(recent == 0, f"{recent} quarterly or annual facts since 2021 cite an unlisted filing")
    differ = one(
        "SELECT count(*) FROM facts f JOIN filings g ON f.accession = g.accession "
        "WHERE f.cik <> g.cik OR f.form <> g.form OR f.filed <> g.filed"
    )
    need(differ == 0, f"{differ} facts disagree with the filing they cite")
    paths = one("SELECT count(*) FROM filings WHERE local_path IS NOT NULL")
    need(paths == 0, f"{paths} filings keep a local path")
    return {
        "filings_catalogued": one("SELECT count(*) FROM filings"),
        "filings_for_citation_only": one("SELECT count(*) FROM filings WHERE sha256 IS NULL"),
        "filings_cited_by_facts": one("SELECT count(DISTINCT accession) FROM facts"),
        "recent_facts_without_a_filing": recent,
        "facts_before_2021_without_a_filing": one(
            f"SELECT count(*) FROM facts WHERE fiscal_year < 2021 AND {no_filing}"  # noqa: S608
        ),
    }


def check(bundle: Path, rebuilt: Path | None) -> tuple[dict[str, Any], list[str]]:
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    problems: list[str] = []

    def need(ok: bool, message: str) -> None:
        if not ok:
            problems.append(message)

    for name, meta in manifest["files"].items():
        digest = hashlib.sha256((bundle / name).read_bytes()).hexdigest()
        need(digest == meta["sha256"], f"{name} does not match its checksum")

    written = storage_format(bundle / "facts.duckdb")
    need(written == 64, f"facts.duckdb uses storage format {written}, which older versions refuse")
    con = duckdb.connect(str(bundle / "facts.duckdb"), read_only=True)

    def rows(sql: str) -> list[Any]:
        return con.execute(sql).fetchall()

    def one(sql: str) -> int:
        return int(rows(sql)[0][0])

    duplicates = one(
        "SELECT count(*) FROM (SELECT 1 FROM facts "
        "GROUP BY ticker, metric, unit, fiscal_year, fiscal_period HAVING count(*) > 1)"
    )
    need(duplicates == 0, f"{duplicates} duplicate facts")
    nulls = one(
        "SELECT count(*) FROM facts WHERE value IS NULL OR end_date IS NULL OR accession IS NULL"
    )
    need(nulls == 0, f"{nulls} facts with missing values")
    units = dict(rows("SELECT unit, count(*) FROM facts GROUP BY unit"))
    need(set(units) == {"USD", "USD/shares"}, f"unexpected units {units}")
    late = one("SELECT count(*) FROM facts WHERE end_date > filed")
    need(late == 0, f"{late} facts filed before their period ended")
    # A company's annual figures must all close on one date per year, within 52/53-week drift.
    spread = rows(
        "SELECT ticker, fiscal_year FROM facts WHERE fiscal_period = 'FY' GROUP BY ticker, fiscal_year "
        "HAVING max(end_date) - min(end_date) > 10"
    )
    need(not spread, f"annual figures with different year ends: {spread}")
    filings = check_filings(one, need)
    history = one("SELECT count(*) FROM fact_versions")
    need(history == 0, "restatement history was exported")
    coverage = {
        t: {"first": lo, "latest": hi, "annual_figures": n}
        for t, lo, hi, n in rows(
            "SELECT ticker, min(fiscal_year), max(fiscal_year), count(*) FROM facts "
            "WHERE fiscal_period = 'FY' AND metric IN ('revenue', 'net_income') AND fiscal_year >= 2021 "
            "GROUP BY ticker ORDER BY ticker"
        )
    }
    need(len(coverage) == 12, f"{len(coverage)} companies with annual figures")
    for t, c in coverage.items():
        need(c["annual_figures"] == 2 * (c["latest"] - c["first"] + 1), f"{t}: a year is missing")

    table = pq.read_table(bundle / "chunks.parquet").to_pylist()
    ids = {p["id"] for p in table}
    need(len(ids) == len(table), "duplicate passage ids")
    need(all(p["text"].strip() for p in table), "empty passages")
    searchable = {_field(p, "accession") for p in table}
    marked = {a for (a,) in rows("SELECT accession FROM filings WHERE sha256 IS NOT NULL")}
    need(searchable == marked, "the filings marked as searchable are not the ones with passages")
    saved = json.loads((bundle / "saved_answers.json").read_text(encoding="utf-8"))
    counts = {
        "facts": one("SELECT count(*) FROM facts"),
        "annual_facts": one("SELECT count(*) FROM facts WHERE fiscal_period = 'FY'"),
        "companies": one("SELECT count(*) FROM companies"),
        **filings,
        "annual_reports_searchable": len(searchable),
        "passages": len(table),
        "repeated_passages": len(table) - len({(_field(p, "accession"), p["text"]) for p in table}),
        "saved_answers": len(saved["answers"]),
    }
    con.close()
    for name in ("facts", "companies", "passages", "saved_answers"):
        need(counts[name] == manifest["rows"][name], f"{name}: manifest and file disagree")

    if rebuilt is not None:
        other = json.loads((rebuilt / "manifest.json").read_text(encoding="utf-8"))
        same = other["content_sha256"] == manifest["content_sha256"]
        need(same, "a second build produced different data")
        a, b = ((d / "saved_answers.json").read_bytes() for d in (bundle, rebuilt))
        need(a == b, "a second build produced different saved answers")
    report = {
        "counts": counts, "units": units, "coverage": coverage, "problems": problems,
        "rebuilt_identically": None if rebuilt is None else not any("second" in p for p in problems),
        "megabytes": round(sum(f["bytes"] for f in manifest["files"].values()) / 1e6, 1),
    }  # fmt: skip
    return report, problems


def _field(passage: dict[str, Any], name: str) -> Any:
    return passage[name] if name in passage else passage["metadata"][name]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=Path("demo_data"))
    parser.add_argument("--rebuilt", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report, problems = check(args.bundle, args.rebuilt)
    text = json.dumps(report, indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
