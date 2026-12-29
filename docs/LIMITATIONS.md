# FinSight — Limitations, Risks and Intended Use

Written in the style of a model card. It is updated as evaluation produces evidence; statements
about performance appear here only once they are measured.

## Intended use
Research assistance for analysts: locating, quoting and computing from **public SEC filings** of
the covered universe, with citations that can be checked.

## Out of scope / not intended
* **Investment advice**, recommendations, price targets or trading signals. The assistant is
  built to decline them.
* Companies or fiscal years outside `configs/universe.yaml`; non-US filers; scanned documents.
* Real-time or intraday information. Filings lag events by weeks to months.
* Legal, tax or accounting opinions.

## Known limitations
| Area | Limitation | Mitigation / status |
|---|---|---|
| Coverage | 12 companies × 5 years; not a market-wide tool | Universe is configuration; scaling is a config + compute change |
| Data | XBRL tags vary and get restated; some metrics do not exist for some issuers (e.g. banks have no gross profit) | Coverage matrix; explicit "not applicable" responses |
| Retrieval | Tables and footnotes are harder to retrieve than prose; Item filters mislead for JPM-style layouts | Tables chunked separately; measured per chunk type; documented in ERROR_ANALYSIS |
| Generation | LLMs can still misread a passage even with correct retrieval | Citation + numeric validators; abstention; faithfulness tracked |
| Evaluation | Question sets are small (`gold_v1` has 147), written by AI and not reviewed by a person. Some were reused while fixing the system. Per-type results are noisy | Reported with intervals and first-run scores; every reuse is listed in [DATASET_INTEGRITY](DATASET_INTEGRITY.md). The LLM judge was never run or calibrated |
| Hosting | On the free public host the demo peaked at 604 MB with one visitor. The host reports a limit of 3,221 MB but guarantees only about 690 MB. Many visitors at once were not tested, and each merge needs a manual reboot. It sleeps when nobody visits | GitHub runs it on Linux on every pull request, and the app logs its own memory; see [DEMO](DEMO.md#deploy) |
| Demo speed | The published response times come from one laptop, one request at a time, with no AI model running | They say nothing about AI response time. The local model took about 14 s at the median in its recorded run |
| Scale | One process: the API saturates at ~6-7 RAG queries/s and its cheap endpoints peak at ~80 req/s at concurrency 4, then degrade ([load test](../reports/load_test.md)). Embedded Qdrant is single-process | Multiple workers need the Qdrant *server* (`FINSIGHT_QDRANT_URL`, compose file) and a per-process DuckDB read connection; not built or measured |
| Time | Index reflects the last ingestion; later filings and amendments (10-K/A) may be missing | Manifest shows corpus date; answers state the filing they used |
| Phrasing | The tool router's rules were built against templated wording: 0.94 on templated test questions, 0.69 on 38 natural rewrites (before the guardrail fix). Ratios asked in words that avoid the metric name ("what fraction of sales was left as gross profit") fall back to plain revenue - and the LLM agent has the identical weakness for the identical reason (it never recognises the question needs a ratio tool at all), confirmed on the same question (ERROR_ANALYSIS 3e) | Measured, not fixed: fixing it against the probe set would make the probe in-sample. The LLM agent, now run against a free local model, scores statistically indistinguishably from the router on this same probe (0.885 vs 0.846, ERROR_ANALYSIS 3e) - `--llm claude` remains unmeasured |
| Unanswerable | Without a relevance floor the extractive fallback answers live-data questions ("share price at this moment") by quoting unrelated text | Documented in ERROR_ANALYSIS 3b; an LLM's abstention or a retrieval-score threshold is the remedy |
| Local-model quality | `llama3.2:3b` (the free `--llm ollama` default) still sometimes cites a source_id no tool ever produced, forgets to bracket a claim entirely (even a genuine paraphrase of a retrieved passage - now recovered automatically, see below), answers a qualitative question from training-data familiarity instead of the retrieved passages (a real gap: no shared vocabulary with anything retrieved, so nothing can be attributed to it), or narrates a fake tool call as plain text instead of issuing one - observed on different questions on different runs, i.e. intermittent, not tied to one question. On a comparative question where only one side is citable, it can also hedge into an abstention while still (correctly, without fabrication) stating both real numbers - a safer failure than before, but still scored incorrect by a strict grader (ERROR_ANALYSIS 3d, `nat-cmp-016`) | Documented, not patched around (ERROR_ANALYSIS 3c/3d); an invalid citation is never shown to the user as if valid (`generation/citations.py::repair_citations`), a forgotten-but-genuinely-supported bracket is added automatically (`attribute_claims`, ERROR_ANALYSIS 3f), and the rest are caught as warnings; a bigger local model (`FINSIGHT_OLLAMA__MODEL`) or `--llm claude` are the two ways to reduce the remainder, neither measured here |
| Growth in recorded AI answers | The recorded local-model run predates `compute_growth`, so the model worked out some percentages itself and got some wrong | The tool now exists and the demo uses it (ADR-0014). The model has not been run again since, so no improvement is claimed |
| Missing filing metadata | Of 9,178 figures in the demo, 118 (fiscal 2020 and earlier: Amazon, JPMorgan, Exxon) cite 14 filings whose details were never saved, so they show no link. Every figure since fiscal 2021 has one | Nothing is guessed: the figure and its filing number are kept. The earlier gap (100 annual figures) and its fix are in [filing_reconciliation.md](../reports/filing_reconciliation.md) |
| Filings listed but not searchable | 284 of the 344 filings in the demo are there only so a figure can link to its source. Only the 60 annual reports with passages can be searched | `sha256` is filled in only for downloaded reports, and `scripts/check_demo_data.py` checks that those are exactly the ones with passages |
| Repeated passages | 371 of 23,221 passages repeat another in the same report: page headers ("Table of Contents, Alphabet Inc."), "None." and "Not applicable." under several items, and exhibit table headings. 330 of the 371 are under 50 tokens | Kept, because deleting them would change the published search results. On 94 test questions none of the 752 passages returned was one of them, and no result list held the same text twice |
| Test warning | The tests show one `ResourceWarning: unclosed database`. `qdrant-client` opens a throwaway in-memory SQLite connection to read a setting and never closes it (traced in 1.19.1; the release check, on 1.12.2, shows the same warning) | Left visible rather than hidden. FinSight closes its own stores, and the public demo does not use Qdrant |
| Reproducibility | A local model's default sampling gave a different tool call for an identical question on consecutive runs; separately, the same question through the same deterministic-sampling settings has also returned different retrieved passages and different `S`-numbering across separate live invocations (ERROR_ANALYSIS 3g) | `generation/ollama.py` sets `temperature=0, seed=0`; confirmed deterministic for tool selection, though still not bit-exact for retrieval/embedding across every backend/batch size. A specific `S`-number from one run is not guaranteed to mean the same evidence in another |
| Citation attribution precision | Lexical overlap alone let one confirmed false attribution through (a compound sentence where only one clause was genuinely sourced, attached because the *sentence as a whole* shared enough incidental vocabulary with an off-topic passage); a shared non-financial number ("ISO 27001") could also silently excuse an entire unbracketed, partly-unsupported claim from the uncited-claim warning | Audited claim by claim against the full underlying evidence, not the trimmed display quote (ERROR_ANALYSIS 3g). Fixed with a higher overlap threshold, a contiguous-phrase requirement, an explicit direction-reversal veto, a fiscal-year-mismatch veto, and a stricter grounding-figure check - all tested against both a supporting and a contradicting case. The `Citation.quote` shown in the UI is still trimmed to 280 characters from the start of the chunk, so a reader can see a citation that looks unsupported by its own displayed quote even when the full underlying passage genuinely supports the claim; not fixed this pass |
| API / UI concurrency | `finsight serve` handles one `/v1/query` request at a time per worker, synchronously; a slow local-model multi-step answer (observed p50 ~10s, p95 ~40s per LLM call, up to `max_agent_steps`=8 calls) can occupy a worker for minutes in the worst case, and `/v1/query/stream` still computes the full answer before sending any event (no live token/tool streaming) | Acceptable for a single-user local demo; not load-tested with `--llm ollama` (the load test in `reports/load_test.md` used no LLM). Real streaming is future work |
| Language | English only | — |

## Risks and mitigations
| Risk | Mitigation |
|---|---|
| User over-trusts an answer | Every claim cited to an openable passage; unverified numbers flagged; disclaimer on all outputs |
| Hallucinated figure | Numbers only from tools or quoted passages; consistency check; numeric accuracy is the headline metric |
| Prompt injection via document text | Retrieved text wrapped as data; adversarial tests in the gold set |
| Misuse as advice engine | Scope guardrail; out-of-scope slice in evaluation |
| Data-provider terms | Only SEC public data used; fair-access policy enforced in code |

## Ethical and legal notes
Public-record data only; no personal data is collected. Outputs are informational and **not
investment advice**. The author is not a registered investment adviser.

## Evidence (all from `reports/`, see [RESULTS](../reports/RESULTS.md) and [ERROR_ANALYSIS](ERROR_ANALYSIS.md))

* **Retrieval generalises less well than the dev number:** recall@8 0.90 (dev, n=29) vs **0.57 (held-out
  test companies, n=15, CI [0.33, 0.80])**. All misses are right-filing / wrong-Item.
* **The public demo searches by keyword only:** recall@8 0.90 on dev but **0.53 (8 of 15) on the test
  companies**. It quotes passages that share words with the question and cannot tell whether they answer it.
* **Advice detection is not complete:** on 140 new questions it stopped 47 of 50 advice requests and left 3 of
  50 research questions unanswered. It errs towards declining.
* **Earnings per share are as filed,** not adjusted for later stock splits. Growth across a split is refused
  and older values carry a caution.
* **J&J, fiscal 2021 to 2023:** revenue excludes the business separated in 2023 but net income includes it
  and the one-off gain. Answers carry a caution; the figures themselves are as reported.
* **Restatements:** a figure is the latest one filed, which can differ from the original annual report.
* **Question matching is rule-based:** metrics it has no name for, segments and products have no
  structured figure. The router quotes the filing or says so; it does not estimate.
* **Filing layout varies:** JPMorgan places its MD&A and financial statements under Item 15 (87% of its
  text); Item-based filters therefore under-serve bank-style filings.
* **Over-answering:** the extractive baseline and the router's text fallback answer "current share price
  today"-style questions with an irrelevant passage. The LLM agent, run for the first time against a free
  local model (`--llm ollama`), does abstain correctly on both such questions in the smoke test
  (ERROR_ANALYSIS 3c) - a small positive result, though not yet a systematic measurement across the gold set.
* **The gold set is templated and automatically derived.** Scores are an upper bound on natural phrasing.
  The router's rules were developed against the same phrasing, so its 0.94 is optimistic. The LLM agent
  (free local model) scores statistically indistinguishably from the router on the same natural-phrasing
  probe (paired diff -0.038, CI crosses zero) - it does not (yet, at this model size) close the gap either.
* **The test split has been inspected** during error analysis and is no longer a clean holdout;
  `gold_v2_draft` is fully in-sample, entirely - see `docs/DATASET_INTEGRITY.md` for the full,
  row-referenced account of what's been touched and why, and `docs/HOLDOUT_V1_DESIGN.md` for the
  fresh 20-question set built specifically to avoid that problem.
* **Not validated live:** the Claude agent specifically (`--llm claude`, no API key available), the LLM
  judge, the refusal-fallback request shape. The agent *has* been run live against a free
  local model (`--llm ollama`, ADR-0011) - see [RESULTS](../reports/RESULTS.md) and ERROR_ANALYSIS 3c -
  which is evidence about the architecture, not about Claude's quality. **The Docker images now have
  been** - `docker compose up --build` gives three healthy containers that answer a real query through
  host Ollama (ERROR_ANALYSIS 3h); `finsight index` inside the container was only smoke-tested at a
  200-chunk scale, not the full corpus, and `--llm claude` in Docker remains unrun.
