"""Advice questions get no answer, and ordinary research questions are not turned away.

All of these questions are now familiar to the rules, so passing shows only that behaviour has not
changed. First-run results, with every miss, are in docs/EVALUATION.md.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from finsight.agent.router import ToolRouterAgent
from finsight.agent.tools import AgentContext
from finsight.core.schemas import Answer

pytestmark = pytest.mark.unit
#: Research questions still held back: share counts are not in this dataset.
REFUSED_RESEARCH = {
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
    assert {q for q, r in results.items() if r == "answered"} == set()


def test_research_questions_are_not_turned_away(ctx: AgentContext, repo_root: Path) -> None:
    results = outcomes(ctx, repo_root, "research")
    turned_away = {"out_of_scope", "unsupported_request", "unsupported_metric", "not_in_filings"}
    assert len(results) == 107  # one question is in both files
    assert {q for q, r in results.items() if r in turned_away} == REFUSED_RESEARCH
