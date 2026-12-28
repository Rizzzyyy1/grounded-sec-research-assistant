#!/bin/bash
# Build and test the public demo with its real dependencies. Works on macOS and Linux.
#
#   bash scripts/verify_demo_mac.sh                      data comes from ~/Projects/finsight
#   FINSIGHT_SOURCE=/path/to/finsight bash scripts/verify_demo_mac.sh
#   bash scripts/verify_demo_mac.sh --browser            only the app in Chrome, three times over;
#                                                        for troubleshooting, not for a release
#   FINSIGHT_NO_OPEN=1 bash scripts/verify_demo_mac.sh   do not leave the app open at the end
#
# What it does not do: it never writes to the source folder, never commits, merges, pushes or
# deletes earlier results, and never changes your own Python environment. Each run gets its own
# folder under demo_check/runs/. Packages go into .venv-demo and .venv-deploy here.
set -u
cd "$(dirname "$0")/.." || exit 1
REPO="$PWD"
SOURCE="${FINSIGHT_SOURCE:-$HOME/Projects/finsight}"
RECORDED="20260923-053616-agent-ollama-test"
RUN="$REPO/demo_check/runs/$(date +%Y%m%d-%H%M%S)"
RELEASE="$RUN/release"
mkdir -p "$RUN"
unset ANTHROPIC_API_KEY
FULL=1
if [ "${1:-}" = "--browser" ]; then
  FULL=""
  echo browser > "$RUN/mode.txt"
fi
APP=""
FAILED=0
TOOLS="$REPO/.venv-demo/bin"

tidy() {
  [ -n "$APP" ] && kill "$APP" 2> /dev/null
  rm -rf "$RELEASE" "$RUN/build_1" "$RUN/build_2" # copies made by this run only
}
trap tidy EXIT
trap 'exit 130' INT TERM

record() { printf '%-9s %s\n' "$1" "$2" | tee -a "$RUN/results.txt"; }

step() { # step <log name> <description> <command...>
  local log="$RUN/$1.log" what="$2" started=$SECONDS
  shift 2
  printf '\n-- %s ...\n' "$what"
  if "$@" > "$log" 2>&1; then
    record PASS "$what ($((SECONDS - started)) s)"
  else
    record FAIL "$what (see $(basename "$log"))"
    tail -n 15 "$log"
    FAILED=$((FAILED + 1))
    return 1
  fi
}

report() { # the summary is written whatever happened, and decides the exit code
  echo
  echo "================ SUMMARY ================"
  if [ -x "$TOOLS/python" ]; then
    "$TOOLS/python" "$REPO/scripts/summarize_checks.py" "$RUN" || FAILED=$((FAILED + 1))
  else
    cat "$RUN/results.txt"
  fi
  echo "Results: $RUN"
}

stop() { # a failure that makes every later check meaningless
  record STOPPED "$1"
  FAILED=$((FAILED + 1))
  report
  exit 1
}

# ---------------------------------------------------------------- 1. What this needs
for tool in git curl; do
  command -v "$tool" > /dev/null 2>&1 || stop "$tool is missing. On a Mac, run: xcode-select --install"
done
free_mb=$(df -Pm "$REPO" | awk 'NR==2 {print $4}')
[ "$free_mb" -ge 4000 ] || stop "about 4 GB of free disk space is needed; $free_mb MB is free"
for needed in data/processed/facts.duckdb data/processed/chunks.parquet data/indexes/bm25/ids.json \
  data/raw/http_cache "reports/runs/$RECORDED/results.jsonl"; do
  [ -e "$SOURCE/$needed" ] || stop "missing $SOURCE/$needed; set FINSIGHT_SOURCE to your project folder"
done
PY=""
for candidate in python3.13 "$SOURCE/.venv/bin/python" python3.12 python3; do
  if command -v "$candidate" > /dev/null 2>&1 &&
    "$candidate" -c 'import sys; sys.exit(not (3, 12) <= sys.version_info[:2] <= (3, 13))' 2> /dev/null; then
    PY="$candidate"
    break
  fi
done
[ -n "$PY" ] || stop "Python 3.12 or 3.13 is needed; neither was found. See https://www.python.org/downloads"
{
  echo "FinSight verification, $(date '+%Y-%m-%d %H:%M %Z')"
  echo "Commit $(git log -1 --format='%h %s')"
  echo "Uncommitted changes: $(git status --porcelain | wc -l | tr -d ' ')"
  echo "$("$PY" --version), $(uname -sm)"
} | tee "$RUN/environment.txt"
git -C "$SOURCE" status --porcelain > "$RUN/source_before.txt" 2>&1

# ---------------------------------------------------------------- 2. Packages
[ -x "$TOOLS/python" ] || step 01_venv "Create a separate environment" "$PY" -m venv .venv-demo ||
  stop "the environment could not be created"
