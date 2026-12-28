# Setup and troubleshooting

The public demo needs only the commands in the [README](../README.md#run-it). This page is for the full
version: your own SEC download, hybrid search and a local AI model. It needs Python 3.11 or newer
(developed on 3.13).

## Install and build the data

```bash
git clone https://github.com/Rizzzyyy1/grounded-sec-research-assistant.git
cd grounded-sec-research-assistant
make install-all                       # virtual environment and every extra
source .venv/bin/activate
cp .env.example .env                   # set FINSIGHT_SEC__USER_AGENT to your name and email

finsight ingest                        # 60 annual reports and the structured data (about 30 s, then cached)
finsight process                       # split into passages (about 20 s)
finsight index                         # embed 23,221 passages (about 35 min on an M1; can be resumed)
finsight serve &  finsight ui          # API on port 8000, app on port 8501
```

The SEC asks automated clients to say who they are, so ingestion needs a contact email.

## Add the local AI model (free)

```bash
brew install ollama && brew services start ollama && ollama pull llama3.2:3b   # about 2 GB
finsight doctor
finsight ask "What was Apple's revenue in fiscal 2024?" --llm ollama --system agent
finsight serve --llm ollama &  finsight ui
```

Choose mode "agent" on the question page. With an Anthropic key, `--llm claude` uses the same code, but it has
never been run and it costs money. A failure never switches to another provider.

## Evaluate

```bash
finsight eval gold                                        # build the 147-question set
finsight eval run --system router --split test
finsight eval run --system agent --llm ollama --split test --workers 1
```

`python scripts/collect_results.py --readme` rebuilds the result tables. It needs your own files in
`reports/runs/`; without them it would replace published results with blanks, so it stops.

## Docker

`docker compose up --build` starts the API, the app and a Qdrant server. `make docker-smoke` checks them. It
was run live with a local model. Building the full index inside a container was only tried with 200 passages.

Use `docker compose ps` to see which port the app has. To move ports, set `FINSIGHT_UI_PORT` and
`FINSIGHT_API_PORT` in `.env`. A reply on port 8501 can come from another project; FinSight's own
`/readyz` shows `index_chunks` and `llm_provider`.

## Troubleshooting

| What you see | Cause and fix |
|---|---|
| `demo_data` is missing or a checksum differs | The clone is incomplete. Run `git status`, then `git checkout -- demo_data` |
| DuckDB says the file has an unsupported version | A DuckDB 2 file in DuckDB 1. Use the versions in `requirements.txt`; `python scripts/check_database.py demo_data/facts.duckdb` checks it |
| `pip install -r requirements.txt` finds no matching version | Wrong Python. The demo's exact versions are for 3.13 |
| Ingestion stops and asks for a User-Agent | Set `FINSIGHT_SEC__USER_AGENT` in `.env` |
| A figure differs from the published demo | The database may predate the December 2026 data fixes. Run `finsight ingest` again |
| "No filing link" beside an old figure | Expected for 118 figures from before fiscal 2021 |
| Ollama is unreachable or the model is missing | Run `finsight doctor`, then `ollama pull llama3.2:3b` |
| Answers are slow with the local model | Expected. The recorded median was about 14 seconds |
| Two FinSight commands fail together with a lock error | Local Qdrant and DuckDB allow one process at a time. Stop the server first |
| "Too many requests" (429) | The API limits each visitor. The default is 30 a minute; raise `FINSIGHT_API_RATE_LIMIT` for local tests |
| The hosted demo shows "Oh no" or a resource message | See [DEMO](DEMO.md#if-something-goes-wrong) |
