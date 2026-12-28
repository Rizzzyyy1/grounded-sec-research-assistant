"""Chart helpers: one consistent look, and axes that state their units.

Colours are a fixed order checked for colour-blind separation, and every line is also named in the
legend and in the table each page offers, so nothing depends on colour alone.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

CONFIG = {"displayModeBar": False}  # Plotly's tool buttons cover the legend
SERIES = ("#257de0", "#f47230", "#00b894", "#f2a600")
_INK, _MUTED, _GRID, _CHOSEN = "#1B2430", "#5B6675", "#E3E7EC", "#EDF2F8"


def _shade(fig: go.Figure, years: pd.Series, chosen: int | None) -> None:
    """A pale band behind the chosen year, so the chart follows the page's year menu."""
    shown = list(dict.fromkeys(years))
    if f"FY{chosen}" in shown:
        at = shown.index(f"FY{chosen}")
        fig.add_shape(type="rect", xref="x", yref="paper", x0=at - 0.5, x1=at + 0.5, y0=0, y1=1,
                      fillcolor=_CHOSEN, line_width=0, layer="below")  # fmt: skip


def _finish(
    fig: go.Figure, *, tickformat: str, hover: str, prefix: str = "", suffix: str = ""
) -> go.Figure:
    fig.update_layout(
        height=340, margin={"l": 0, "r": 0, "t": 10, "b": 0}, plot_bgcolor="white",
        paper_bgcolor="white", font={"color": _INK, "size": 13}, hovermode="x unified",
        legend={"orientation": "h", "y": 1.12, "x": 0, "title": None},
    )  # fmt: skip
    fig.update_xaxes(type="category", title=None, showgrid=False, tickfont={"color": _MUTED})
    fig.update_yaxes(
        title=None, gridcolor=_GRID, zerolinecolor=_MUTED, tickprefix=prefix, ticksuffix=suffix,
        tickformat=tickformat, tickfont={"color": _MUTED},
    )  # fmt: skip
    fig.update_traces(hovertemplate=hover)
    return fig


def money_bars(rows: list[dict[str, object]], *, chosen: int | None = None) -> go.Figure:
    """Grouped bars in USD billions. Rows: ``year``, ``series``, ``value`` (in dollars)."""
    df = pd.DataFrame(rows)
    df["billions"] = df["value"].astype(float) / 1e9
    df["year"] = "FY" + df["year"].astype(str)
    fig = px.bar(df, x="year", y="billions", color="series", barmode="group",
                 color_discrete_sequence=SERIES)  # fmt: skip
    fig.update_layout(bargap=0.35, bargroupgap=0.08)
    _shade(fig, df["year"], chosen)
    return _finish(fig, tickformat=",.0f", prefix="$", suffix="B", hover="$%{y:,.1f} billion")


def lines(rows: list[dict[str, object]], *, kind: str, chosen: int | None = None) -> go.Figure:
    """One line per series. ``kind`` is ``ratio`` (shown as %), ``multiple`` (x) or ``usd``."""
    df = pd.DataFrame(rows)
    df["value"] = df["value"].astype(float) / (1e9 if kind == "usd" else 1)
    df["year"] = "FY" + df["year"].astype(str)
    fig = px.line(df, x="year", y="value", color="series", markers=True,
                  color_discrete_sequence=SERIES)  # fmt: skip
    fig.update_traces(line={"width": 2}, marker={"size": 8})
    _shade(fig, df["year"], chosen)
    formats = {
        "ratio": {"tickformat": ".0%", "hover": "%{y:.1%}"},
        "multiple": {"tickformat": ".1f", "hover": "%{y:.2f}x"},
        "usd": {"tickformat": ",.0f", "hover": "$%{y:,.1f} billion", "prefix": "$", "suffix": "B"},
    }
    return _finish(fig, **formats[kind])
