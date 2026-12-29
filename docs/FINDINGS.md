# Findings

What the recorded evaluations show, and what has never been measured. The tables behind this page are in
[RESULTS](../reports/RESULTS.md). A shorter version with definitions is in the
[evaluation summary](../reports/evaluation_summary.md).

**Read this first.** "Held-out" below means companies not used for tuning. Their failures were later read and
the questions reused, so no score here is an independent test ([record](DATASET_INTEGRITY.md)). Accuracy uses
the original grading rule; under the stricter one the local agent scores 26 of 34, not 29
([every changed grade](../reports/grading_comparison.md)).

## What the evidence says

1. **Numbers should come from tools, not text.** Answering numeric questions from retrieved passages
   scores ~0.2; the same questions through XBRL tools score ~0.94 on the **held-out test companies**
   (paired difference +0.73, 95% CI [0.59, 0.88]; 25 questions only the tools get right, none the
   other way). *Caveat, now measured:* the router's rules were developed against the gold set's
   templated phrasing. On 38 differently-worded questions (`gold_v2_draft`, taken before any fix) the
   router scores **0.69** [0.50, 0.85], not 0.94, while the retrieval baseline stays near 0.27 - the
   gap survives natural phrasing, but the 0.94 was optimistic. The natural probe also found the
   advice guardrail let all 4 naturally phrased advice requests through (abstention recall 3/9); it is fixed (7/9), and that re-run is flagged in-sample.
2. **The contextual header is worth it.** Prefixing each chunk with `company | form FY | Item` lifts BM25
   recall@8 from 0.586 to 0.897 (paired CI [+0.155, +0.483]) — and explains much of BM25's edge over
   dense retrieval on these templated questions.
3. **The reranker did not earn its default slot.** It improves ordering (nDCG@8 0.35 → 0.43) but not
   recall@8, at ~16× the latency (2.5 s vs 0.16 s). Since the model sees all 8 passages regardless of
   order, it is opt-in (`hybrid_rerank` preset). With n = 29 dev questions this is a cost argument, not a
   significance claim.
4. **Retrieval generalises worse than the dev number suggests.** Recall@8 is 0.90 on dev but **0.57 on the
   held-out test companies** (n = 15, wide interval). That is mean recall, 8.5 of 15: nine questions found
   a gold section (one of them only half of a two-section label) and six found none. BM25 alone, which
   the public demo uses, scores 0.90 on dev and 0.53 on test. Error analysis: all 9 misses across both
   splits (3 dev, 6 test) are "right filing, wrong section" — JPMorgan files its real MD&A under Item 15, and generic questions ("describe the
   business") legitimately match MD&A text. Metadata filters are worth +0.20 recall on test. The system was **not**
   tuned to fix these (see [error analysis](ERROR_ANALYSIS.md)); note that test failures were inspected,
   so that split is no longer a clean holdout.
5. **Chunk size and overlap are not sharply tuned - and the 15% overlap is unproven.** On BM25 (dense
   half not measured: ~35 min per re-embed), 200- and 800-token chunks are statistically
   indistinguishable from 400, and *no* overlap scores 0.914 vs 0.897 for the 15% default (CI of the
   difference [-0.086, +0.121]). Only 30% overlap is reliably worse (-0.121, CI excludes 0). The default
   was chosen on convention, not on this evidence.
6. **How many chunks to retrieve.** Recall@k on dev climbs 0.45 (k=1) -> 0.90 (k=8) -> 0.98 (k=16), so
   k=8 (~2,400 context tokens) is a cost/coverage compromise rather than a plateau.
7. **Capacity is modest and measured.** One worker on a laptop: ~80 req/s for XBRL/DuckDB endpoints
   (peaking at concurrency 4), ~6-7 req/s for hybrid-retrieval questions, zero errors; throughput
   *falls* past the knee. See the [load test](../reports/load_test.md) for scope limits.
8. **The extractive baseline over-answers.** It quotes any passage sharing words with an unanswerable
   question ("current share price today" → a buyback table). That is the dangerous failure an LLM's
   abstention behaviour is meant to fix — local-agent abstention results are reported above; Claude-specific behavior remains unmeasured.

## What is and isn't measured

| Measured with real data | Measured live, **free local model only** (`--llm ollama`) | Implemented and unit-tested, **not** run live |
|---|---|---|
| XBRL parsing vs 14 published figures; 0 unexplained gaps; identity holds in 278 periods | `ResearchAgent` tool loop: dev + test + the natural-phrasing probe, all vs the router (ERROR_ANALYSIS 3c) | `--llm claude` specifically; LLM judge; refusal-fallback request shape |
| Section detection: 60/60 filings yield all core Items | 12-question manual smoke test across 5 categories (`scripts/smoke_test_agent.py`) | `finsight ingest`/`process`/`index` run *inside* the Docker container against the real corpus (`finsight index` was smoke-tested to 200 chunks there, not the full 23,221, ERROR_ANALYSIS 3h) |
| API load test (no LLM), hermetic test suite, import-linter contracts | `finsight serve --llm ollama` end to end: `/readyz`, a real `/v1/query`, and the Streamlit Ask page in a browser (ADR-0012); **the full Docker Compose stack (`api`+`ui`+`qdrant`), also end to end, same way** (ERROR_ANALYSIS 3h) | `--llm claude` in Docker (needs a real API key); multi-worker/Qdrant-server scaling under load |
| Retrieval ablations, header ablation, metadata-filter effect |  | Streaming beyond replayed trace events |
| Tool router vs RAG, paired, on held-out companies |  | Human-verified gold set (`gold_v2`) |

A free local model is not Claude - `llama3.2:3b` is roughly 1/50th the parameter count. Results in
the middle column are evidence about the *architecture* (does the tool loop work end to end, does
it ground and cite, does it abstain), not a preview of `--llm claude`'s quality or cost.
