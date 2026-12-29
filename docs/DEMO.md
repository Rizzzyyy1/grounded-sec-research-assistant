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

To check only the app in Chrome while fixing something, add `--browser`. That is not a release check.

It only reads your existing project, and it commits, merges and pushes nothing. Each run has its own folder
under `demo_check/runs/` with logs, screenshots, `SUMMARY.md` and a zip without personal paths. It runs the
checks GitHub runs, builds the data twice, exports exactly the files that would be published, installs that
copy from `requirements.txt` alone, opens the data with the DuckDB installed there, and visits the app in
Chrome three times in a row, on a desktop and on a phone. The build uses the same package versions as the release.

## Build and run by hand

```bash
python scripts/build_demo_bundle.py     # writes demo_data/ (needs the saved SEC files, indexes and run)
pip install -r requirements.txt
streamlit run streamlit_app.py
```

`demo_data/` holds public SEC data only. The builder parses the facts again from the saved SEC
responses, lists every filing they cite, leaves out local file paths, writes `manifest.json` with row counts and checksums, and stops if a
local path, personal email address or key is left in any file. `scripts/check_demo_data.py` checks the result.

## Deploy

**Live at <https://finsight-rizwan-ahmmed.streamlit.app>** since 28 December 2026, on Streamlit Community Cloud's free
plan. [What was checked on the live app](../reports/demo_verification.md#live-app). After every merge into `main`,
[reboot it](#after-a-merge).
On every pull request, GitHub installs the demo on Linux, runs `scripts/verify_demo.py` and prints its memory
use. **Read that number before merging.**

| Setting on <https://share.streamlit.io> | Value |
|---|---|
| Repository and branch | `Rizzzyyy1/grounded-sec-research-assistant`, `main` |
| Main file | `streamlit_app.py` |
| Python (Advanced settings) | 3.13 |
| Packages | `requirements.txt` in the repository root, exact versions |
| Settings file | `.streamlit/config.toml` |
| Data | `demo_data/` in the repository, 28 MB; nothing is downloaded |
| Secrets and environment variables | none; do not add any |

**Memory is the figure to watch.** On the live host the demo peaked at 604 MB on 29 December 2026, where the host
reported a limit of 3,221 MB. It peaked at 585 to 591 MB on GitHub's Linux machines and 531 to 537 MB on a Mac. Streamlit's
[published limits](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app) are about
690 MB guaranteed and 2.7 GB at most, and may change without notice. The guaranteed amount leaves
about 85 MB to spare, and many visitors at once were not tested. An app without visitors goes to sleep, so the first
visit after a quiet day takes longer.

Choose Python 3.13 by hand: the site offers a newer version first.

### After a merge

**Reboot the app: "Manage app", the three dots, "Reboot app".** Streamlit fetches the new files by itself but keeps
the old modules in memory. On 29 December 2026 that left new pages calling old code, and the evaluation page failed
until a reboot, which took about a minute. Then open every page once, ask the
first example question (the answer should say 32.9%), open one SEC link, and try it on a phone. The browser checks
also run against the live app, using the address that serves the pages directly:

```bash
python scripts/browser_check.py "https://finsight-rizwan-ahmmed.streamlit.app/~/+/" --out demo_check/live
```

### Memory in the server log

The app writes its memory use to the private log ("Manage app", only for people who can edit the repository):
at `start`, when `ready`, and at each `new peak` at least 10 MB higher. Each line has `now_mb`, `peak_mb` and
`limit_mb`, which is what the host allows if it says so. The log holds numbers only: no questions and nothing
about visitors (`core/memory.py`). Addresses the pages request from the API are kept out of the log too, because
they contain search words. The log is the only measurement of the
host itself.

### If something goes wrong

* **"Oh no" or a resource message:** open "Manage app" and read the log. Reboot once. If it returns, delete the
  app and keep the demo local until memory use is lower.
* **Undo a release:** `git revert -m 1 <merge commit>` on `main` and push. The app rebuilds by itself.
* **Take it down:** delete the app on share.streamlit.io. The repository is not affected.
