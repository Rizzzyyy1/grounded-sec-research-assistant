"""Saved SEC responses: read back exactly, and never fetched or guessed when absent."""

from __future__ import annotations

from pathlib import Path

import pytest

from finsight.core.exceptions import IngestionError
from finsight.ingestion.edgar.cache import ResponseCache
from finsight.ingestion.edgar.client import company_facts_url, submissions_page_url, submissions_url
from finsight.ingestion.edgar.saved import SavedSec

pytestmark = pytest.mark.unit
CIK = "0000320193"


def test_saved_responses_are_read_back(tmp_path: Path) -> None:
    cache = ResponseCache(tmp_path)
    cache.put(company_facts_url(CIK), b'{"cik": 320193}')
    cache.put(submissions_url(CIK), b'{"name": "Apple Inc."}')
    cache.put(submissions_page_url("page-001.json"), b'{"form": []}')
    saved = SavedSec(tmp_path)
    assert saved.get_company_facts(CIK) == {"cik": 320193}
    assert saved.get_submissions(CIK) == {"name": "Apple Inc."}
    assert saved.get_submissions_page("page-001.json") == {"form": []}
    assert saved.missing == []


def test_a_missing_response_stops_and_a_missing_older_page_is_recorded(tmp_path: Path) -> None:
    saved = SavedSec(tmp_path)
    with pytest.raises(IngestionError, match="no saved SEC response"):
        saved.get_company_facts(CIK)
    with pytest.raises(IngestionError, match="no saved SEC response"):
        saved.get_submissions(CIK)
    with pytest.raises(IngestionError, match="found by CIK"):
        saved.ticker_to_cik("AAPL")
    assert saved.get_submissions_page("page-009.json") == {}
    assert saved.missing == ["page-009.json"]
