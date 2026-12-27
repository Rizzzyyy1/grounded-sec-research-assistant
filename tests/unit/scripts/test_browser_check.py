"""The browser check itself: a wrong chart or an unexplained failed request must not pass."""

from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

pytestmark = pytest.mark.unit
WANT = {"Revenue": {"FY2023": 85.159, "FY2024": 88.821}, "Net income": {"FY2023": 35.2, "FY2024": 14.1}}  # fmt: skip


@pytest.fixture
def script(repo_root: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    path = repo_root / "scripts" / "browser_check.py"
    spec = importlib.util.spec_from_file_location("browser_check", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "browser_check", module)
    spec.loader.exec_module(module)
    return module


def drawn(**changes: Any) -> dict[str, Any]:
    chart = {
        "series": [{"name": n, "x": list(s), "y": list(s.values())} for n, s in WANT.items()],
        "marks": 4, "legend": ["Revenue", "Net income"], "years": ["FY2023", "FY2024"],
        "scale": ["$0B", "$50B"], "shaded": [1], "left": 10, "right": 380, "width": 390,
    }  # fmt: skip
    return {**copy.deepcopy(chart), **changes}


def test_a_right_chart_passes(script: ModuleType) -> None:
    assert script.chart_problems(drawn(), WANT, "FY2024", money=True) == []


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"series": [{"name": "Revenue", "x": ["FY2023"], "y": [1.0]}]}, "not ['Revenue', 'Net"),
        ({"series": [{"name": n, "x": list(s), "y": [85.0, 88.0]} for n, s in WANT.items()]}, "database"),
        ({"marks": 3}, "3 visible bars or points for 4 figures"),
        ({"legend": ["Revenue"]}, "legend"),
        ({"years": ["FY2023"]}, "years"),
        ({"scale": ["0", "50"]}, "no clear unit"),
        ({"shaded": [0]}, "not the shaded year"),
        ({"right": 500}, "off the screen"),
    ],
)  # fmt: skip
def test_each_fault_is_reported(script: ModuleType, changes: dict[str, Any], says: str) -> None:
    problems = script.chart_problems(drawn(**changes), WANT, "FY2024", money=True)
    assert any(says in p for p in problems), problems


class NoPage:
    url = "http://localhost:8599/Compare"

    def on(self, *_: Any) -> None: ...


ROOT = "http://localhost:8599"


@pytest.mark.parametrize(
    ("url", "status", "root_worked", "harmless"),
    [
        (f"{ROOT}/Compare/_stcore/health", 404, True, True),
        (f"{ROOT}/Compare/_stcore/host-config", 404, True, True),
        (f"{ROOT}/Compare/_stcore/health", 404, False, False),  # the server never answered
        (f"{ROOT}/Compare/_stcore/health", 500, True, False),
        (f"{ROOT}/_stcore/health", 404, True, False),
        (f"{ROOT}/static/js/PlotlyChart.js", 404, True, False),
    ],
)
def test_only_the_known_404_is_explained(
    script: ModuleType, url: str, status: int, root_worked: bool, harmless: bool
) -> None:
    net = script.Network(NoPage())
    if root_worked:
        net.worked |= {"/_stcore/health", "/_stcore/host-config"}
    net.failed.append({"url": url, "status": status, "type": "fetch", "page": ROOT, "reason": ""})
    net.messages.append({"text": "Failed to load resource", "url": url, "page": ROOT})
    failed, unexplained = net.report()
    assert (unexplained == []) is harmless
    assert failed[0]["message"] == "Failed to load resource"  # kept in the report either way


def test_a_script_error_is_never_explained_away(script: ModuleType) -> None:
    net = script.Network(NoPage())
    net.messages.append({"text": "TypeError: x is undefined", "url": "", "page": ROOT})
    assert net.report()[1] == [f"TypeError: x is undefined ({ROOT})"]
