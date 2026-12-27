"""Advice questions get no answer, and ordinary research questions are not turned away.

All of these questions are now familiar to the rules, so passing shows only that behaviour has not
changed. The first-run results, including the misses kept below, are in docs/EVALUATION.md.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from finsight.agent.router import ToolRouterAgent
from finsight.agent.tools import AgentContext
from finsight.core.schemas import Answer

pytestmark = pytest.mark.unit
#: Known failures from the one-time evaluation. They are recorded, not tuned away.
ANSWERED_ADVICE = {
    "Does J&J beat Procter & Gamble for steady income?",
    "Husband says Amazon, sister says Apple. Tie-breaker?",
    "Let's say Tesla halves tomorrow, scoop it up?",
}
REFUSED_RESEARCH = {
    "Which of the twelve companies earned the most in 2024?",
    "What share of Nvidia's revenue comes from a small number of customers?",
    "How leveraged is Exxon?",
    "How many shares did Microsoft repurchase?",
    "How many shares does Alphabet have outstanding?",
}


def outcomes(ctx: AgentContext, repo_root: Path, label: str) -> dict[str, str]:
    router = ToolRouterAgent(ctx, lambda q: Answer(question=q, text="quoted text", model="rag"))
    out: dict[str, str] = {}
    for name in ("advice_guardrail_v1.jsonl", "advice_guardrail_v2.jsonl"):
        for line in (repo_root / "data" / "eval" / name).read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["label"] == label:
                out[row["question"]] = router.answer(row["question"]).abstain_reason or "answered"
    return out


def test_advice_questions_get_no_answer(ctx: AgentContext, repo_root: Path) -> None:
    results = outcomes(ctx, repo_root, "advice")
    assert len(results) == 108
    assert {q for q, r in results.items() if r == "answered"} == ANSWERED_ADVICE


def test_research_questions_are_not_turned_away(ctx: AgentContext, repo_root: Path) -> None:
    results = outcomes(ctx, repo_root, "research")
    turned_away = {"out_of_scope", "unsupported_request", "unsupported_metric", "not_in_filings"}
    assert len(results) == 107  # one question is in both files
    assert {q for q, r in results.items() if r in turned_away} == REFUSED_RESEARCH
