# FinSight

**Ask about a company's finances and get figures you can trace to the SEC filing they came from.**

FinSight reads the annual reports and financial data of 12 large US companies. Tested code does every
calculation. A language model can explain and cite, but its figures are checked against the source.

[![Live demo](https://img.shields.io/badge/live_demo-open_the_app-FF4B4B?logo=streamlit&logoColor=white)](https://finsight-rizwan-ahmmed.streamlit.app)
[![CI](https://github.com/Rizzzyyy1/grounded-sec-research-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/Rizzzyyy1/grounded-sec-research-assistant/actions)
![Python 3.11 to 3.13](https://img.shields.io/badge/python-3.11%20to%203.13-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

![Company overview: Apple's revenue, net income and margins for fiscal 2021 to 2025](docs/images/overview.png)

### [Open the live demo](https://finsight-rizwan-ahmmed.streamlit.app)

No account or API key is needed. It runs on free hosting that sleeps when nobody visits, so the
first visit after a quiet day takes longer. The demo calculates figures and searches filings live. No AI model runs in it: AI answers are
shown as recordings. You can also [run it locally](#run-it).

## The problem

Ask a chatbot how much Microsoft's revenue grew and it may give a wrong figure, with no way to check it.
In finance that is worse than no answer. FinSight gives each kind of question to the part that can be trusted
with it:

| Question | Who answers | How you can check |
|---|---|---|
| Figures, ratios, growth, comparisons | Tested code over the SEC's structured data (XBRL) | Formula, inputs and a link to the filing |
| What a report says | Search over 60 annual reports | Quoted passage and a link to its section |
| Explanations, in the full version | A language model that must cite its sources | Citations and figures are checked automatically |
| "Should I buy it?" | Nobody | Declined |

**Why keep the model away from the arithmetic?** The recorded runs show it. On the same 34 questions, code
with tools got 32 right. A small local model with tools got 26, and all eight of its misses were growth rates
or ratios.

## Results

From the [release check](reports/demo_verification.md) on 28 December 2026 and the
[evaluation summary](reports/evaluation_summary.md).

| What was measured | Result | How to read it |
|---|---|---|
| New financial questions, first attempt | **58 of 61 correct** | Expected answers were calculated outside this project, from the raw SEC files. No miss gave a wrong figure |
| Same questions after fixing the misses | 109 of 109, with an earlier set of 48 | A regression test. It shows nothing broke, not that the app is always right |
| Annual figures since 2021 matched to SEC data | 1,537 of 1,537 | [Reconciliation](reports/filing_reconciliation.md) |
| Keyword search finds the right section, companies kept out of tuning | **8 of 15 (53.3%)** | Weak, and the more realistic score |
| The same on questions used for tuning | 89.7% of 29 | Optimistic |
| Investment-advice questions declined | 47 of 50 | Three got through |
| Response time in the demo | 13 to 41 ms median by task | One laptop, one request at a time, **no AI model running** |
| Automated tests | 1,016 passed, 90% coverage | Python 3.13 on macOS |

**Every question set was written by AI and none has been reviewed by a person.** Some questions were reused
while the system was being improved. Treat the scores as measurements on familiar questions
([record](docs/DATASET_INTEGRITY.md)).

## What it does

![An answer about Microsoft's revenue growth, with its formula and two SEC sources](docs/images/assistant.png)

* **Research assistant:** plain-English questions about figures, growth, ratios and report text.
* **Company overview and comparison:** interactive charts and tables by fiscal year, for one company or up to
  four side by side.
* **Filing search:** passages from 60 annual reports, with links.
* **Recorded AI answers:** all 49 answers from one model run, including the wrong ones.
* **Evaluation:** the scores above, with their definitions and weaknesses, inside the app.

It also handles what usually goes wrong: fiscal years that end in different months, restated figures, stock
splits, and trailing twelve-month totals that look like annual ones.

| Compare companies | Search filings |
|---|---|
| ![Revenue of Apple, Microsoft and NVIDIA](docs/images/comparison.png) | ![Search results for export controls](docs/images/filing-search.png) |
| **Recorded AI answers, mistakes included** | **Evaluation page** |
| ![Recorded AI answers, filtered to the incorrect ones](docs/images/recorded-answers.png) | ![Evaluation and methodology](docs/images/evaluation.png) |

## Two versions

| | Full version, on your computer | Public demo |
|---|---|---|
| Calculations and charts | Live | Live |
| Search | Meaning and keywords combined (Qdrant + BM25) | Keywords only (BM25) |
| AI answers | Live, from a local Llama model through Ollama | **Recorded.** No model runs |
| Citation and figure checks on AI answers | Yes | Shown with the recorded answers |
| Data | DuckDB, built from SEC downloads | Small ready-made copy in `demo_data/` |
| Needs | About 35 minutes to index, 2 GB for the model | A normal laptop, no key |

A Claude integration is written and unit-tested but **has never been run**.

## How it works

```mermaid
flowchart LR
    sec[(SEC EDGAR)] --> ing[Ingestion<br/>rate-limited, cached]
    ing --> facts[(DuckDB<br/>9,178 figures)]
    ing --> text[(Search index<br/>23,221 passages)]
    q([Question]) --> g{Advice or<br/>off-topic?}
    g -- yes --> no([Declined])
    g -- no --> r[Router or AI agent]
    facts --> calc[Calculators] --> r
    text --> search[Search] --> r
    r --> check[Check citations<br/>and figures] --> a([Answer with sources])
```

* **Ingestion.** A client that respects the SEC's access rules downloads filings and structured data. The
  parser picks the right tag, works out the fiscal year and keeps the filing number with every figure.
* **Calculations.** 27 reported figures feed 18 ratios plus growth measures, each with a registered formula.
  The code refuses when a result would mislead, such as growth from a loss.
  [Every figure and formula](docs/DATA_DICTIONARY.md).
* **Search.** Reports are split by section. The full version merges keyword and embedding results (reciprocal
  rank fusion).
* **Answer checks.** A citation to a source that does not exist is replaced with `[unverified]`. A figure that
  appears in no source or tool result is flagged. These checks catch errors; they do not prove an answer
  right. In the recorded run, 20 of 49 answers carried a flag.

More: [architecture](docs/ARCHITECTURE.md) · [design](docs/DESIGN.md) · [decision records](docs/adr/README.md)

## Run it

**The demo:** Python 3.13, no key, no model.

```bash
git clone https://github.com/Rizzzyyy1/grounded-sec-research-assistant.git
cd grounded-sec-research-assistant
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run streamlit_app.py
```

**The full version:** see [setup](docs/SETUP.md) for ingestion, the local model, Docker and troubleshooting.

**The tests:**

```bash
make install && make check    # lint, format, strict types, architecture rules, tests
```

Unit tests use fakes for the network and models, so they need no keys. GitHub runs them on Python 3.11, 3.12
and 3.13. A separate job installs the demo from scratch and checks it on Linux.

## Tech stack

Python · DuckDB · pandas · BM25 · Qdrant · FastEmbed (BGE-small) · Ollama (Llama 3.2) · FastAPI · Streamlit ·
Plotly · Pydantic · pytest · Hypothesis · Playwright · mypy (strict) · Ruff · GitHub Actions · Docker

## Known limits

* Twelve companies, and annual reports for five fiscal years. It is not a market-wide tool.
* Search often misses. A quoted passage may share words with a question without answering it.
* 118 figures from before fiscal 2021 have a filing number but no link.
* The local model was wrong on 8 of 34 questions, and its first run on them scored 22, not 26. Its answers
  took about 14 seconds at the median; the demo's response times say nothing about this.
* The advice filter is rule-based. It missed 3 of 50.
* Johnson & Johnson's net income for 2021 to 2023 is not on the same basis as its revenue. Answers say so.

[All limitations](docs/LIMITATIONS.md) · [What was and was not measured](docs/FINDINGS.md#what-is-and-isnt-measured) ·
[Errors found and fixed](docs/ERROR_ANALYSIS.md)

## What could come next

1. Questions written and checked by people, then run once.
2. Better section matching for reports with an unusual layout, such as JPMorgan's.
3. A larger model, compared with the current one on questions neither has seen.

## Documentation

| Topic | Where |
|---|---|
| Data: sources, traps, quality checks | [DATA](docs/DATA.md) · [coverage](docs/coverage.md) |
| Figures, formulas and data lineage | [DATA_DICTIONARY](docs/DATA_DICTIONARY.md) |
| Evaluation method, findings and past exposure | [EVALUATION](docs/EVALUATION.md) · [FINDINGS](docs/FINDINGS.md) · [DATASET_INTEGRITY](docs/DATASET_INTEGRITY.md) |
| Errors found and fixed | [ERROR_ANALYSIS](docs/ERROR_ANALYSIS.md) |
| Setup and troubleshooting | [SETUP](docs/SETUP.md) · [CONTRIBUTING](CONTRIBUTING.md) |
| Public demo and deployment | [DEMO](docs/DEMO.md) |
| Limits and risks | [LIMITATIONS](docs/LIMITATIONS.md) |
| History and plans | [ROADMAP](docs/ROADMAP.md) · [project overview](docs/PORTFOLIO.md) |

<details>
<summary>Repository layout</summary>

```
configs/          universe.yaml (12 companies, known gaps, pinned CIK) · retrieval.yaml (ablation presets)
data/             raw → processed → indexes (git-ignored) · eval/ question sets (tracked)
demo_data/        everything the public demo needs, built from public SEC filings
streamlit_app.py  entry point of the public demo
docs/             design, data, evaluation, limitations, setup, demo · adr/ decisions · images/
notebooks/        01 data quality · 02 corpus EDA · 03 peer analysis · 04 retrieval error analysis   (executed, outputs committed)
reports/          RESULTS.md · ablation tables · per-run summaries
scripts/          build and check the demo · recalculate reference answers · collect results
src/finsight/
  ingestion/      rate-limited, cached EDGAR client · XBRL facts · DuckDB store · quality checks
  processing/     iXBRL cleaning · Item splitting · tables · section-aware chunking · contextual headers
  indexing/       embeddings · Qdrant · BM25 · resumable builder + manifest
  retrieval/      query analysis · dense · sparse · RRF · rerank · Retriever facade
  generation/     Claude + Ollama wrappers · prompts · context · citations · figure verification · RAG pipeline
  analytics/      ratios · DuPont + attribution · trends · peers · risk-factor diff · tone
  agent/          tools · deterministic router · LLM research agent
  evaluation/     gold builder · metrics · runners · ablation · bootstrap stats · judges · reports
  api/  ui/       FastAPI service · Streamlit app
tests/            unit (hermetic) · integration (real data, retrieval regression gate)
```

</details>

<details>
<summary>All evaluation tables (generated by <code>scripts/collect_results.py</code>)</summary>

These use the original grading rule and the full version's hybrid search. They are not demo scores. Raw run
files are not in this repository, so a fresh clone cannot recompute them. Figures for `gold_v2_draft` belong to
an [earlier wording](docs/BENCHMARK_REVIEW_DECISIONS.md) of those questions.

<!-- RESULTS:START -->
### End-to-end accuracy on `gold_v1` (rule-based: numbers, names, abstention)

| System | dev accuracy [95% CI] | **test** accuracy [95% CI] | abstention F1 (test) | p50 ms | $/query |
|---|---|---|---|---|---|
| Single-shot RAG (extractive quoting, no LLM) | 0.275 [0.174, 0.377] | 0.206 [0.088, 0.353] | 0.83 | 613 | $0 (no LLM) |
| Tool router (XBRL tools + extractive fallback, no LLM) | 0.942 [0.884, 0.986] | 0.941 [0.853, 1.000] | 0.83 | 86 | $0 (no LLM) |
| Claude agent (tools + LLM) | not run: no API key | not run | - | - | - |
| Agent (llama3.2:3b via Ollama, free & local - see below) | see below | see below | - | - | $0 |

Accuracy by question type on the **test** split (exploratory: few questions per type):

| Type | RAG | Router |
|---|---|---|
| comparison | 0.000 | 1.000 |
| computed_metric | 0.125 | 1.000 |
| fact_lookup | 0.000 | 0.000 |
| numeric | 0.143 | 1.000 |
| out_of_scope | 1.000 | 1.000 |
| trend | 0.000 | 1.000 |

### Citation hygiene (answers with a valid citation and no flagged claim/figure)

Accuracy alone hides this: a fluent answer can score correct on the numbers it states while citing nothing, or citing a source that does not exist. The router's text fallback and the free local agent both score far below the extractive baseline (which can only ever quote, so it is close to 100% by construction) - this is the more honest read of how "grounded" each system actually is, and it is not visible in the accuracy tables above. "Citing a source that does not exist" is still counted as a failure here either way, but it no longer reaches the reader looking like a real citation: any label the model writes that this run cannot back up is rewritten to `[unverified]` before the answer leaves the pipeline (`generation/citations.py::repair_citations`, ERROR_ANALYSIS.md row 26) - confirmed to leave these numbers unchanged by re-running the natural-phrasing probe after the fix. **The agent row's test column reflects four further fixes** (`agent/tools.py::_register_fact` giving XBRL facts a real citation; a `computed_metric` tool-selection fix; `generation/citations.py::attribute_claims` giving a genuinely-paraphrased-but-unbracketed claim a real citation instead of leaving it uncited - ERROR_ANALYSIS.md 3d/3e/3f; then a claim-by-claim audit of that mechanism against the full underlying evidence, which found and fixed one confirmed false attribution and a separate warning-suppression bug, tightening what counts as support - ERROR_ANALYSIS.md 3g): test accuracy rose 0.735 -> 0.853 and citation hygiene 0.0% -> 32.5% with zero new regressions at any stage (paired per-question diff against the immediately prior run each time, including the audit's own fix). The audit's fix traded coverage for precision by design - an earlier, unaudited pass of the fourth fix briefly reached 55.0% before the false-attribution risk it carried was found and closed. **The dev column has not been re-measured against any of the four**; no improvement is claimed until it is measured.

| System | dev | test |
|---|---|---|
| Single-shot RAG (extractive) | 96.6% | 100.0% |
| Tool router | 36.8% | 38.6% |
| Agent (llama3.2:3b via Ollama, free & local) | 4.2% | 32.5% |

### Retrieval (section-level; no LLM), default config = hybrid, rerank off

| split | filters | recall@8 [95% CI] | MRR | nDCG@8 |
|---|---|---|---|---|
| dev (n=29) | on | 0.897 [0.793, 1.000] | 0.614 [0.469, 0.755] | 0.346 [0.257, 0.442] |
| **test (n=15)** | on | 0.567 [0.333, 0.800] | 0.445 [0.219, 0.686] | 0.267 [0.121, 0.421] |
| test (n=15) | off | 0.367 [0.133, 0.600] | 0.198 [0.042, 0.386] | 0.083 [0.022, 0.158] |

### Zero-cost evaluation: the agent against a free, local model (`--llm ollama`, no API key)

Model `llama3.2:3b` via Ollama (ADR-0011), `temperature=0`/`seed=0`, one Apple Silicon laptop, `--workers 1`. This measures *this specific 3B local model*, not an upper bound on the LLM agent - `--llm claude` remains unmeasured (see EVALUATION.md 1.1). Full traces: `reports/runs/*-agent-ollama-*`. **Read this alongside citation hygiene above: the accuracy numbers below do not reflect how often the agent actually grounds its answer.**

| System | dev accuracy [95% CI] | test accuracy [95% CI] | abstention F1 (test) | p50 ms | $/query |
|---|---|---|---|---|---|
| Agent (llama3.2:3b via Ollama, free & local) | 0.768 [0.667, 0.870] | 0.853 [0.735, 0.971] | 0.88 | 14123 | $0 (free local model) |
| Tool router (for reference, no LLM) | 0.942 [0.884, 0.986] | 0.941 [0.853, 1.000] | 0.83 | 86 | $0 (no LLM) |
| Single-shot RAG (extractive, for reference, no LLM) | 0.275 [0.174, 0.377] | 0.206 [0.088, 0.353] | 0.83 | 613 | $0 (no LLM) |

Accuracy by question type on the **test** split, agent-ollama vs router:

| Type | Agent (Ollama) | Router |
|---|---|---|
| comparison | 0.000 | 1.000 |
| computed_metric | 0.625 | 1.000 |
| fact_lookup | 1.000 | 0.000 |
| numeric | 1.000 | 1.000 |
| out_of_scope | 1.000 | 1.000 |
| trend | 1.000 | 1.000 |

On the templated `gold_v1` test split:

* **agent-ollama vs router** (`gold_v1` templated test split): n=34 shared questions, accuracy 0.853 vs 0.941, paired difference -0.088 [-0.235, 0.059] (not distinguishable), McNemar exact p=0.4531
* **agent-ollama vs single-shot RAG (extractive)** (`gold_v1` templated test split): n=34 shared questions, accuracy 0.853 vs 0.206, paired difference 0.647 [0.471, 0.824] (statistically distinguishable), McNemar exact p=0.0000

On the 38-question natural-phrasing probe (used to develop fixes; this comparison is in-sample, not an independent holdout):

* **agent-ollama vs router** (natural phrasing, `gold_v2_draft`): n=26 shared questions, accuracy 0.885 vs 0.846, paired difference 0.038 [-0.115, 0.192] (not distinguishable), McNemar exact p=1.0000
* **agent-ollama vs single-shot RAG (extractive)** (natural phrasing, `gold_v2_draft`): n=26 shared questions, accuracy 0.885 vs 0.423, paired difference 0.462 [0.269, 0.654] (statistically distinguishable), McNemar exact p=0.0005


### Templated vs natural phrasing (`gold_v2_draft`, 38 questions, unverified draft labels)

| System | `gold_v1` templated | natural, **before** the guardrail fix (historical) | natural, after the fix (**in-sample**) |
|---|---|---|---|
| Single-shot RAG | 0.206 [0.088, 0.353] (test) | **0.269 [0.115, 0.423]** (abstention F1 0.50) | 0.423 [0.231, 0.615] (abstention F1 0.88) |
| Tool router | 0.941 [0.853, 1.000] (test) | **0.692 [0.500, 0.846]** (abstention F1 0.50) | 0.846 [0.692, 0.962] (abstention F1 0.88) |

The middle column is the historical pre-fix measurement: numeric expectations come from the XBRL store and it was taken before any system change was made in response to these questions. The probe then exposed a hole in the advice guardrail (all 4 naturally phrased advice requests slipped through; abstention recall 3/9 -> 7/9 after the fix), which was fixed and the probe re-run. That last column is **in-sample** (the fix was designed from those very questions) and shows the fix works, not how well it generalises. Retrieval on the natural questions (n=12 with gold sources, filters on): recall@8 0.625 [0.375, 0.833], hit@8 0.750 [0.500, 1.000]; text-question section labels in this file are unverified draft judgement.

### Ablation A1: retrieval mode (dev split)

| Preset | recall@8 [95% CI] | MRR | nDCG@8 | p50 ms | p95 ms | Δ vs dense_only [95% CI] |
|---|---|---|---|---|---|---|
| dense_only | 0.707 [0.534, 0.862] | 0.448 | 0.275 | 157 | 171 | - |
| bm25_only | 0.897 [0.793, 0.983] | 0.643 | 0.302 | 1 | 1 | 0.190 [-0.017, 0.414] |
| hybrid | 0.897 [0.793, 1.000] | 0.614 | 0.346 | 159 | 191 | 0.190 [0.034, 0.362] * |
| hybrid_rerank | 0.897 [0.759, 1.000] | 0.687 | 0.434 | 2484 | 2795 | 0.190 [0.034, 0.362] * |
| hybrid_rerank_wide | 0.931 [0.828, 1.000] | 0.695 | 0.449 | 4390 | 5960 | 0.224 [0.086, 0.379] * |

`*` = paired-bootstrap 95% CI of the difference excludes zero (n=29 questions).

### Ablation A2/A3 (BM25 half): chunk size and overlap (dev split)

BM25-only, dev split (n=29), contextual header on, section-level scoring.

| Preset | recall@8 [95% CI] | MRR | nDCG@8 | p50 ms | p95 ms | Δ vs chunk400_overlap15 (default) [95% CI] |
|---|---|---|---|---|---|---|
| chunk200_overlap15 | 0.879 [0.759, 0.983] | 0.690 | 0.379 | 1 | 1 | -0.017 [-0.138, 0.103] |
| chunk400_overlap15 (default) | 0.897 [0.793, 0.983] | 0.646 | 0.302 | 1 | 1 | - |
| chunk800_overlap15 | 0.828 [0.690, 0.966] | 0.527 | 0.251 | 0 | 0 | -0.069 [-0.190, 0.017] |
| chunk400_overlap0 | 0.914 [0.810, 1.000] | 0.674 | 0.315 | 1 | 1 | 0.017 [-0.086, 0.121] |
| chunk400_overlap30 | 0.776 [0.621, 0.914] | 0.597 | 0.285 | 1 | 1 | -0.121 [-0.241, -0.017] * |

`*` = paired-bootstrap 95% CI of the difference excludes zero (n=29 questions).

Index size:

* `chunk200_overlap15`: 38,120 chunks
* `chunk400_overlap15 (default)`: 23,221 chunks
* `chunk800_overlap15`: 17,421 chunks
* `chunk400_overlap0`: 22,686 chunks
* `chunk400_overlap30`: 23,856 chunks

The dense half (embeddings) was **not** measured: re-embedding costs ~35 minutes per configuration.

### Ablation A4 (BM25 half): contextual header (dev split)

| Preset | recall@8 [95% CI] | MRR | nDCG@8 | p50 ms | p95 ms | Δ vs bm25_no_header [95% CI] |
|---|---|---|---|---|---|---|
| bm25_no_header | 0.586 [0.414, 0.759] | 0.352 | 0.160 | 0 | 1 | - |
| bm25_with_header | 0.897 [0.793, 0.983] | 0.646 | 0.302 | 0 | 1 | 0.310 [0.155, 0.483] * |

`*` = paired-bootstrap 95% CI of the difference excludes zero (n=29 questions).

### Ablation A7: how many chunks to retrieve (dev split)

Hybrid, rerank off, filters on, dev split (n=29). Approx. context cost assumes ~300 tokens/chunk.

| k | recall@k [95% CI] | hit@k | approx. context tokens |
|---|---|---|---|
| 1 | 0.448 [0.276, 0.621] | 0.483 | ~300 |
| 3 | 0.672 [0.500, 0.828] | 0.690 | ~900 |
| 5 | 0.759 [0.603, 0.897] | 0.793 | ~1,500 |
| 8 | 0.897 [0.793, 1.000] | 0.897 | ~2,400 |
| 12 | 0.914 [0.810, 1.000] | 0.931 | ~3,600 |
| 16 | 0.983 [0.948, 1.000] | 1.000 | ~4,800 |

### API load test (one worker, localhost, no LLM)

Machine: arm64 / Darwin, 8 logical cores, 16 GB; localhost; ONE uvicorn worker; real index (23,221 chunks); no LLM calls. Requests per cell shown in `n`.

| workload | concurrency | n | req/s | p50 ms | p95 ms | max ms | errors |
|---|---|---|---|---|---|---|---|
| router: numeric question (XBRL tool) | 1 | 96 | 52.6 | 18 | 21 | 46 | 0 |
| router: numeric question (XBRL tool) | 4 | 96 | 77.6 | 49 | 84 | 90 | 0 |
| router: numeric question (XBRL tool) | 16 | 96 | 31.0 | 471 | 831 | 856 | 0 |
| rag: text question (hybrid retrieval + extractive) | 1 | 48 | 5.8 | 172 | 173 | 216 | 0 |
| rag: text question (hybrid retrieval + extractive) | 4 | 48 | 6.7 | 598 | 669 | 803 | 0 |
| rag: text question (hybrid retrieval + extractive) | 16 | 48 | 6.5 | 2320 | 3396 | 3408 | 0 |
| GET financials (DuckDB read) | 1 | 96 | 50.9 | 19 | 19 | 56 | 0 |
| GET financials (DuckDB read) | 4 | 96 | 81.2 | 48 | 71 | 93 | 0 |
| GET financials (DuckDB read) | 16 | 96 | 43.0 | 332 | 516 | 611 | 0 |

## Reading the numbers

* **Single-request latency is small**: 18 ms (router numeric), 19 ms (DuckDB read), 172 ms (hybrid
  retrieval: one query embedding + dense + BM25 + RRF).
* **Throughput peaks at concurrency 4 for the cheap endpoints (~78-81 req/s) and *falls* at 16
  (31-43 req/s)**: past the knee, added concurrency only adds queueing. Tail latency at 16 is
  ~25x the p50 at 1 for the router. This is the signature of a serialised critical section
  (`db_lock` around DuckDB, deliberately added after a thread-safety race - see ERROR_ANALYSIS)
  plus one Python process, not of the network. It was not profiled to confirm which of the two
  dominates; treat that as a hypothesis.
* **The RAG path saturates at ~6-7 req/s regardless of concurrency**: it is CPU-bound in the
  embedding model and BM25 scoring, so more client threads only lengthen the queue
  (p50 2.3 s at 16).
* **Zero errors in all 9 cells** (rate limiter raised via `FINSIGHT_API_RATE_LIMIT`; the default of
  30/min per client is intentionally far below these rates).

Scope limits: localhost, one uvicorn worker, no LLM calls (the extractive backend), a single
question per workload (so caches are warm), 48-96 requests per cell. It shows where the design
saturates, not what a production deployment would sustain. Scaling paths are in
`docs/LIMITATIONS.md` (multiple workers need the Qdrant *server* - embedded mode is single-process).
<!-- RESULTS:END -->

</details>

## About

FinSight combines structured SEC data, document retrieval and deterministic financial calculations, so that a
figure in an answer can be traced to the filing it came from. Maintained by Rizwan Ahmmed.

FinSight gives information, not investment advice. It can be wrong; check the cited source.
SEC filings are public records. FinSight is not affiliated with the SEC. Code: [MIT](LICENSE).
