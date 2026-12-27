#!/bin/bash
# Build, test and open the public demo with its real dependencies. Works on macOS and Linux.
#
#   bash scripts/verify_demo_mac.sh                      data comes from ~/Projects/finsight
#   FINSIGHT_SOURCE=/path/to/finsight bash scripts/verify_demo_mac.sh
#   FINSIGHT_NO_OPEN=1 bash scripts/verify_demo_mac.sh   run the checks, do not leave the app open
#
# The source folder is only read. Packages go into two environments inside this folder, never into
# your own. The demo data is committed to this local copy. Nothing is pushed, published or paid for.
set -u
cd "$(dirname "$0")/.." || exit 1
REPO="$PWD"
SOURCE="${FINSIGHT_SOURCE:-$HOME/Projects/finsight}"
RUN="20260923-053616-agent-ollama-test"
LOGS="$REPO/demo_check"
PORT="${FINSIGHT_DEMO_PORT:-8599}"
FRESH="$LOGS/fresh_clone"
rm -rf "$LOGS"
mkdir -p "$LOGS"
unset ANTHROPIC_API_KEY
FAILED=0
APP=""
trap '[ -n "$APP" ] && kill "$APP" 2> /dev/null' EXIT

record() { printf '%-9s %s\n' "$1" "$2" | tee -a "$LOGS/results.txt"; }

step() { # step <log name> <description> <command...>
  local log="$LOGS/$1.log" what="$2" started=$SECONDS
  shift 2
  printf '\n-- %s ...\n' "$what"
  if "$@" > "$log" 2>&1; then
    record PASS "$what ($((SECONDS - started)) s)"
  else
    record FAIL "$what (see demo_check/$(basename "$log"))"
    tail -n 15 "$log"
    FAILED=$((FAILED + 1))
    return 1
  fi
}

stop() {
  record STOPPED "$1"
  echo "Logs: $LOGS"
  exit 1
}

# ---------------------------------------------------------------- 1. Python and packages
PY=""
for candidate in python3.13 "$SOURCE/.venv/bin/python" python3.12 python3; do
  if command -v "$candidate" > /dev/null 2>&1 &&
    "$candidate" -c 'import sys; sys.exit(not (3, 12) <= sys.version_info[:2] <= (3, 13))' 2> /dev/null; then
    PY="$candidate"
    break
  fi
done
[ -n "$PY" ] || stop "Python 3.12 or 3.13 is needed; neither was found"
echo "Using $("$PY" --version)"
[ -x .venv-demo/bin/python ] || step 01_venv "Create a separate environment" "$PY" -m venv .venv-demo ||
  stop "the environment could not be created"
TOOLS="$REPO/.venv-demo/bin"
PLAIN_PATH="$PATH"
export PATH="$TOOLS:$PLAIN_PATH"
step 02_install "Install packages (a few minutes the first time)" \
  python -m pip install --disable-pip-version-check -e ".[dev,data,ml,llm,api,ui]" playwright ||
  stop "packages could not be installed; check the internet connection and run this again"
python -m pip freeze > "$LOGS/packages.txt" 2> /dev/null

# ---------------------------------------------------------------- 2. Code checks, as GitHub runs them
if ! ruff format --check . > "$LOGS/03_format.log" 2>&1; then
  ruff format . >> "$LOGS/03_format.log" 2>&1
  git diff > "$LOGS/formatting.patch"
  git commit -qam "Apply ruff format" -m "Co-Authored-By: Claude <noreply@anthropic.com>"
  record FIXED "Formatting: applied and committed here (demo_check/formatting.patch)"
fi
step 04_lint "Lint (ruff)" ruff check .
step 05_types "Types (mypy strict)" mypy
step 06_layers "Architecture rules (import-linter)" lint-imports
step 07_tests "Test suite (pytest)" python -m pytest -m "not network and not llm and not slow" \
  --cov --cov-report=term --junitxml="$LOGS/tests.xml"

# ---------------------------------------------------------------- 3. Data
if [ "$SOURCE" != "$REPO" ]; then
  for needed in data/processed/facts.duckdb data/processed/chunks.parquet data/indexes/bm25/ids.json \
    "reports/runs/$RUN/results.jsonl"; do
    [ -f "$SOURCE/$needed" ] || stop "missing $SOURCE/$needed; set FINSIGHT_SOURCE to your project folder"
  done
  mkdir -p data/processed data/indexes reports/runs
  cp "$SOURCE/data/processed/facts.duckdb" "$SOURCE/data/processed/chunks.parquet" data/processed/ &&
    cp -R "$SOURCE/data/indexes/bm25" data/indexes/ &&
    cp -R "$SOURCE/reports/runs/$RUN" reports/runs/ || stop "the source data could not be copied"
