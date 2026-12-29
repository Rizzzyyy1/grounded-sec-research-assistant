"""Self-contained public demo: the real API over a small, read-only data bundle.

Free hosts run one process with little memory and no secrets. This module therefore assembles the
same :class:`Services` the normal API uses, minus the parts such a host cannot carry: retrieval is
BM25 only (no embedding model, no Qdrant) and no LLM is ever configured, whatever the environment
says. Numeric questions still go through the XBRL tool router (ADR-0013).
"""

from __future__ import annotations

import logging
import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from finsight.agent.tools import AgentContext
from finsight.api.deps import Services
from finsight.api.main import create_app
from finsight.config.settings import Settings, get_settings
from finsight.config.universe import load_universe
from finsight.core.exceptions import ConfigError
from finsight.core.memory import log_memory, watch_memory
from finsight.indexing.sparse_index import SparseIndex
from finsight.ingestion.xbrl.store import FactStore
from finsight.processing.pipeline import read_chunks
from finsight.retrieval.query_analysis import QueryAnalyzer
from finsight.retrieval.retriever import Retriever
from finsight.retrieval.sparse import SparseRetriever

DEMO_LLM_PROVIDER = "none: public demo, no AI model runs live"
DEMO_EMBEDDING = "none (BM25 keyword search only)"
#: The API sees every visitor as one loopback client, so the per-client limit is demo-wide. One
#: company page makes about ten requests, each taking milliseconds.
DEMO_RATE_LIMIT = 1200


def build_demo_services(root: Path, settings: Settings | None = None) -> Services:
    """Services over ``root/demo_data`` (written by ``scripts/build_demo_bundle.py``)."""
    bundle = root / "demo_data"
    required = [bundle / "chunks.parquet", bundle / "facts.duckdb", bundle / "bm25" / "ids.json"]
    missing = [p.name for p in required if not p.is_file()]
    if missing:
        raise ConfigError(
            f"demo bundle incomplete ({', '.join(missing)}); run `python scripts/build_demo_bundle.py`"
        )
    settings = settings or get_settings()
    universe = load_universe(root / "configs" / "universe.yaml")
    catalogue = {c.id: c for c in read_chunks(bundle / "chunks.parquet")}
    sparse = SparseIndex.load(bundle / "bm25", catalogue)
    retriever = Retriever(
        catalogue,
        settings.retrieval.model_copy(update={"mode": "sparse", "rerank": False}),
        sparse=SparseRetriever(sparse),
        analyzer=QueryAnalyzer(universe),
    )
    # DuckDB opens the file for writing; work on a private copy so the checkout stays untouched.
    facts_copy = Path(tempfile.mkdtemp(prefix="finsight-demo-")) / "facts.duckdb"
    shutil.copyfile(bundle / "facts.duckdb", facts_copy)
    return Services(
        settings=settings,
        ctx=AgentContext(facts=FactStore(facts_copy), retriever=retriever, universe=universe),
        index_chunks=len(sparse),
        embedding_model=DEMO_EMBEDDING,
        llm_factory=None,
        llm_provider=DEMO_LLM_PROVIDER,
    )


def serve_in_background(app: FastAPI, *, timeout_s: float = 30.0) -> str:
    """Serve ``app`` from a daemon thread on a free loopback port and return its base URL."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + timeout_s
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise ConfigError("the demo API did not start")
        time.sleep(0.05)
    return f"http://127.0.0.1:{port}"


def start_demo(root: Path) -> str:
    """Load the bundle, start the API and return the URL the UI should talk to."""
    log_memory("start")
    url = serve_in_background(create_app(build_demo_services(root), rate_limit=DEMO_RATE_LIMIT))
    # The pages call the API with the search words in the address, which httpx would write to the log.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    watch_memory()
    return url
