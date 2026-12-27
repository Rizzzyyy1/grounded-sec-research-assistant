"""The published database must open in the DuckDB version that the release installs."""

from __future__ import annotations

import importlib.util
import struct
import tomllib
from pathlib import Path
from types import ModuleType

import duckdb
import pytest
from packaging.requirements import Requirement

from finsight.ingestion.xbrl.store import FactStore

pytestmark = pytest.mark.unit


@pytest.fixture
def script(repo_root: Path) -> ModuleType:
    path = repo_root / "scripts" / "check_database.py"
    spec = importlib.util.spec_from_file_location("check_database", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _header(path: Path, version: int) -> Path:
    path.write_bytes(b"\0" * 8 + b"DUCK" + struct.pack("<Q", version) + b"\0" * 4096)
    return path


def test_a_store_is_written_in_the_portable_format(script: ModuleType, tmp_path: Path) -> None:
    """Whatever DuckDB runs this. DuckDB 2 writes a format that 1.x refuses unless told not to."""
    with FactStore(tmp_path / "facts.duckdb") as store:
        store.upsert_company(
            "AAPL", cik="0000320193", name="Apple Inc.", sector="Tech", fiscal_year_end="09-30"
        )
    assert script.storage_format(tmp_path / "facts.duckdb") == script.PORTABLE
    with FactStore(tmp_path / "facts.duckdb") as store:  # and it opens again with that setting
        assert store.count("companies") == 1


def test_a_newer_format_is_reported(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first full verification failed here: format 999, written by DuckDB 2."""

    def refuse(*_: object, **__: object) -> None:
        raise duckdb.Error("Trying to read a database file with version number 999")

    monkeypatch.setattr(duckdb, "connect", refuse)
    found = script.problems(_header(tmp_path / "new.duckdb", 999), None)
    assert "storage format 999" in found[0] and "cannot open it" in found[1]


def test_another_kind_of_file_is_refused(script: ModuleType, tmp_path: Path) -> None:
    (tmp_path / "x.duckdb").write_bytes(b"SQLite format 3\0" + b"\0" * 100)
    with pytest.raises(ValueError, match="not a DuckDB database"):
        script.storage_format(tmp_path / "x.duckdb")


def test_the_versions_the_release_pins_are_ones_development_allows(repo_root: Path) -> None:
    """Building with one major version and publishing with another is how the format drifted."""
    project = tomllib.loads((repo_root / "pyproject.toml").read_text())["project"]
    allowed = [
        Requirement(text)
        for extra in ("data", "ml", "api", "ui")
        for text in [*project["dependencies"], *project["optional-dependencies"][extra]]
    ]
    for line in (repo_root / "requirements.txt").read_text().splitlines():
        name, _, version = line.partition("==")
        for need in allowed:
            if version and need.name == name:
                assert need.specifier.contains(version), f"{line} is outside {need}"
    limits = [str(need.specifier) for need in allowed if need.name == "duckdb"]
    assert limits and all("<2" in limit for limit in limits)


def test_one_ruff_version_everywhere(repo_root: Path) -> None:
    """Ruff's formatting changes between versions, so a loose pin makes the check depend on luck."""
    project = tomllib.loads((repo_root / "pyproject.toml").read_text())["project"]
    pin = next(d for d in project["optional-dependencies"]["dev"] if d.startswith("ruff"))
    assert pin.startswith("ruff==")
    hooks = (repo_root / ".pre-commit-config.yaml").read_text()
    assert f"rev: v{pin.removeprefix('ruff==')}" in hooks
