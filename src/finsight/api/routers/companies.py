"""Universe, financial statements, ratio and growth series, filing search and passage lookup."""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from finsight.agent.tools import ToolError, available_years, dispatch
from finsight.analytics.ratios import RATIOS, RatioError, compute_ratio, format_value
from finsight.api.deps import Services, get_services
from finsight.api.schemas import (
    CompanyOut,
    FinancialsResponse,
    GrowthOut,
    MetricPoint,
    PassageOut,
    RatioPoint,
    RatioSeries,
    RatiosResponse,
    SearchResponse,
)
from finsight.core.filters import RetrievalFilters
from finsight.core.schemas import Chunk, FiscalPeriod
from finsight.ingestion.xbrl.concepts import CANONICAL_METRICS

router = APIRouter(prefix="/v1", tags=["companies"])
ServicesDep = Annotated[Services, Depends(get_services)]


def _company(services: Services, ticker: str) -> str:
    try:
        return services.ctx.universe.company(ticker).ticker
    except KeyError:
        raise HTTPException(404, f"{ticker.upper()} is not in the covered universe") from None


def _known_years(services: Services, ticker: str) -> list[int]:
    """Covered years plus any newer annual results the fact store already holds."""
    covered = set(services.ctx.universe.fiscal_years)
    return sorted(covered | set(available_years(services.ctx, ticker, "revenue")))


def _years(spec: str | None, default: list[int]) -> list[int]:
    if not spec:
        return default
    try:
        if "-" in spec:
            lo, hi = (int(x) for x in spec.split("-", 1))
            return list(range(lo, hi + 1))
        return [int(x) for x in spec.split(",")]
    except ValueError:
        raise HTTPException(422, "years must look like '2021-2025' or '2022,2024'") from None


@router.get("/companies", response_model=list[CompanyOut], summary="Covered companies")
def companies(services: ServicesDep) -> list[CompanyOut]:
    out = []
    for c in services.ctx.universe.companies:
        years = available_years(services.ctx, c.ticker, "revenue")
        with services.ctx.db_lock:
            last = services.ctx.facts.get_fact(c.ticker, "revenue", years[-1]) if years else None
        out.append(
            CompanyOut(ticker=c.ticker, name=c.name, sector=c.sector, known_gaps=c.known_gaps,
                       caution=c.caution, caution_years=c.caution_years,
                       fiscal_year_end=c.fiscal_year_end, fiscal_years=years,
                       latest_year_ended=last.end.isoformat() if last else None)
        )  # fmt: skip
    return out


@router.get("/companies/{ticker}/financials", response_model=FinancialsResponse,
            summary="Reported XBRL series for one or more metrics")  # fmt: skip
def financials(
    ticker: str,
    services: ServicesDep,
    metrics: Annotated[
        str, Query(description="Comma-separated canonical metrics")
    ] = "revenue,net_income",
    years: Annotated[str | None, Query(description="'2021-2025' or '2022,2024'")] = None,
    period: FiscalPeriod = FiscalPeriod.FY,
) -> FinancialsResponse:
    t = _company(services, ticker)
    wanted = _years(years, _known_years(services, t))
    out: dict[str, list[MetricPoint]] = {}
    for metric in (m.strip() for m in metrics.split(",") if m.strip()):
        if metric not in CANONICAL_METRICS:
            raise HTTPException(422, f"unknown metric {metric!r}")
        with services.ctx.db_lock:
            df = services.ctx.facts.get_metric(t, metric, period=period, years=wanted)
            urls = {a: services.ctx.facts.filing_url(a) for a in df["accession"].unique()}
        out[metric] = [
            MetricPoint(fiscal_year=int(r.fiscal_year), fiscal_period=r.fiscal_period, value=float(r.value),
                        unit=r.unit, period_end=str(r.end_date)[:10], xbrl_tag=r.tag, derived=bool(r.derived),
                        source_url=urls[r.accession])
            for r in df.itertuples()
        ]  # fmt: skip
    return FinancialsResponse(ticker=t, metrics=out)


@router.get("/companies/{ticker}/ratios", response_model=RatiosResponse,
            summary="Computed ratio series with formulas")  # fmt: skip
