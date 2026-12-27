# Public demo

One Streamlit process with no API key and no running cost. Rationale: [ADR-0013](adr/0013-self-contained-public-demo.md).

| Label in the app | What it is |
|---|---|
| LIVE FINANCIAL CALCULATIONS | Figures, ratios, growth and comparisons from SEC data, worked out by tested code |
| LIVE KEYWORD DOCUMENT SEARCH | Sentences quoted from 60 annual reports by BM25 search; no AI model |
| RECORDED AI RESPONSES | All 49 answers of one `llama3.2:3b` run, re-graded, failures included |

The search is weaker than the full system: recall@8 is 0.897 on dev questions and 0.533 on test
companies, against 0.897 and 0.567 for hybrid search ([summary](../reports/evaluation_summary.md)).

## Check everything on a Mac, in one command

```bash
bash scripts/verify_demo_mac.sh
```

It only reads your existing data. It runs the checks GitHub runs, builds `demo_data/` twice to confirm the
result is the same, then clones the project afresh, installs `requirements.txt` alone and uses the app in
Chrome. Logs and screenshots go to `demo_check/`. The finished data is committed locally, not pushed.

## Build and run by hand

```bash
python scripts/build_demo_bundle.py     # writes demo_data/ (needs the ingested data, indexes and run)
pip install -r requirements.txt
streamlit run streamlit_app.py
```

`demo_data/` holds public SEC data only. The builder recalculates the fact database from the reported
values, leaves out local file paths, writes `manifest.json` with row counts and checksums, and stops if a
local path, personal email address or key is left in any file. `scripts/check_demo_data.py` checks the result.

## Deploy

On <https://share.streamlit.io>, create an app from this repository with main file `streamlit_app.py`
and Python 3.13. No secrets are needed, and none should be added. To take it down, delete the app
there. To undo a release, revert the merge commit; the app redeploys from the branch.
