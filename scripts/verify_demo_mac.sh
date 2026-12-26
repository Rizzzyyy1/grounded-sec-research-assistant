#!/bin/bash
# Build, test and open the public demo with its real dependencies. Works on macOS and Linux.
#
#   bash scripts/verify_demo_mac.sh                      data comes from ~/Projects/finsight
#   FINSIGHT_SOURCE=/path/to/finsight bash scripts/verify_demo_mac.sh
#   FINSIGHT_NO_OPEN=1 bash scripts/verify_demo_mac.sh   run the checks, do not open the app
#
# The source folder is only read. Packages go into .venv-demo here, never into your own
# environment. Nothing is pushed, published or paid for.
set -u
cd "$(dirname "$0")/.." || exit 1
REPO="$PWD"
SOURCE="${FINSIGHT_SOURCE:-$HOME/Projects/finsight}"
RUN="20260923-053616-agent-ollama-test"
LOGS="$REPO/demo_check"
PORT="${FINSIGHT_DEMO_PORT:-8599}"
mkdir -p "$LOGS"
: > "$LOGS/results.txt"
unset ANTHROPIC_API_KEY
FAILED=0

record() { printf '%-9s %s\n' "$1" "$2" | tee -a "$LOGS/results.txt"; }

step() { # step <log name> <description> <command...>
  local log="$LOGS/$1.log" what="$2"
  shift 2
  printf '\n-- %s ...\n' "$what"
  if "$@" > "$log" 2>&1; then
    record PASS "$what"
  else
    record FAIL "$what (see demo_check/$(basename "$log"))"
    tail -n 15 "$log"
    FAILED=$((FAILED + 1))
    return 1
  fi
}

stop() { record STOPPED "$1"; echo; echo "Logs: $LOGS"; exit 1; }

# ---------------------------------------------------------------- 1. Python and packages
PY=""
for candidate in python3.13 python3.12 python3.11 python3 "$SOURCE/.venv/bin/python"; do
  if command -v "$candidate" > /dev/null 2>&1 &&
    "$candidate" -c 'import sys; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, 13))' 2> /dev/null; then
    PY="$candidate"
    break
  fi
done
[ -n "$PY" ] || stop "Python 3.11, 3.12 or 3.13 is needed; none was found"
echo "Using $("$PY" --version)"
[ -x .venv-demo/bin/python ] || step 01_venv "Create a separate environment" "$PY" -m venv .venv-demo ||
  stop "the environment could not be created"
export PATH="$REPO/.venv-demo/bin:$PATH"
step 02_install "Install packages (a few minutes the first time)" \
  python -m pip install --disable-pip-version-check -e ".[dev,data,ml,llm,api,ui]" "streamlit>=1.46,<1.50" ||
  stop "packages could not be installed; check the internet connection and run this again"
python -m pip freeze > "$LOGS/packages.txt" 2> /dev/null

# ---------------------------------------------------------------- 2. Code checks
step 03_lint "Lint (ruff)" ruff check .
if ! step 04_format "Formatting (ruff format)" ruff format --check .; then
  ruff format . > /dev/null 2>&1
  git diff > "$LOGS/formatting.patch"
  echo "Formatting was applied to this copy; the change is in demo_check/formatting.patch"
fi
step 05_types "Types (mypy strict)" mypy
step 06_layers "Architecture rules (import-linter)" lint-imports
step 07_tests "Tests without real data (pytest)" \
  python -m pytest -q -m "not network and not llm and not slow"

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
step 08_bundle "Build the clean demo data" python scripts/build_demo_bundle.py || stop "no demo data"
step 09_published "Compare 14 figures with published annual reports" \
  python -m pytest -q tests/integration/test_published_figures.py
step 10_regrade "Re-grade the recorded AI answers" python scripts/regrade_saved_run.py
step 11_same_grades "Re-grading matches the committed report" git diff --exit-code -- reports/grading_comparison.md

# ---------------------------------------------------------------- 4. The app itself
step 12_demo "Ask real questions and open every page" python scripts/verify_demo.py --out "$LOGS"
grep -E '"(startup|median|slowest|peak|demo_data|passed)' "$LOGS/12_demo.log"

streamlit run streamlit_app.py --server.port "$PORT" --server.headless true \
  --browser.gatherUsageStats false > "$LOGS/13_streamlit.log" 2>&1 &
APP=$!
trap 'kill $APP 2> /dev/null' EXIT
healthy() {
  for _ in $(seq 60); do
    kill -0 "$APP" 2> /dev/null || return 1
    curl -fsS "http://localhost:$PORT/_stcore/health" && return 0
    sleep 1
  done
  return 1
}
step 14_health "The app starts and responds" healthy

echo
echo "================ RESULTS ================"
cat "$LOGS/results.txt"
echo "Logs: $LOGS"
[ "$FAILED" -eq 0 ] && echo "All checks passed." || echo "$FAILED check(s) failed."
if [ -z "${FINSIGHT_NO_OPEN:-}" ] && kill -0 "$APP" 2> /dev/null; then
  echo
  echo "The demo is at http://localhost:$PORT  -  press Control-C here to stop it."
  command -v open > /dev/null 2>&1 && open "http://localhost:$PORT"
  wait "$APP"
fi
[ "$FAILED" -eq 0 ]