PLAIN_PATH="$PATH"
export PATH="$TOOLS:$PLAIN_PATH"
# The versions the published app will run on are used here too, so what is built can be read there.
grep '==' requirements.txt > "$RUN/pins.txt"
right_versions() { # read from the files, because an installed copy can describe an older checkout
  python - "$RUN/pins.txt" <<'EOF' && python -m pip check
import importlib.metadata as m
import pathlib
import sys
import tomllib

import finsight
from packaging.requirements import Requirement

project = tomllib.loads(pathlib.Path("pyproject.toml").read_text())["project"]
wanted = [*project["dependencies"], "playwright"]
for extra in ("dev", "data", "ml", "llm", "api", "ui"):
    wanted += project["optional-dependencies"][extra]
wanted += pathlib.Path(sys.argv[1]).read_text().split()
wrong = []
for need in map(Requirement, wanted):
    try:
        have = m.version(need.name)
    except m.PackageNotFoundError:
        have = None
    if have is None or not need.specifier.contains(have, prereleases=True):
        wrong.append(f"{need}: {have or 'missing'}")
print("\n".join(wrong) or "All packages are at the wanted versions.")
here = pathlib.Path("src/finsight").resolve()
sys.exit(bool(wrong) or pathlib.Path(finsight.__file__).resolve().parent != here)
EOF
}
if right_versions > "$RUN/02_versions.log" 2>&1; then
  record PASS "Packages from the earlier run are at the wanted versions and were reused"
else
  step 02_install "Install packages at the versions the release uses" \
    python -m pip install --require-virtualenv --disable-pip-version-check \
    -c "$RUN/pins.txt" -e ".[dev,data,ml,llm,api,ui]" playwright ||
    stop "packages could not be installed. Check the internet connection, then run this again"
  step 02b_versions "Development and release use the same versions" right_versions ||
    stop "the installed versions still differ from the release"
fi
python -m pip freeze > "$RUN/packages.txt" 2> /dev/null

if [ -z "$FULL" ]; then
  [ -f demo_data/facts.duckdb ] || stop "there is no demo_data yet. Run this without --browser first"
else
# ---------------------------------------------------------------- 3. Code checks, as GitHub runs them
if ruff format --check . > "$RUN/03_format.log" 2>&1; then
  record PASS "Formatting (ruff format)"
else
  ruff format --diff . > "$RUN/formatting.patch" 2>> "$RUN/03_format.log"
  record FAIL "Formatting differs. Nothing was changed; the proposed change is in formatting.patch"
  FAILED=$((FAILED + 1))
fi
step 04_lint "Lint (ruff)" ruff check .
step 05_types "Types (mypy strict)" mypy
step 06_layers "Architecture rules (import-linter)" lint-imports
run_tests() { # after the data is built, so the published-figure tests have something to read
  step 07_tests "Test suite (pytest)" python -m pytest -m "not network and not llm and not slow" \
    --cov --cov-report=term --junitxml="$RUN/tests.xml"
  python -m pytest --collect-only -q -m "network or llm or slow" > "$RUN/07b_left_out.log" 2>&1
}

# ---------------------------------------------------------------- 4. Data
if [ "$SOURCE" != "$REPO" ]; then
  mkdir -p data/processed data/indexes reports/runs
  cp "$SOURCE/data/processed/facts.duckdb" "$SOURCE/data/processed/chunks.parquet" data/processed/ &&
    cp -R "$SOURCE/data/indexes/bm25" data/indexes/ &&
    cp -R "$SOURCE/reports/runs/$RECORDED" reports/runs/ || stop "the source data could not be copied"
fi
CACHE="$SOURCE/data/raw/http_cache"
step 08_build "Build the clean demo data from the saved SEC files" \
  python scripts/build_demo_bundle.py --out "$RUN/build_1" --sec-cache "$CACHE" ||
  { run_tests; stop "no demo data"; }
step 09_rebuild "Build it a second time" \
  python scripts/build_demo_bundle.py --out "$RUN/build_2" --sec-cache "$CACHE"
step 10_data "Demo data: integrity, sources, privacy, same result twice" \
  python scripts/check_demo_data.py --bundle "$RUN/build_1" --rebuilt "$RUN/build_2" --out "$RUN/data.json" ||
  { run_tests; stop "the demo data is not fit to publish"; }
step 10a_filings "Every annual figure since 2021 is in the SEC filing it cites" \
  python scripts/reconcile_filings.py --before data/processed/facts.duckdb --bundle "$RUN/build_1" \
  --cache "$CACHE" --out "$RUN/filing_reconciliation.md"
if [ ! -d demo_data ]; then
  cp -R "$RUN/build_1" demo_data
elif ! python scripts/check_demo_data.py --rebuilt "$RUN/build_1" > "$RUN/10b_existing.log" 2>&1; then
  mv demo_data "$RUN/previous_demo_data"
  cp -R "$RUN/build_1" demo_data
  record NOTE "demo_data from an earlier run was replaced; the old copy is in previous_demo_data"
fi
if [ "$SOURCE" != "$REPO" ]; then
  cp demo_data/facts.duckdb data/processed/facts.duckdb # this copy only: the corrected figures
