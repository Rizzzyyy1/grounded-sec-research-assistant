# ADR-0013: A self-contained public demo without an LLM
* **Status:** Accepted · **Date:** 2026-12-26

## Context
The system needs an API process, a UI process, an embedding model and a vector store. Free hosting
offers one small process. A live LLM would also need a paid key that any visitor could spend.

## Decision
1. `streamlit_app.py` starts the ordinary API in a background thread and shows the ordinary pages,
   so the UI is still only an HTTP client.
2. `api/demo.py` builds `Services` with BM25-only retrieval and never configures an LLM, even if
   credentials exist in the environment.
3. LLM answers are shown from one recorded run, complete, labelled as recorded, with the original
   and the stricter grade (ADR-0014).
4. `demo_data/` is committed. It is the one exception to "data is never committed", because the host
   deploys straight from the repository.

## Alternatives considered
* *Hybrid retrieval in the demo* - needs the embedding model in memory. BM25 alone matches hybrid
  recall@8 on dev (0.897, n=29) and is close on the test companies, where both are weak (0.533 against
  0.567, n=15). Hybrid would not make text answers good enough to stop labelling them.
* *A few hand-picked LLM answers* - would misrepresent the agent's accuracy.

## Consequences
+ No running cost, no secrets, and the numeric path is exactly the evaluated router.
− Published hybrid-retrieval results do not describe the demo's text search; the UI and docs say so.
− The bundle must be rebuilt by hand after re-ingesting.
