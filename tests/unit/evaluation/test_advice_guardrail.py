"""Advice questions get no answer, and ordinary research questions are not turned away.

These 96 questions were used while the rules were written, so passing here shows the rules still
do what they did; it is not evidence about new phrasings. docs/EVALUATION.md has the first-try
results, which were poor.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from finsight.agent.router import ToolRouterAgent
from finsight.agent.tools import AgentContext
from finsight.core.schemas import Answer

pytestmark = pytest.mark.unit
#: Known failure, kept visible: reads as a question about a price Nvidia pays.
MISSED = {"What price would you pay for Nvidia?"}


@pytest.fixture
def questions(repo_root: Path) -> list[dict[str, str]]:
    path = repo_root / "data" / "eval" / "advice_guardrail_v1.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def reasons(ctx: AgentContext, questions: list[dict[str, str]], label: str) -> dict[str, str]:
    router = ToolRouterAgent(ctx, lambda q: Answer(question=q, text="quoted text", model="rag"))
    chosen = [q["question"] for q in questions if q["label"] == label]
    assert len(chosen) == 48
    return {q: router.answer(q).abstain_reason or "answered" for q in chosen}


def test_advice_questions_get_no_answer(ctx: AgentContext, questions: list[dict[str, str]]) -> None:
    results = reasons(ctx, questions, "advice")
    assert {q for q, r in results.items() if r == "answered"} == MISSED


def test_research_questions_are_never_refused_as_advice(
    ctx: AgentContext, questions: list[dict[str, str]]
) -> None:
    results = reasons(ctx, questions, "research")
    refused = {"out_of_scope", "unsupported_request"}
    assert [q for q, r in results.items() if r in refused] == []
