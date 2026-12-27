"""The verification summary must never call a run passed when evidence is missing."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.unit
CASE = '<testcase classname="tests.integration.test_published_figures" name="t">{}</testcase>'


@pytest.fixture
def script(repo_root: Path) -> ModuleType:
    path = repo_root / "scripts" / "summarize_checks.py"
    spec = importlib.util.spec_from_file_location("summarize_checks", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_skipped_published_figures_do_not_count_as_checked(
    script: ModuleType, tmp_path: Path
) -> None:
    report = tmp_path / "tests.xml"
    assert not script.published_figures_ran(report)
    report.write_text(f"<testsuite>{CASE.format('')}</testsuite>")
    assert script.published_figures_ran(report)
    skipped = CASE.format('<skipped message="no data"/>')
    report.write_text(f"<testsuite>{skipped}</testsuite>")
    assert not script.published_figures_ran(report)


def test_a_run_without_evidence_is_a_failure(script: ModuleType, tmp_path: Path) -> None:
    (tmp_path / "results.txt").write_text("PASS      Lint\nRUN COMPLETE\n")
    assert "FAILED: nothing was recorded for tests.xml" in script.render(tmp_path)
