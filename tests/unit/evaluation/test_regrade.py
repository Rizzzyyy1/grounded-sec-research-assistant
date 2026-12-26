"""Re-grading a recorded run: references are recomputed and nothing recorded changes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from finsight.agent.tools import AgentContext
from finsight.evaluation.datasets import Expected, GoldExample, NumericExpectation
from finsight.evaluation.grading import Grade
from finsight.evaluation.regrade import Regraded, counts, regrade_run, render_comparison
from finsight.retrieval.query_analysis import QueryAnalyzer

pytestmark = pytest.mark.unit
GROWTH = "By what percentage did Apple's revenue grow from fiscal 2022 to fiscal 2024?"
ACTUAL = 1 / 0.85 - 1  # 17.65%, from the fixture


def rows_for(ctx: AgentContext, tmp_path: Path, text: str, value: float) -> list[Regraded]:
    example = GoldExample(
        id="t1", question=GROWTH, type="trend", split="dev", provenance="xbrl",
        expected=Expected(numeric=NumericExpectation(value=value, unit="ratio", rel_tol=0.03)),
    )  # fmt: skip
    answer = {"question": GROWTH, "text": text, "model": "m"}
    record = {"id": "t1", "question": GROWTH, "correct": True, "error": None, "answer": answer}
    path = tmp_path / "results.jsonl"
    path.write_text(json.dumps(record) + "\n")
    before = path.read_bytes()
    rows = regrade_run(tmp_path, {"t1": example}, ctx.facts, QueryAnalyzer(ctx.universe))
    assert path.read_bytes() == before
    return rows


def test_a_slightly_wrong_rate_loses_its_mark_and_the_report_says_why(
    ctx: AgentContext, tmp_path: Path
) -> None:
    rows = rows_for(ctx, tmp_path, "It grew by 17.4%.", ACTUAL)
    assert rows[0].original is True and rows[0].verdict.grade is Grade.INCORRECT
    assert rows[0].changed and counts(rows)["incorrect"] == 1
    report = render_comparison("run-1", "m", rows)
    assert "It grew by 17.4%." in report and "17.65%" in report
    assert "1 of 1 (100.0%)" in report and "0 of 1 (0.0%)" in report


def test_a_reference_the_facts_do_not_support_is_left_unverified(
    ctx: AgentContext, tmp_path: Path
) -> None:
    rows = rows_for(ctx, tmp_path, "It grew by 25.0%.", 0.25)
    assert rows[0].verdict.grade is Grade.UNVERIFIED


def test_a_reworded_question_is_an_error_not_a_guess(ctx: AgentContext, tmp_path: Path) -> None:
    (tmp_path / "results.jsonl").write_text(json.dumps({"id": "t1", "question": "other"}))
    example = GoldExample(
        id="t1", question=GROWTH, type="trend", split="dev", provenance="xbrl", expected=Expected()
    )  # fmt: skip
    with pytest.raises(ValueError, match="changed since this run"):
        regrade_run(tmp_path, {"t1": example}, ctx.facts, QueryAnalyzer(ctx.universe))
