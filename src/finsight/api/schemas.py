"""API request/response models (kept separate from the domain models on purpose).

Domain objects (``Answer``, ``Citation``) are reused where the shape is genuinely the same; the
wrappers add what only an HTTP client needs: validation limits, the not-advice disclaimer and
stable envelope fields.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from finsight.core.schemas import Answer

DISCLAIMER = (
    "FinSight provides information drawn from public SEC filings, not investment advice. "
    "Verify figures against the cited source."
)
Mode = Literal["auto", "router", "rag", "agent"]


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(
        min_length=3, max_length=2000, examples=["What was Apple's revenue in fiscal 2024?"]
    )
    mode: Mode = Field(
        default="auto",
        description="auto = the tool-using agent when an LLM is configured (see /readyz "
        "llm_provider - Claude or, free and local, Ollama), otherwise the deterministic tool "
        "router; router = XBRL tools, no LLM; rag = single-shot retrieval; agent = tools + "
        "whichever LLM `finsight serve` was started with.",
    )


class QueryResponse(_Out):
    answer: Answer
    mode: str
    disclaimer: str = DISCLAIMER


class CompanyOut(_Out):
    ticker: str
    name: str
    sector: str
    fiscal_year_end: str
    known_gaps: dict[str, str]
    caution: str | None = None
    caution_years: tuple[int, ...] = ()
    #: Annual figures in this dataset; newer filings may exist.
    fiscal_years: list[int]
    latest_year_ended: str | None


class MetricPoint(_Out):
    fiscal_year: int
    fiscal_period: str
    value: float
    unit: str
    period_end: str
    xbrl_tag: str
    derived: bool
    source_url: str | None = Field(description="The SEC filing, or null if it is not catalogued")


class FinancialsResponse(_Out):
    ticker: str
    metrics: dict[str, list[MetricPoint]]


class RatioPoint(_Out):
    fiscal_year: int
    value: float
    formatted: str


class RatioSeries(_Out):
    label: str
    formula: str
    points: list[RatioPoint]
    skipped: dict[int, str] = Field(
        default_factory=dict, description="fiscal year -> why it could not be computed"
    )


class RatiosResponse(_Out):
    ticker: str
    ratios: dict[str, RatioSeries]


class GrowthOut(_Out):
    """Output of the ``compute_growth`` tool: every figure is calculated there, already rounded."""

    ticker: str
    metric: str
    label: str
    start_year: int
    end_year: int
    start: str
    end: str
    absolute_change: str | None = None
    total_growth: str | None = Field(default=None, description="Cumulative over the whole period")
    annual_growth: str | None = Field(default=None, description="Compound annual rate")
    change_in_points: str | None = None
    unavailable: str | None = Field(default=None, description="Why no percentage is given")


class PassageOut(_Out):
    chunk_id: str
    ticker: str
    form: str
    fiscal_year: int
    item: str
    item_title: str
    source_url: str
    text: str


class SearchResponse(_Out):
    query: str
    passages: list[PassageOut]


class HealthOut(_Out):
    status: Literal["ok"] = "ok"
    version: str


class ReadyOut(_Out):
    status: Literal["ready", "degraded"]
    index_chunks: int
    embedding_model: str
    companies_with_facts: int
    llm_credentials: bool
    #: Which LLM is actually serving `mode=agent` ("claude", "ollama (<model>)"), or "none: <why>"
    #: when none is - see `Settings.llm_provider` / `finsight serve --llm`.
    llm_provider: str
    default_mode: str


class ErrorOut(_Out):
    error: str
    detail: str
    request_id: str | None = None
