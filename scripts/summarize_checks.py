"""Turn one verification run into a readable summary and a shareable zip.

    python scripts/summarize_checks.py demo_check/runs/20261227-0800

Reads only what the run recorded, so anything that did not run is reported as not run. Paths and
user names are removed from every text file before it is packed.
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

PACKED = {".log", ".txt", ".json", ".md", ".png", ".patch"}


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def tests(path: Path) -> list[str]:
    """Counts per test folder. Unit tests use fakes for the network, models and embeddings."""
    if not path.is_file():
        return ["Not run."]
    counts: dict[str, dict[str, int]] = {}
    reasons: dict[str, int] = {}
    for case in ElementTree.parse(path).getroot().iter("testcase"):  # noqa: S314 - our own file
        kind = "integration" if "integration" in case.get("classname", "") else "unit"
        outcome = "passed"
        for tag in ("failure", "error", "skipped"):
            node = case.find(tag)
            if node is not None:
                outcome = {"failure": "failed", "error": "errors"}.get(tag, tag)
                if tag == "skipped":
                    reason = (node.get("message") or "no reason given").splitlines()[0][:120]
                    reasons[reason] = reasons.get(reason, 0) + 1
        row = counts.setdefault(kind, dict.fromkeys(("passed", "failed", "errors", "skipped"), 0))
        row[outcome] += 1
    lines = ["| Tests | Passed | Failed | Errors | Skipped |", "|---|---|---|---|---|"]
    lines += [
        f"| {k} | {' | '.join(str(n) for n in v.values())} |" for k, v in sorted(counts.items())
    ]
    lines += ["", *[f"* Skipped {n}: {reason}" for reason, n in sorted(reasons.items())]]
    return lines


def published_figures_ran(path: Path) -> bool:
    """These tests skip themselves when no data has been built, which must not pass for success."""
    if not path.is_file():
        return False
    cases = [
        case
        for case in ElementTree.parse(path).getroot().iter("testcase")  # noqa: S314 - our own file
        if "test_published_figures" in case.get("classname", "")
    ]
    return bool(cases) and all(case.find("skipped") is None for case in cases)


def chrome(browser: dict[str, Any] | None) -> list[str]:
    out = ["## Chrome", ""]
    if browser:
        out += ["| Step | Result | Seconds |", "|---|---|---|"]
        out += [f"| {c['check']} | {'pass' if c['ok'] else 'FAIL: ' + c['detail']} | {c['seconds']} |"
                for c in browser["checks"]]  # fmt: skip
        out += ["", *(f"* Visit {n}: {v['passed']} of {v['passed'] + len(v['failed'])} checks passed"
                      for n, v in enumerate(browser["visits"], start=1))]  # fmt: skip
        out += ["", f"Chrome {browser['chrome']}. Unexplained requests or errors: "
                f"{len(browser['unexplained'])}", ""]  # fmt: skip
        out += [f"* {line}" for line in browser["unexplained"]]
        known = {(f["status"] or f["reason"], f["type"], f["url"], f["explanation"])
                 for f in browser["failed_requests"] if f["explanation"]}  # fmt: skip
        if known:
            out += ["Failed requests with a known, harmless cause:", "",
                    "| Result | Type | Address | Why |", "|---|---|---|---|"]  # fmt: skip
            out += [f"| {' | '.join(str(x) for x in row)} |" for row in sorted(known, key=str)]
        out.append("")
    else:
        out += ["Not run.", ""]
    return out


def render(run: Path) -> str:
    results = (
        (run / "results.txt").read_text(encoding="utf-8") if (run / "results.txt").is_file() else ""
    )
    failed = [line for line in results.splitlines() if line.startswith(("FAIL", "STOPPED"))]
    missing = [line for line in results.splitlines() if line.startswith(("REVIEW", "NOT RUN"))]
    finished = "RUN COMPLETE" in results
    quick = (run / "mode.txt").is_file()
    evidence = ("tests.xml", "data.json", "verification.json", "browser.json")
    evidence = evidence[-1:] if quick else evidence
    absent = [name for name in evidence if not (run / name).is_file()]
    if not quick and not absent and not published_figures_ran(run / "tests.xml"):
        absent = ["the published-figure tests, which were skipped"]
    if finished and not failed and absent:
        verdict = f"FAILED: nothing was recorded for {', '.join(absent)}"
    elif failed or not finished:
        verdict = f"FAILED: {len(failed)} check(s) failed" + (
            "" if finished else "; the run stopped early"
        )
    elif missing:
        verdict = f"PASSED, with {len(missing)} item(s) to look at"
    else:
        verdict = "PASSED"
    if quick:
        verdict += ". Browser only: this is not a release check"
    out = [f"# FinSight verification: {verdict}", "", "```", results.strip(), "```", ""]
    out += ["## Test suite", "", *tests(run / "tests.xml"), ""]
    total = [x for x in _lines(run / "07_tests.log") if x.startswith("TOTAL")]
    out += [f"Coverage: {total[-1].split()[-1]}" if total else "Coverage: not measured", ""]
    left_out = [x for x in _lines(run / "07b_left_out.log") if "::" in x]
    out += [
        f"Left out because they need the network, a paid key or a large model: {len(left_out)}",
        "",
    ]

    data = load(run / "data.json")
    out += ["## Demo data", ""]
    if data:
        out += ["| Item | Value |", "|---|---|"]
        out += [f"| {k.replace('_', ' ')} | {v:,} |" for k, v in data["counts"].items()]
        out += [f"| size | {data['megabytes']} MB |",
                f"| second build identical | {data['rebuilt_identically']} |",
                f"| problems | {', '.join(data['problems']) or 'none'} |", ""]  # fmt: skip
    else:
        out += ["Not checked.", ""]
    app = load(run / "verification.json")
    out += ["## The app, from a clean copy", ""]
    if app:
        out += [f"* Python {app['python']} on {app['platform']}",
                f"* Checks: {app['passed']} passed, {len(app['failed'])} failed",
                *[f"  * failed: {name}" for name in app["failed"]],
                f"* Financial answers correct: {app['financial']}",
                f"* Question handling: {app['question_handling']}",
                f"* Keyword search: {app['search_quality']}",
                f"* Cold start {app['startup_seconds']} s; memory {app['memory_after_start_mb']} MB after "
                f"start, {app['peak_memory_mb']} MB at peak",
                f"* Data {app['demo_data_mb']} MB, of which search index {app['search_index_mb']} MB",
                "", "| Warm, one request at a time | Requests | P50 ms | P95 ms | Max ms |",
                "|---|---|---|---|---|"]  # fmt: skip
        out += [f"| {n} | {w['requests']} | {w['p50_ms']} | {w['p95_ms']} | {w['max_ms']} |"
                for n, w in app["benchmark"]["workloads"].items()]  # fmt: skip
        out += ["", f"Errors: {app['benchmark']['errors']} of {app['benchmark']['requests']}. No AI model "
                "runs in the demo, so none of this measures AI response time.", ""]  # fmt: skip
    else:
        out += ["Not run.", ""]
    out += chrome(load(run / "browser.json"))
    return "\n".join(out)


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []


def pack(run: Path) -> Path:
    """A zip without local paths or user names. The originals are left as they were."""
    target = run / f"finsight_verification_{run.name}.zip"
    home, user = str(Path.home()), getpass.getuser()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(p for p in run.rglob("*") if p.is_file() and p.suffix in PACKED):
            if "release" in path.relative_to(run).parts:
                continue
            name = f"{run.name}/{path.relative_to(run)}"
            if path.suffix == ".png":
                z.write(path, name)
            else:
                text = path.read_text(encoding="utf-8", errors="replace").replace(home, "~")
                z.writestr(name, text.replace(user, "user") if len(user) > 3 else text)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    run = parser.parse_args().run.resolve()
    text = render(run)
    (run / "SUMMARY.md").write_text(text, encoding="utf-8")
    print(text)
    print(f"Package: {pack(run)}")
    sys.exit(0 if text.startswith("# FinSight verification: PASSED") else 1)


if __name__ == "__main__":
    main()
