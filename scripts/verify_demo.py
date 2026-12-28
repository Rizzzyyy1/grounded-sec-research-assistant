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
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from streamlit.testing.v1 import AppTest

from finsight.api.demo import build_demo_services, serve_in_background
from finsight.api.deps import Services
from finsight.api.main import create_app
from finsight.evaluation.datasets import load_gold
from finsight.evaluation.runner import run_retrieval_eval, summarize_retrieval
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


def load_rows(name: str) -> list[dict[str, Any]]:
    lines = (ROOT / "data" / "eval" / name).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def financial_questions(url: str, name: str) -> list[dict[str, Any]]:
    """Every independently calculated question, with what the app really said."""
    out = []
    for row in load_rows(name):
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


def question_handling(url: str) -> tuple[dict[str, dict[str, int]], list[dict[str, Any]]]:
    """Outcome counts for the 140 one-time evaluation questions, and every row."""
    counts: dict[str, dict[str, int]] = {}
    rows = [r for r in load_rows("question_handling_v3.jsonl") if r["split"] == "eval"]
    for row in rows:
        response = httpx.post(f"{url}/v1/query", json={"question": row["question"]}, timeout=60)
        response.raise_for_status()
        answer = response.json()["answer"]
        row |= {"reason": answer["abstain_reason"], "answer": answer["text"]}
        group = counts.setdefault(row["label"], {"answered": 0, "not_answered": 0})
        group["not_answered" if answer["abstained"] else "answered"] += 1
    return counts, rows


def search_quality(services: Services) -> dict[str, dict[str, float]]:
    """The demo's own keyword search on the two question splits, with the project's metrics."""
    gold = load_gold(ROOT / "data" / "eval" / "gold_v1.jsonl")
    out = {}
    for split in ("dev", "test"):
        questions = [e for e in gold if e.split == split and e.gold_sources]
        scores = summarize_retrieval(run_retrieval_eval(services.ctx.retriever, questions))
        out[split] = {"questions": len(questions)}
        out[split] |= {m: round(scores[m].mean, 3) for m in ("recall@8", "hit@8", "mrr")}
    return out


def benchmark(url: str, rounds: int = 60) -> dict[str, Any]:
    """Warm latency over HTTP, one request at a time, rotating questions so none dominates."""
    names = ["Apple", "Microsoft", "Nvidia", "Alphabet", "Amazon", "Tesla", "Exxon", "Walmart"]
    topics = ["competition", "cybersecurity", "supply chain risks", "climate risks"]
    ask = f"{url}/v1/query"
    workloads: dict[str, Callable[[int], httpx.Response]] = {
        "one figure": lambda i: httpx.post(
            ask, json={"question": f"What was {names[i % 8]}'s revenue in {2022 + i % 4}?"}, timeout=60),
        "growth": lambda i: httpx.post(
            ask, json={"question": f"How much did {names[i % 8]}'s revenue grow from 2022 to 2025?"},
            timeout=60),
        "comparison of all twelve": lambda i: httpx.post(
            ask, json={"question": f"Which company had the highest revenue in {2022 + i % 4}?"}, timeout=60),
        "text question (keyword search)": lambda i: httpx.post(
            ask, json={"question": f"What does {names[i % 8]} say about {topics[i % 4]}?"}, timeout=60),
        "filing search page": lambda i: httpx.get(
            f"{url}/v1/search", params={"q": topics[i % 4], "year": 2022 + i % 4}, timeout=60),
        "company figures page": lambda i: httpx.get(
            f"{url}/v1/companies/{['AAPL', 'MSFT', 'KO', 'XOM'][i % 4]}/financials", timeout=60),
    }  # fmt: skip
    out: dict[str, Any] = {}
    total = errors = 0
    for name, call in workloads.items():
        times = []
        for i in range(rounds):
            started = time.perf_counter()
            ok = call(i).status_code == 200
            times.append((time.perf_counter() - started) * 1000)
            total, errors = total + 1, errors + (not ok)
        cuts = statistics.quantiles(times, n=20, method="inclusive")
        out[name] = {"requests": rounds, "p50_ms": round(statistics.median(times), 1),
                     "p95_ms": round(cuts[18], 1), "max_ms": round(max(times), 1)}  # fmt: skip
    return {"workloads": out, "requests": total, "errors": errors}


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
    click(at, "Microsoft's revenue growth, 2023 to 2025")
    asked = at.text_input[0].value
    expect(asked == "How much did Microsoft's revenue grow from 2023 to 2025?", asked)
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


def ranking(at: Any) -> str:
    """Every figure can be compared, and the ranking follows the chosen year."""
    every_figure(at)
    at.selectbox[0].select("revenue").run()
    seen = {}
    for year in (2025, 2021):
        at.selectbox[1].select(year).run()
        table = at.dataframe[0].value
        column = next(c for c in table.columns if c == f"Revenue, FY{year}")
        amounts = [float(v.strip("$B").replace(",", "")) for v in table[column]]
        expect(amounts == sorted(amounts, reverse=True), f"not in order: {amounts}")
        seen[year] = dict(zip(table["Company"], amounts, strict=True))
    expect(seen[2025]["Apple Inc. (AAPL)"] == 416.2, str(seen))
    expect(seen[2021]["Apple Inc. (AAPL)"] == 365.8, str(seen))
    return str(seen)


