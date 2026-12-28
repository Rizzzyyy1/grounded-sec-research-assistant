"""SEC responses saved by an earlier ingestion, read back without any network access.

Anything built from this is reproducible: the same saved files always give the same result. A page
that was never saved is recorded in ``missing`` instead of being downloaded or guessed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from finsight.core.exceptions import IngestionError
from finsight.ingestion.edgar.cache import ResponseCache
from finsight.ingestion.edgar.client import (
    company_facts_url,
    submissions_page_url,
    submissions_url,
)


class SavedSec:
    """The read-only half of :class:`EdgarClient` that needs no user agent and no connection."""

    def __init__(self, cache_dir: Path) -> None:
        self._cache = ResponseCache(cache_dir)
        self._dir = cache_dir
        self.missing: list[str] = []

    def _read(self, url: str) -> dict[str, Any]:
        entry = self._cache.get(url)
        if entry is None:
            raise IngestionError(f"no saved SEC response for {url} in {self._dir}")
        payload: dict[str, Any] = json.loads(entry.body)
        return payload

    def ticker_to_cik(self, ticker: str) -> str:
        raise IngestionError(f"saved responses are found by CIK; none was given for {ticker}")

    def get_submissions(self, cik: str) -> dict[str, Any]:
        return self._read(submissions_url(cik))

    def get_submissions_page(self, name: str) -> dict[str, Any]:
        try:
            return self._read(submissions_page_url(name))
        except IngestionError:
            self.missing.append(name)
            return {}

    def get_company_facts(self, cik: str) -> dict[str, Any]:
        return self._read(company_facts_url(cik))
