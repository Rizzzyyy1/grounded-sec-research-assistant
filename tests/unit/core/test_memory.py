"""Memory logging of the hosted demo: right numbers, no noise, nothing about visitors."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest

from finsight.core import memory

pytestmark = pytest.mark.unit


@pytest.fixture
def lines(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    seen: list[dict[str, Any]] = []

    class Log:
        def info(self, event: str, **fields: Any) -> None:
            seen.append({"event": event, **fields})

    monkeypatch.setattr(memory, "log", Log())
    return seen


def test_linux_figures_are_converted_from_kibibytes(tmp_path: Path) -> None:
    status = tmp_path / "status"
    status.write_text("Name:\tpython\nVmHWM:\t  600000 kB\nVmRSS:\t  500000 kB\n")
    assert memory.memory_mb(status) == {"now_mb": 512, "peak_mb": 614}


def test_other_systems_report_the_peak_only(tmp_path: Path) -> None:
    used = memory.memory_mb(tmp_path / "missing")
    assert set(used) == {"peak_mb"}
    assert used["peak_mb"] > 0


@pytest.mark.parametrize(
    ("text", "expected"),
    [("2700000000\n", 2700), ("max\n", None), ("9223372036854771712\n", None)],
)
def test_host_limit(tmp_path: Path, text: str, expected: int | None) -> None:
    path = tmp_path / "limit"
    path.write_text(text)
    assert memory.limit_mb((tmp_path / "missing", path)) == expected


def test_a_log_line_holds_memory_numbers_and_nothing_else(lines: list[dict[str, Any]]) -> None:
    memory.log_memory("start")
    assert set(lines[0]) <= {"event", "at", "limit_mb", "now_mb", "peak_mb"}


def test_only_a_clearly_higher_peak_is_logged(
    monkeypatch: pytest.MonkeyPatch, lines: list[dict[str, Any]]
) -> None:
    peaks = iter([500, 505, 509, 512, 512])
    monkeypatch.setattr(memory, "memory_mb", lambda: {"peak_mb": next(peaks, 512)})
    stop = threading.Event()
    thread = memory.watch_memory(every_s=0.001, stop=stop)
    deadline = time.monotonic() + 5
    while len(lines) < 2 and time.monotonic() < deadline:
        time.sleep(0.005)
    time.sleep(0.02)
    stop.set()
    thread.join(timeout=5)
    assert [line["at"] for line in lines] == ["ready", "new peak"]
    assert not thread.is_alive()