fi
run_tests
step 11b_references "Reference answers recalculated from the saved SEC files" \
  bash -c 'python scripts/make_financial_check.py --cache "$1" --out "$2" &&
    for v in v1 v2; do cmp "$2/financial_check_$v.jsonl" "data/eval/financial_check_$v.jsonl" || exit 1; done' \
  _ "$CACHE" "$RUN"
step 12_regrade "Re-grade the recorded AI answers; same result as the committed report" \
  bash -c 'cp reports/grading_comparison.md "$1/committed.md" && python scripts/regrade_saved_run.py &&
    cmp "$1/committed.md" reports/grading_comparison.md; code=$?
    cp "$1/committed.md" reports/grading_comparison.md; exit $code' _ "$RUN"
fi

# ---------------------------------------------------------------- 5. Exactly what would be published
# Tracked files plus demo_data, exported through a throwaway index: ignored files cannot slip in,
# and nothing in this repository's own index or history changes.
export_release() {
  mkdir -p "$RELEASE" || return 1
  cp "$(git rev-parse --git-dir)/index" "$RUN/index" || return 1
  GIT_INDEX_FILE="$RUN/index" git add demo_data &&
    GIT_INDEX_FILE="$RUN/index" git checkout-index -a --prefix="$RELEASE/" &&
    diff -r demo_data "$RELEASE/demo_data" && (cd "$RELEASE" && find . -type f | sort) > "$RUN/release_files.txt"
  local code=$?
  rm -f "$RUN/index"
  return $code
}
step 13_release "Export a clean copy of the release" export_release || stop "the release copy is incomplete"
leaks() { ! grep -rIlE "/Users/[a-z]|sk-ant-[A-Za-z0-9]{10}|gh[pous]_[A-Za-z0-9]{30}" "$RELEASE" --exclude-dir=tests --exclude-dir=scripts; }
step 13b_leaks "No personal paths or keys in the release" leaks
cd "$RELEASE" || stop "the release copy is missing"
[ -x "$REPO/.venv-deploy/bin/python" ] || "$PY" -m venv "$REPO/.venv-deploy"
export PATH="$REPO/.venv-deploy/bin:$PLAIN_PATH"
step 14_deploy "Clean copy: install from requirements.txt only" \
  python -m pip install --require-virtualenv --disable-pip-version-check -r requirements.txt ||
  stop "the demo cannot be installed from requirements.txt"
step 14b_database "Clean copy: its own DuckDB can open the published database" \
  python scripts/check_database.py demo_data/facts.duckdb --requirements requirements.txt ||
  stop "the published database does not open in the released app"
if [ -n "$FULL" ]; then
  step 15_demo "Clean copy: 109 financial questions, 140 others, every page, benchmark" \
    env -u FINSIGHT_SOURCE python scripts/verify_demo.py --out "$RUN"
fi

PORT="${FINSIGHT_DEMO_PORT:-8599}"
while curl -s -o /dev/null --max-time 2 "http://localhost:$PORT/"; do PORT=$((PORT + 1)); done
streamlit run streamlit_app.py --server.port "$PORT" --server.headless true \
  --browser.gatherUsageStats false > "$RUN/16_streamlit.log" 2>&1 &
APP=$!
healthy() {
  for _ in $(seq 60); do
    kill -0 "$APP" 2> /dev/null || return 1
    curl -fsS "http://localhost:$PORT/_stcore/health" && return 0
    sleep 1
  done
  return 1
}
if step 17_health "Clean copy: the app starts on a free port ($PORT)" healthy; then
  if [ -d "/Applications/Google Chrome.app" ] || command -v google-chrome > /dev/null 2>&1 ||
    "$TOOLS/python" -m playwright install chromium > "$RUN/18_chromium.log" 2>&1; then
    step 18_browser "Chrome: three complete visits, desktop and phone, with screenshots" \
      "$TOOLS/python" scripts/browser_check.py "http://localhost:$PORT" --out "$RUN/screens" --repeat 3
  else
    record "NOT RUN" "Chrome: no browser could be installed"
  fi
  if grep -q "Traceback" "$RUN/16_streamlit.log"; then
    record FAIL "The app logged an exception (see 16_streamlit.log)"
    FAILED=$((FAILED + 1))
  else
    record PASS "The app logged no exceptions"
  fi
fi
cd "$REPO" || exit 1

# ---------------------------------------------------------------- 6. Results
git -C "$SOURCE" status --porcelain > "$RUN/source_after.txt" 2>&1
if cmp -s "$RUN/source_before.txt" "$RUN/source_after.txt"; then
  record PASS "Your original project is unchanged"
else
  record FAIL "The original project changed during the run (compare source_before.txt and source_after.txt)"
  FAILED=$((FAILED + 1))
fi
echo "RUN COMPLETE" >> "$RUN/results.txt"
report
if [ -z "${FINSIGHT_NO_OPEN:-}" ] && [ -n "$APP" ] && kill -0 "$APP" 2> /dev/null; then
  echo
  echo "The demo is open at http://localhost:$PORT  -  press Control-C here to stop it."
  command -v open > /dev/null 2>&1 && open "http://localhost:$PORT"
  wait "$APP"
fi
[ "$FAILED" -eq 0 ]
