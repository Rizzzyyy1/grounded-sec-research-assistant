"""Memory use of this process, for the private server log of the hosted demo.

Logs numbers only: never a question, an address or anything about a visitor. Free hosts stop an app
that uses too much memory without saying how much it used, so the log is the only measurement.
"""

from __future__ import annotations

import resource
import sys
import threading
from pathlib import Path

from finsight.core.logging import get_logger

log = get_logger("finsight.memory")
_STATUS = Path("/proc/self/status")
_LIMITS = (  # what the host allows this container, by version of Linux control groups
    Path("/sys/fs/cgroup/memory.max"),
    Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"),
)
_NO_LIMIT = 1 << 50  # control groups version 1 writes a huge number instead of "max"


def memory_mb(status: Path = _STATUS) -> dict[str, int]:
    """Current and highest memory of this process in MB. Only Linux reports the current value."""
    try:
        lines = dict(line.split(":", 1) for line in status.read_text().splitlines() if ":" in line)
        kilobytes = {name: int(lines[key].split()[0]) for name, key in
                     (("now_mb", "VmRSS"), ("peak_mb", "VmHWM"))}  # fmt: skip
        return {name: round(value * 1024 / 1e6) for name, value in kilobytes.items()}
    except (OSError, KeyError, ValueError):
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return {"peak_mb": round(peak * (1 if sys.platform == "darwin" else 1024) / 1e6)}


def limit_mb(files: tuple[Path, ...] = _LIMITS) -> int | None:
    """The host's memory limit in MB, or None when there is none or it cannot be read."""
    for path in files:
        try:
            limit = int(path.read_text())
        except (OSError, ValueError):  # missing, or the word "max"
            continue
        if limit < _NO_LIMIT:
            return round(limit / 1e6)
    return None


def log_memory(event: str) -> dict[str, int]:
    used = memory_mb()
    log.info("memory", at=event, limit_mb=limit_mb(), **used)
    return used


def watch_memory(
    *, every_s: float = 60.0, step_mb: int = 10, stop: threading.Event | None = None
) -> threading.Thread:
    """Log each time the peak has grown by ``step_mb``: visits show up, and the log stays short."""
    stopped = stop or threading.Event()

    def watch(peak: int) -> None:
        while not stopped.wait(every_s):
            if memory_mb()["peak_mb"] >= peak + step_mb:
                peak = log_memory("new peak")["peak_mb"]

    start = log_memory("ready")["peak_mb"]
    thread = threading.Thread(target=watch, args=(start,), name="memory", daemon=True)
    thread.start()
    return thread
