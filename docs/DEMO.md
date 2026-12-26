# Public demo

A free, no-secrets deployment for Streamlit Community Cloud. Rationale: [ADR-0013](adr/0013-self-contained-public-demo.md).

| Part | In the demo |
|---|---|
| Figures, ratios, comparisons | Live: the same XBRL tool router and API as `finsight serve` |
| Text questions | Live, but BM25 only and extractive (quotes passages; no LLM) |
| LLM agent answers | **Saved** from one recorded `llama3.2:3b` run, all questions, failures included |

The published retrieval and accuracy results were measured on the hybrid configuration, not on this
demo configuration.

## Build and run locally

```bash
python scripts/build_demo_bundle.py     # writes demo_data/ (needs the ingested data and indexes)
pip install -r requirements.txt
streamlit run streamlit_app.py
```

The bundle holds public SEC data only. The script rebuilds the fact database without the local file
paths recorded during ingestion, and stops if it finds one anywhere in the output.

## Deploy

On <https://share.streamlit.io>, create an app from this repository with main file
`streamlit_app.py` and Python 3.12. No secrets are needed, and none should be added.