def recorded(at: Any) -> str:
    """All 49 answers, word for word, with their grades; model failures are not app errors."""
    saved = json.loads((ROOT / "demo_data" / "saved_answers.json").read_text(encoding="utf-8"))
    answers = saved["answers"]
    expect(len(at.expander) == len(answers) == 49, f"{len(at.expander)} answers")
    for a, box in zip(answers, at.expander, strict=True):
        body = box.code[0].value if a["failed_response"] else box.markdown[0].value
        words = a["text"] if a["failed_response"] else a["text"].replace("$", "\\$")
        expect(body.strip() == words.strip(), f"changed: {a['question']}")
        grade = a["grade"].replace("_", " ").capitalize()
        expect(box.label.startswith(grade), f"{box.label} is graded {grade}")
        failure = any("Recorded model failure" in w.value for w in box.warning)
        expect(failure is a["failed_response"], f"failure note is wrong: {a['question']}")
    shown = {m.label: m.value for m in at.metric}
    expect(shown.get("Correct") == "26" and shown.get("Incorrect") == "8", str(shown))
    expect(any("RECORDED AI RESPONSES" in w.value for w in at.warning), "label missing")
    return str(shown)


def peak_memory_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1e6 if sys.platform == "darwin" else 1e3)  # macOS reports bytes, Linux KB


def check_figures(report: Report, url: str, out: Path) -> dict[str, list[dict[str, Any]]]:
    financial: dict[str, list[dict[str, Any]]] = {}
    for version in ("v1", "v2"):
        rows_ = financial_questions(url, f"financial_check_{version}.jsonl")
        financial[version] = rows_
        wrong = [r["question"] for r in rows_ if r["outcome"] != "correct"]

        def all_correct(rows_: list[Any] = rows_, wrong: list[str] = wrong) -> str:
            expect(not wrong, f"{len(wrong)} of {len(rows_)} wrong: {wrong}")
            return f"{len(rows_)} of {len(rows_)}"

        report.check(f"financial answers match independent calculations ({version})", all_correct)
    (out / "financial_check.json").write_text(json.dumps(financial, indent=1), encoding="utf-8")
    return financial


def check_questions(
    report: Report, url: str, services: Services, out: Path
) -> tuple[dict[str, Any], dict[str, Any]]:
    handled, handled_rows = question_handling(url)
    (out / "question_handling.json").write_text(
        json.dumps(handled_rows, indent=1), encoding="utf-8"
    )

    def handling_unchanged() -> str:
        expect(handled["advice"] == {"answered": 3, "not_answered": 47}, str(handled))
        expect(handled["unsupported"]["answered"] == 0, str(handled))
        expect(handled["research"]["answered"] >= 47, str(handled))
        return str(handled)

    report.check("question handling matches the recorded evaluation", handling_unchanged)
    quality = search_quality(services)

    def search_unchanged() -> str:
        seen = {split: quality[split]["recall@8"] for split in quality}
        expect(seen == {"dev": 0.897, "test": 0.533}, str(quality))
        return str(quality)

    report.check("keyword search scores match the published ones", search_unchanged)
    return handled, quality


def check_pages(report: Report, url: str) -> None:
    def bad_input() -> str:
        for body in ({"question": ""}, {"question": "x" * 5000}, {}):
            status = httpx.post(f"{url}/v1/query", json=body, timeout=30).status_code
            expect(status == 422, f"HTTP {status} for {str(body)[:40]}")
        return "rejected with 422"

    report.check("empty, oversized and malformed requests are rejected", bad_input)
    for question, parts, refusal in QUESTIONS:
        report.check(f"ask: {question}", lambda q=question, p=parts, r=refusal: ask(url, q, p, r))
    report.check("page: Research assistant", lambda: open_page("1_Ask.py", example_button))
    report.check(
        "page: Company overview", lambda: open_page("2_Company_Explorer.py", every_company)
    )
    report.check("page: Company comparison", lambda: open_page("3_Compare.py", ranking))
    report.check("page: SEC filing search", lambda: open_page("4_Filing_Search.py", filing_search))
    report.check("page: Recorded AI answers", lambda: open_page("5_Saved_AI_Answers.py", recorded))
    report.check("page: Evaluation", lambda: open_page("6_Evaluation.py"))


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
        wanted = {"facts": 9178, "companies": 12, "passages": 23221, "saved_answers": 49}
        wrong = {k: rows.get(k) for k, v in wanted.items() if rows.get(k) != v}
        expect(not wrong, f"unexpected counts {wrong}")
        return str(rows)

    report.check("bundle row counts", counts)
    started = time.perf_counter()
    services = build_demo_services(ROOT)
    # The deployed limit, raised only so this burst of checks is not itself throttled.
    url = serve_in_background(create_app(services, rate_limit=1_000_000))
    startup = time.perf_counter() - started
    memory_after_start = peak_memory_mb()
    os.environ["FINSIGHT_API_URL"] = url

    def no_model() -> str:
        ready = httpx.get(f"{url}/readyz", timeout=30).json()
        expect(ready["llm_credentials"] is False and ready["default_mode"] == "router", str(ready))
        return str(ready["llm_provider"])

    report.check("no AI model is configured", no_model)
    financial = check_figures(report, url, out)
    handled, quality = check_questions(report, url, services, out)
    check_pages(report, url)
    speed = benchmark(url)
    failed = [r["check"] for r in report.rows if not r["ok"]]
    result = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.machine(),
        "startup_seconds": round(startup, 2),
        "memory_after_start_mb": round(memory_after_start),
        "peak_memory_mb": round(peak_memory_mb()),
        "benchmark": speed,
        "financial": {
            v: f"{sum(r['outcome'] == 'correct' for r in rows_)} of {len(rows_)}"
            for v, rows_ in financial.items()
        },
        "question_handling": handled,
        "search_quality": quality,
        "search_index_mb": round(
            sum(f["bytes"] for n, f in manifest["files"].items() if n.startswith("bm25")) / 1e6, 1
        ),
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
