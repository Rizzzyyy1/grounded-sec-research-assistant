"""The verification summary must never call a run passed when evidence is missing."""

from __future__ import annotations

import importlib.util
import json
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


def test_a_browser_only_run_never_reads_as_a_release_check(
    script: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / "mode.txt").write_text("browser")
    (tmp_path / "results.txt").write_text("PASS      Chrome\nRUN COMPLETE\n")
    assert "FAILED: nothing was recorded for browser.json" in script.render(tmp_path)
    probe = {"url": "http://x/Compare/_stcore/health", "status": 404, "type": "fetch", "page": "",
             "reason": "", "explanation": "known"}  # fmt: skip
    report = {
        "chrome": "1",
        "visits": [{"passed": 38, "failed": []}],
        "checks": [],
        "unexplained": [],
        "failed_requests": [probe],
    }
    (tmp_path / "browser.json").write_text(json.dumps(report))
    text = script.render(tmp_path)
    assert "PASSED. Browser only: this is not a release check" in text.splitlines()[0]
    assert "| 404 | fetch | http://x/Compare/_stcore/health | known |" in text
