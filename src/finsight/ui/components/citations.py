"""Citation rendering."""

from __future__ import annotations

from typing import Any

import streamlit as st

from finsight.ui.components.text import plain_dollars


def source_label(c: dict[str, Any]) -> str:
    where = f"[{c['source_id']}] {c['ticker']} "
    if c["kind"] == "fact":
        return f"{where}FY{c['fiscal_year']} - {c['metric'].replace('_', ' ')} (XBRL)"
    return f"{where}{c['form']} FY{c['fiscal_year']} - Item {c['item']}"


def show_sources(citations: list[dict[str, Any]]) -> None:
    if not citations:
        return
    st.markdown("#### SEC sources")
    for c in citations:
        with st.expander(source_label(c)):
            st.markdown(plain_dollars(c["quote"]))
            st.markdown(f"[Open the filing on sec.gov]({c['url']})")
