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
    net = script.Network()
    if root_worked:
        net.worked |= {"/_stcore/health", "/_stcore/host-config"}
    net.failed.append({"url": url, "status": status, "type": "fetch", "page": ROOT, "reason": ""})
    net.messages.append({"text": "Failed to load resource", "url": url, "page": ROOT})
    failed, unexplained = net.report()
    assert (unexplained == []) is harmless
    assert failed[0]["message"] == "Failed to load resource"  # kept in the report either way


def test_a_script_error_is_never_explained_away(script: ModuleType) -> None:
    net = script.Network()
    net.messages.append({"text": "TypeError: x is undefined", "url": "", "page": ROOT})
    assert net.report()[1] == [f"TypeError: x is undefined ({ROOT})"]


# ------------------------------------------------------------------ waiting for a page to be drawn
def page_state(*charts: int, heading: str = "Company overview", **changes: Any) -> dict[str, Any]:
    """A page whose charts have drawn this many bars or points."""
    drawn = [{"stale": False, "visible": True, "marks": n} for n in charts]
    return {"headings": [heading], "charts": drawn, "placeholders": 0, **changes}


class SlowPage:
    """Shows the given states one after another, and then the last one for ever."""

    def __init__(self, *states: Any) -> None:
        self.states, self.waited = list(states), 0

    def evaluate(self, _script: str) -> Any:
        state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        if isinstance(state, Exception):
            raise state
        return state

    def wait_for_timeout(self, ms: int) -> None:
        self.waited += ms


def test_charts_that_arrive_late_are_waited_for(script: ModuleType) -> None:
    """The real sequence: the heading, then placeholders, then empty charts, then drawn ones.

    The check once counted at the first state and reported "0 charts on the page, not 2".
    """
    old = [{"stale": True, "visible": True, "marks": 15}]
    page = SlowPage(
        page_state(heading="Company comparison", charts=old),
        page_state(charts=old),
        page_state(placeholders=2),
        script.Error("the element was replaced"),
        page_state(0, 0),
        page_state(10, 0),
        page_state(10, 15),
    )
    script.Browser(page, Path()).charts(2, "Company overview")
    assert page.waited == 6 * script.STEP  # it stopped as soon as the charts were there


@pytest.mark.parametrize(
    ("state", "says"),
    [
        (page_state(), "0 charts on the page, not 2"),
        (page_state(placeholders=2), "2 placeholders are still waiting"),
        (page_state(10), "1 charts on the page, not 2"),
        (page_state(10, 0), "chart 2 is empty"),
        (page_state(10, 15, heading="Company comparison"), "not 'Company overview'"),
        (page_state(charts=[{"stale": True, "visible": True, "marks": 9}] * 2), "left over"),
        (page_state(charts=[{"stale": False, "visible": False, "marks": 0}] * 2), "no size"),
    ],
)
def test_charts_that_never_arrive_fail_and_say_why(
    script: ModuleType, state: dict[str, Any], says: str
) -> None:
    page = SlowPage(state)
    with pytest.raises(AssertionError, match=f"after 20 s: .*{says}"):
        script.Browser(page, Path()).charts(2, "Company overview")
    assert script.RENDER <= page.waited <= script.RENDER + script.STEP  # and it does give up


def test_one_bad_visit_is_not_hidden_by_good_ones(script: ModuleType) -> None:
    good, bad = {"passed": 38, "failed": []}, {"passed": 37, "failed": ["x"]}
    report = script.combine([good, bad, good])
    assert report["failed"] == ["x"] and [v["passed"] for v in report["visits"]] == [38, 37, 38]
