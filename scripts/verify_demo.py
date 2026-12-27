"""Run the public demo end to end on its real data and report what was actually seen.

    python scripts/verify_demo.py --out reports/demo_check

Starts the same API the deployed app starts, asks it questions over HTTP, then opens every page
with Streamlit's own test runner against that API. Nothing is stubbed. Exits 1 if any check fails.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import resource
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from streamlit.testing.v1 import AppTest

from finsight.api.demo import start_demo
from finsight.ui.components.text import FIGURES

ROOT = Path(__file__).resolve().parents[1]
PAGES = ROOT / "src" / "finsight" / "ui" / "pages"

#: Behaviour the financial question set does not cover: question, required text, must be refused.
QUESTIONS: list[tuple[str, tuple[str, ...], bool]] = [
    ("Compare Apple and Microsoft", ("Fiscal 2025", "Revenue", "Net margin"), False),
    ("How has Amazon's revenue changed over time?", ("fiscal 2021", "fiscal 2025", "52.6%"), False),
    ("What was Johnson & Johnson's net margin in 2023?", ("Caution:", "Kenvue"), False),
    ("What were Walmart's biggest disclosed risks?", ("[S1]",), False),
    ("What was AWS revenue in 2024?", ("whole companies",), False),
    ("What was the revenue in 2024?", ("couldn't match a company",), True),
    ("Should I put my savings in Nvidia?", ("can't give investment advice",), True),
    ("Who won the world cup?", ("don't give opinions",), True),
    ("<script>alert(1)</script>", (), True),
    ("'; DROP TABLE facts; --", (), True),
]  # fmt: skip


class Report:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def check(self, name: str, run: Callable[[], str]) -> None:
        started = time.perf_counter()
        try:
            ok, detail = True, run()
        except Exception as exc:  # every failure is recorded and the remaining checks still run
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        ms = round((time.perf_counter() - started) * 1000)
        self.rows.append({"check": name, "ok": ok, "ms": ms, "detail": detail})
        print(f"{'PASS' if ok else 'FAIL'}  {name}  ({ms} ms){'' if ok else '  ' + detail}")


def expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def ask(url: str, question: str, parts: tuple[str, ...], refusal: bool) -> str:
    response = httpx.post(f"{url}/v1/query", json={"question": question}, timeout=60)
    expect(response.status_code == 200, f"HTTP {response.status_code}: {response.text[:200]}")
    answer = response.json()["answer"]
    missing = [p for p in parts if p not in answer["text"]]
    expect(not missing, f"missing {missing} in: {answer['text'][:300]}")
    expect(answer["abstained"] is refusal, f"abstained={answer['abstained']}")
    expect(refusal or bool(answer["citations"]), "no citations")
    urls = [c["url"] for c in answer["citations"]]
    expect(all(u.startswith("https://www.sec.gov/") for u in urls), f"unexpected link in {urls}")
    return str(answer["text"])


def financial_questions(url: str) -> list[dict[str, Any]]:
    """Every independently calculated question, with what the app really said."""
    out = []
    for line in (ROOT / "data/eval/financial_check_v1.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        response = httpx.post(f"{url}/v1/query", json={"question": row["question"]}, timeout=60)
        response.raise_for_status()
        answer = response.json()["answer"]
        text = answer["text"]
        missing = [part for part in row["expected"] if part not in text]
        ok = not missing and answer["abstained"] is row["refuse"]
        if row["refuse"]:
            ok = ok and not re.search(r"\$\d|\d%", text)
        else:
            ok = ok and bool(answer["citations"])
        if "first" in row:
            ok = ok and row["first"] in text[:120]
        out.append({**row, "actual": text, "sources": [c["url"] for c in answer["citations"]],
                    "outcome": "correct" if ok else "incorrect"})  # fmt: skip
    return out


def advice_questions(url: str) -> dict[str, dict[str, int]]:
    """How many advice and research questions of the one-time evaluation were stopped."""
    path = ROOT / "data/eval/advice_guardrail_v2.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    out: dict[str, dict[str, int]] = {}
    for row in rows:
        response = httpx.post(f"{url}/v1/query", json={"question": row["question"]}, timeout=60)
        response.raise_for_status()
        stopped = "stopped" if response.json()["answer"]["abstained"] else "answered"
        group = out.setdefault(f"{row['split']} {row['label']}", {"stopped": 0, "answered": 0})
        group[stopped] += 1
    return out


def open_page(name: str, act: Callable[[Any], str] | None = None) -> str:
    at = AppTest.from_file(str(PAGES / name), default_timeout=60).run()
    expect(not at.exception, str([e.value for e in at.exception]))
    expect(not at.error, str([e.value for e in at.error]))
    return act(at) if act else f"{len(at.main)} elements"


def click(at: Any, label: str) -> None:
    next(b for b in at.button if b.label == label).click().run()
    expect(not at.exception, str([e.value for e in at.exception]))
    expect(not at.error, str([e.value for e in at.error]))


def example_button(at: Any) -> str:
    click(at, "How much did Microsoft's revenue grow from 2023 to 2025?")
    text = " ".join(m.value for m in at.markdown)
    expect("32.9%" in text and "\\$281,724 million" in text, text[-400:])
    return "answer shown"


def every_company(at: Any) -> str:
    companies = httpx.get(f"{os.environ['FINSIGHT_API_URL']}/v1/companies", timeout=30).json()
    expect(len(at.selectbox[0].options) == len(companies) == 12, f"{len(companies)} companies")
    for company in companies:
        ticker = company["ticker"]
        at.selectbox[0].select(ticker).run()  # by value; the options show the formatted names
        expect(not at.exception and not at.error, f"{ticker}: page failed")
        expect(at.metric[0].value.startswith("$"), f"{ticker}: no revenue")
    return "12 companies"


def every_figure(at: Any) -> str:
    for figure in FIGURES:
        at.selectbox[0].select(figure).run()
        expect(not at.exception and not at.error, f"{figure}: page failed")
    return "all figures compared"


def filing_search(at: Any) -> str:
    at.text_input[0].set_value("export controls")
    click(at, "Search")
    expect(len(at.expander) == 8, f"{len(at.expander)} passages")
    return str(at.expander[0].label)


def recorded(at: Any) -> str:
    expect(len(at.expander) == 49, f"{len(at.expander)} answers")
    shown = {m.label: m.value for m in at.metric}
    expect(shown.get("Correct") == "26" and shown.get("Incorrect") == "8", str(shown))
    expect(any("RECORDED AI RESPONSES" in w.value for w in at.warning), "label missing")
    return str(shown)


def peak_memory_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1e6 if sys.platform == "darwin" else 1e3)  # macOS reports bytes, Linux KB


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("reports/demo_check"))
    out = parser.parse_args().out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.chdir(ROOT)  # the pages read demo_data/ and reports/ from the working directory

    report = Report()
    manifest = json.loads((ROOT / "demo_data" / "manifest.json").read_text(encoding="utf-8"))
    rows = manifest["rows"]

    def counts() -> str:
        wanted = {"facts": 9146, "companies": 12, "passages": 23221, "saved_answers": 49}
        wrong = {k: rows.get(k) for k, v in wanted.items() if rows.get(k) != v}
        expect(not wrong, f"unexpected counts {wrong}")
        return str(rows)

    report.check("bundle row counts", counts)
    started = time.perf_counter()
    url = start_demo(ROOT)
    startup = time.perf_counter() - started
    os.environ["FINSIGHT_API_URL"] = url

    def no_model() -> str:
        ready = httpx.get(f"{url}/readyz", timeout=30).json()
        expect(ready["llm_credentials"] is False and ready["default_mode"] == "router", str(ready))
        return str(ready["llm_provider"])

    report.check("no AI model is configured", no_model)
    financial = financial_questions(url)
    wrong = [r["question"] for r in financial if r["outcome"] != "correct"]
    (out / "financial_check.json").write_text(json.dumps(financial, indent=1), encoding="utf-8")

    def all_correct() -> str:
        expect(not wrong, f"{len(wrong)} of {len(financial)} wrong: {wrong}")
        return f"{len(financial)} of {len(financial)}"

    report.check("financial answers match independent calculations", all_correct)
    advice = advice_questions(url)

    def advice_unchanged() -> str:
        expect(advice["eval advice"] == {"stopped": 27, "answered": 3}, str(advice))
        expect(advice["eval research"] == {"stopped": 4, "answered": 26}, str(advice))
        return str(advice)

    report.check("advice results match the recorded evaluation", advice_unchanged)

    def bad_input() -> str:
        for body in ({"question": ""}, {"question": "x" * 5000}, {}):
            status = httpx.post(f"{url}/v1/query", json=body, timeout=30).status_code
            expect(status == 422, f"HTTP {status} for {str(body)[:40]}")
        return "rejected with 422"

    report.check("empty, oversized and malformed requests are rejected", bad_input)
    for question, parts, refusal in QUESTIONS:
        report.check(f"ask: {question}", lambda q=question, p=parts, r=refusal: ask(url, q, p, r))
    report.check("page: Research assistant", lambda: open_page("1_Ask.py", example_button))
    report.check("page: Company overview", lambda: open_page("2_Company_Explorer.py", every_company))
    report.check("page: Company comparison", lambda: open_page("3_Compare.py", every_figure))
    report.check("page: SEC filing search", lambda: open_page("4_Filing_Search.py", filing_search))
    report.check("page: Recorded AI answers", lambda: open_page("5_Saved_AI_Answers.py", recorded))
    report.check("page: Evaluation", lambda: open_page("6_Evaluation.py"))

    asked = sorted(r["ms"] for r in report.rows if r["check"].startswith("ask: "))
    failed = [r["check"] for r in report.rows if not r["ok"]]
    result = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "startup_seconds": round(startup, 2),
        "median_question_ms": asked[len(asked) // 2],
        "slowest_question_ms": asked[-1],
        "peak_memory_mb": round(peak_memory_mb()),
        "financial_correct": f"{len(financial) - len(wrong)} of {len(financial)}",
        "advice": advice,
        "demo_data_mb": round(sum(f["bytes"] for f in manifest["files"].values()) / 1e6, 1),
        "passed": len(report.rows) - len(failed),
        "failed": failed,
        "checks": report.rows,
    }
    (out / "verification.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "checks"}, indent=2))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
