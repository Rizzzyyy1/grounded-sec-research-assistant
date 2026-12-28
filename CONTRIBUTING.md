# Contributing

Read [the design](docs/DESIGN.md) first, then [the architecture](docs/ARCHITECTURE.md).
[Setup](docs/SETUP.md) covers installation and data.

## Commands

```bash
make install     # virtual environment, runtime packages and developer tools
make check       # lint, format, strict types, architecture rules and tests, as CI runs them
make test        # tests that need no network, model or key
make arch        # architecture rules only
make doctor      # environment, credentials and installed extras
```

## Rules

**Figures and results**

* Figures come from the structured data tools, never from a language model
  ([ADR-0003](docs/adr/0003-numbers-from-xbrl-tools.md)). A figure without a tool result or cited passage is a bug.
* Published metrics come from recorded runs and generated reports, never typed in. A missing result stays blank.
* Read [DATASET_INTEGRITY](docs/DATASET_INTEGRITY.md) before changing or quoting an evaluation. Do not describe
  unreviewed labels as verified, or a repeated run as a first run.
* Do not run `holdout_v1_draft` against the system before its labels are reviewed.
* `scripts/collect_results.py` needs the local `reports/runs/`. Keep its text and the committed reports the same.

**Code**

* Package dependencies point one way ([architecture, section 3](docs/ARCHITECTURE.md#3-package-layout-and-dependency-rules)).
  `core` and `analytics` import nothing else from the project.
* External services sit behind a `Protocol` with a stand-in, so unit tests run without network, models or keys.
* SEC access goes only through `ingestion/edgar/`, which identifies itself, limits requests and caches.
* Model names come from settings. Credentials never do; the provider's SDK reads them.
* A model client never switches to another provider on failure. It raises `GenerationError` and says what to do.
* Domain models are frozen and reject unknown fields.

**Conventions**

* Python 3.11 or newer, strict typing, 100 characters a line.
* Every module has a docstring that states its job. A new decision gets a [decision record](docs/adr/README.md).
* Tests mirror the package under `tests/unit/`. Mark costly ones `network`, `llm` or `slow`.
* Rich reads `[x]` in text as markup, so escape brackets in table cells.
* Do not run two commands at once against the same local Qdrant or DuckDB store.

**Evaluation runs**

* Local sampling uses `temperature=0, seed=0`. That does not guarantee the same answer on another version or
  machine, so record the model and environment.
* Report live model or serving checks separately from tests that use stand-ins.
