"""Compare grading rules v1 and v2 on a recorded run and write reports/grading_comparison.md.

    python scripts/regrade_saved_run.py

Needs the ingested fact store and the raw run under reports/runs/ (neither is in Git).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from finsight.config.settings import get_settings
from finsight.config.universe import load_universe
from finsight.evaluation.datasets import load_gold
from finsight.evaluation.regrade import regrade_run, render_comparison
from finsight.ingestion.xbrl.store import FactStore
from finsight.retrieval.query_analysis import QueryAnalyzer

DEFAULT_RUN = "20260923-053616-agent-ollama-test"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default=DEFAULT_RUN)
    parser.add_argument("--write", type=Path, default=Path("reports/grading_comparison.md"))
    args = parser.parse_args()
    settings = get_settings()
    gold = {e.id: e for e in load_gold(settings.eval_dir / "gold_v1.jsonl")}
    analyzer = QueryAnalyzer(load_universe(settings.configs_dir / "universe.yaml"))
    with FactStore(settings.fact_db_path) as facts:
        rows = regrade_run(settings.runs_dir / args.run, gold, facts, analyzer)
    model = next((r.answer.model for r in rows if r.answer and r.answer.model), "unknown")
    args.write.write_text(render_comparison(args.run, model, rows), encoding="utf-8")
    print(f"wrote {args.write}")


if __name__ == "__main__":
    main()