fi
step 08_build "Build the clean demo data" python scripts/build_demo_bundle.py --out "$LOGS/build_1" ||
  stop "no demo data"
step 09_rebuild "Build it a second time" python scripts/build_demo_bundle.py --out "$LOGS/build_2"
step 10_data "Demo data: integrity, sources, privacy, same result twice" \
  python scripts/check_demo_data.py --bundle "$LOGS/build_1" --rebuilt "$LOGS/build_2" --out "$LOGS/data.json"
if ! python scripts/check_demo_data.py --rebuilt "$LOGS/build_1" > /dev/null 2>&1; then
  rm -rf demo_data
  cp -R "$LOGS/build_1" demo_data
fi
rm -rf "$LOGS/build_1" "$LOGS/build_2"
cp demo_data/facts.duckdb data/processed/facts.duckdb # the working copy here, with the loader fix
step 11_published "14 figures from published annual reports" \
  python -m pytest -q tests/integration/test_published_figures.py --junitxml="$LOGS/published.xml"
step 12_regrade "Re-grade the recorded AI answers" python scripts/regrade_saved_run.py
step 13_same_grades "Re-grading matches the committed report" git diff --exit-code -- reports/grading_comparison.md
git add demo_data
git diff --cached --quiet ||
  git commit -qm "Add demo data built from public SEC filings" -m "Co-Authored-By: Claude <noreply@anthropic.com>"

# ---------------------------------------------------------------- 4. A fresh clone, as a host sees it
git clone -q "$REPO" "$FRESH" || stop "the project could not be cloned"
cd "$FRESH" || exit 1
[ -x "$REPO/.venv-deploy/bin/python" ] || "$PY" -m venv "$REPO/.venv-deploy"
export PATH="$REPO/.venv-deploy/bin:$PLAIN_PATH"
step 14_deploy "Fresh clone: install from requirements.txt only" \
  python -m pip install --disable-pip-version-check -r requirements.txt
step 15_demo "Fresh clone: real questions, 48 financial checks, every page" \
  python scripts/verify_demo.py --out "$LOGS"
grep -E '"(startup|median|slowest|peak|demo_data|financial|passed)' "$LOGS/15_demo.log"

streamlit run streamlit_app.py --server.port "$PORT" --server.headless true \
  --browser.gatherUsageStats false > "$LOGS/16_streamlit.log" 2>&1 &
APP=$!
healthy() {
  for _ in $(seq 60); do
    kill -0 "$APP" 2> /dev/null || return 1
    curl -fsS "http://localhost:$PORT/_stcore/health" && return 0
    sleep 1
  done
  return 1
}
step 17_health "Fresh clone: the app starts and responds" healthy
if [ -d "/Applications/Google Chrome.app" ] || command -v google-chrome > /dev/null 2>&1 ||
  "$TOOLS/python" -m playwright install chromium > "$LOGS/18_chromium.log" 2>&1; then
  step 18_browser "Chrome: use the app, check every page, take screenshots" \
    "$TOOLS/python" scripts/browser_check.py "http://localhost:$PORT" --out "$LOGS/screens"
else
  record "NOT RUN" "Chrome: no browser could be installed"
fi

# ---------------------------------------------------------------- 5. Results
{
  echo "FinSight demo check, $(date '+%Y-%m-%d %H:%M')"
  echo "Commit: $(git -C "$REPO" log -1 --format='%h %s')"
  echo
  cat "$LOGS/results.txt"
  echo
  grep -hE '^(=+ .*(passed|failed).* =+|TOTAL )' "$LOGS/07_tests.log" "$LOGS/11_published.log"
  echo "App errors logged: $(grep -c 'Traceback' "$LOGS/16_streamlit.log")"
} > "$LOGS/summary.txt"
echo
echo "================ RESULTS ================"
cat "$LOGS/summary.txt"
echo
echo "Logs and screenshots: $LOGS"
[ "$FAILED" -eq 0 ] && echo "All checks passed." || echo "$FAILED check(s) failed."
if [ -z "${FINSIGHT_NO_OPEN:-}" ] && kill -0 "$APP" 2> /dev/null; then
  echo
  echo "The demo is at http://localhost:$PORT  -  press Control-C here to stop it."
  command -v open > /dev/null 2>&1 && open "http://localhost:$PORT"
  wait "$APP"
fi
[ "$FAILED" -eq 0 ]
