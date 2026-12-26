"""Chart helpers: one consistent look, and axes that state their units.

Colours are a fixed order checked for colour-blind separation, and every line is also named in the
legend and in the table each page offers, so nothing depends on colour alone.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

SERIES = ("#257de0", "#f47230", "#00b894", "#f2a600")
_INK, _MUTED, _GRID = "#1B2430", "#5B6675", "#E3E7EC"


def _finish(fig: go.Figure, *, tickformat: str, hover: str, prefix: str = "") -> go.Figure:
    fig.update_layout(
        height=340, margin={"l": 0, "r": 0, "t": 10, "b": 0}, plot_bgcolor="white",
        paper_bgcolor="white", font={"color": _INK, "size": 13}, hovermode="x unified",
        legend={"orientation": "h", "y": 1.12, "x": 0, "title": None},
    )  # fmt: skip
    fig.update_xaxes(type="category", title=None, showgrid=False, tickfont={"color": _MUTED})
    fig.update_yaxes(
        title=None, gridcolor=_GRID, zerolinecolor=_MUTED, tickprefix=prefix, tickformat=tickformat,
        tickfont={"color": _MUTED},
    )  # fmt: skip
    fig.update_traces(hovertemplate=hover)
    return fig


def money_bars(rows: list[dict[str, object]]) -> go.Figure:
    """Grouped bars in USD billions. Rows: ``year``, ``series``, ``value`` (in dollars)."""
    df = pd.DataFrame(rows)
    df["billions"] = df["value"].astype(float) / 1e9
    df["year"] = "FY" + df["year"].astype(str)
    fig = px.bar(df, x="year", y="billions", color="series", barmode="group",
                 color_discrete_sequence=SERIES)  # fmt: skip
    fig.update_layout(bargap=0.35, bargroupgap=0.08)
    return _finish(fig, tickformat=",.0f", prefix="$", hover="$%{y:,.1f} billion")


def lines(rows: list[dict[str, object]], *, kind: str) -> go.Figure:
    """One line per series. ``kind`` is ``ratio`` (shown as %), ``multiple`` (x) or ``usd``."""
    df = pd.DataFrame(rows)
    df["value"] = df["value"].astype(float) / (1e9 if kind == "usd" else 1)
    df["year"] = "FY" + df["year"].astype(str)
    fig = px.line(df, x="year", y="value", color="series", markers=True,
                  color_discrete_sequence=SERIES)  # fmt: skip
    fig.update_traces(line={"width": 2}, marker={"size": 8})
    formats = {
        "ratio": {"tickformat": ".0%", "hover": "%{y:.1%}"},
        "multiple": {"tickformat": ".1f", "hover": "%{y:.2f}x"},
        "usd": {"tickformat": ",.0f", "hover": "$%{y:,.1f} billion", "prefix": "$"},
    }
    return _finish(fig, **formats[kind])