def ratios(
    ticker: str,
    services: ServicesDep,
    names: Annotated[
        str, Query(description="Comma-separated ratio names")
    ] = "gross_margin,operating_margin,net_margin,roe",
    years: Annotated[str | None, Query()] = None,
) -> RatiosResponse:
    t = _company(services, ticker)
    wanted = _years(years, _known_years(services, t))
    out: dict[str, RatioSeries] = {}
    for name in (n.strip() for n in names.split(",") if n.strip()):
        spec = RATIOS.get(name)
        if spec is None:
            raise HTTPException(422, f"unknown ratio {name!r}")
        points: list[RatioPoint] = []
        skipped: dict[int, str] = {}
        for year in wanted:
            try:
                with services.ctx.db_lock:
                    cur = {m: services.ctx.facts.get_fact(t, m, year) for m in spec.inputs}
                    prior = {
                        m: services.ctx.facts.get_fact(t, m, year - 1) for m in spec.prior_inputs
                    }
                absent = [
                    m
                    for m, f in {
                        **cur,
                        **{f"{k} (prior year)": v for k, v in prior.items()},
                    }.items()
                    if f is None
                ]
                if absent:
                    raise RatioError(f"missing {', '.join(absent)}")
                value = compute_ratio(name, {m: f.value for m, f in cur.items() if f},
                                      {m: f.value for m, f in prior.items() if f})  # fmt: skip
                points.append(
                    RatioPoint(
                        fiscal_year=year,
                        value=value,
                        formatted=format_value(value, spec.kind, "million"),
                    )
                )
            except RatioError as exc:
                skipped[year] = str(exc)
        out[name] = RatioSeries(
            label=spec.label, formula=spec.formula, points=points, skipped=skipped
        )
    return RatiosResponse(ticker=t, ratios=out)


@router.get("/companies/{ticker}/growth", response_model=GrowthOut,
            summary="Change in a metric or ratio between two fiscal years")  # fmt: skip
def growth(
    ticker: str,
    services: ServicesDep,
    metric: Annotated[str, Query(description="A canonical metric or ratio name")],
    start: Annotated[int, Query(description="First fiscal year")],
    end: Annotated[int, Query(description="Last fiscal year")],
) -> GrowthOut:
    t = _company(services, ticker)
    if metric not in CANONICAL_METRICS and metric not in RATIOS:
        raise HTTPException(422, f"unknown metric {metric!r}")
    try:
        out = dispatch(services.ctx, "compute_growth",
                       {"ticker": t, "metric": metric, "start_year": start, "end_year": end})  # fmt: skip
    except ToolError as exc:
        raise HTTPException(422, str(exc)) from exc
    p = json.loads(out.text)
    return GrowthOut(
        ticker=t, metric=metric, label=p["label"], start_year=start, end_year=end,
        start=p["start"]["formatted"], end=p["end"]["formatted"],
        absolute_change=p.get("absolute_change"), total_growth=p.get("total_growth"),
        annual_growth=p.get("annual_growth"), change_in_points=p.get("change_in_points"),
        unavailable=p.get("growth_unavailable"),
    )  # fmt: skip


@router.get("/search", response_model=SearchResponse, summary="Search the text of the filings")
def search(
    services: ServicesDep,
    q: Annotated[str, Query(min_length=3, max_length=300, description="Words to look for")],
    ticker: Annotated[str | None, Query()] = None,
    year: Annotated[int | None, Query(description="Fiscal year of the filing")] = None,
    k: Annotated[int, Query(ge=1, le=12)] = 8,
) -> SearchResponse:
    filters = RetrievalFilters(
        tickers=(_company(services, ticker),) if ticker else (),
        fiscal_years=(year,) if year else (),
    )
    with services.ctx.search_lock:
        result = services.ctx.retriever.retrieve(q, k=k, filters=filters, auto_filters=False)
    return SearchResponse(query=q, passages=[_passage(r.chunk) for r in result.chunks])


@router.get(
    "/passages/{chunk_id}",
    response_model=PassageOut,
    summary="The source passage behind a citation",
)
def passage(chunk_id: str, services: ServicesDep) -> PassageOut:
    chunk = services.ctx.retriever.catalogue.get(chunk_id)
    if chunk is None:
        raise HTTPException(404, "unknown passage id")
    return _passage(chunk)


def _passage(chunk: Chunk) -> PassageOut:
    m = chunk.metadata
    return PassageOut(chunk_id=chunk.id, ticker=m.ticker, form=m.form.value, fiscal_year=m.fiscal_year,
                      item=m.item, item_title=m.item_title, source_url=m.source_url, text=chunk.text)  # fmt: skip
