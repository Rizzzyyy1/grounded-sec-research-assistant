"""Can the DuckDB that a clean installation gets open the published database?

    python scripts/check_database.py demo_data/facts.duckdb --requirements requirements.txt

A DuckDB file records the storage format it was written in, and an older DuckDB refuses a newer
format. This runs inside the clean installation, so it uses the very version that will serve the app.
"""

from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

import duckdb

# The format every DuckDB from 1.0 can read. FactStore asks for it by name (STORAGE_FORMAT).
PORTABLE = 64
TABLES = ("facts", "filings", "companies")


def storage_format(path: Path) -> int:
    """The format number in the file's own header: a checksum, "DUCK", then the number."""
    with path.open("rb") as f:
        header = f.read(20)
    if header[8:12] != b"DUCK":
        raise ValueError(f"{path.name} is not a DuckDB database")
    return int(struct.unpack("<Q", header[12:20])[0])


def pinned(requirements: Path) -> str | None:
    found = re.search(r"(?m)^duckdb==(\S+)", requirements.read_text(encoding="utf-8"))
    return found.group(1) if found else None


def problems(path: Path, requirements: Path | None) -> list[str]:
    out = []
    written = storage_format(path)
    if written != PORTABLE:
        out.append(f"{path.name} uses storage format {written}; the portable one is {PORTABLE}")
    if requirements is not None and pinned(requirements) != duckdb.__version__:
        out.append(
            f"DuckDB {duckdb.__version__} is installed; the release pins {pinned(requirements)}"
        )
    try:
        con = duckdb.connect(str(path), read_only=True)
    except duckdb.Error as exc:
        return [*out, f"DuckDB {duckdb.__version__} cannot open it: {exc}"]
    try:
        for table in TABLES:
            row = con.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608 - fixed names
            count = row[0] if row else 0
            print(f"{table}: {count:,} rows")
            if not count:
                out.append(f"{table} is empty")
    finally:
        con.close()
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--requirements", type=Path)
    args = parser.parse_args()
    print(f"DuckDB {duckdb.__version__}; storage format {storage_format(args.database)}")
    found = problems(args.database, args.requirements)
    for line in found:
        print("PROBLEM:", line)
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
