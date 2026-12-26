"""Ingestion CLI: `python -m ingestion.cli run [--boards ... --remotive --arbeitnow --jobicy]`.

Live pulls are opt-in (env vars or flags); nothing here runs in CI or in the
default zero-config boot path. Phase 5 adds an optional Postgres sink
(--pg-sink / JOBIQ_DATABASE_URL): after a pass, deduplicated records are
upserted with first_seen provenance (ingestion/postgres_sink.py).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser(prog="rolerank-ingestion")
    sub = ap.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="Run one ingestion pass")
    run.add_argument("--boards", default="", help="comma list of Greenhouse boards")
    run.add_argument("--remotive", action="store_true", help="poll Remotive (respect ≤4 calls/day)")
    run.add_argument("--arbeitnow", action="store_true", help="poll Arbeitnow")
    run.add_argument("--jobicy", action="store_true", help="poll Jobicy")
    run.add_argument("--max-per-source", type=int, default=50, help="cap records kept per source")
    run.add_argument("--out", default="data/processed", type=Path, help="where to write live_jobs.jsonl")
    run.add_argument("--write-report", default="", help="dir for run reports (e.g. reports/ingestion_runs)")
    run.add_argument("--pg-sink", action="store_true",
                    help="upsert results into Postgres (needs JOBIQ_DATABASE_URL)")
    run.add_argument("--pg-sink-snapshot", default=None, type=Path,
                    help="seed a database from a committed snapshot file instead of a live pull")

    args = ap.parse_args()
    if args.cmd == "run":
        from .pipeline import run_ingestion, write_records, write_report

        boards = [b.strip() for b in (args.boards or os.environ.get("GREENHOUSE_BOARDS", "")).split(",") if b.strip()]
        remotive = args.remotive or os.environ.get("REMOTIVE_FETCH", "0") == "1"
        arbeitnow = args.arbeitnow or os.environ.get("ARBEITNOW_FETCH", "0") == "1"
        jobicy = args.jobicy or os.environ.get("JOBICY_FETCH", "0") == "1"

        database_url = os.environ.get("JOBIQ_DATABASE_URL", "")

        # Seeding path: upsert a committed snapshot (fixture-mode friendly,
        # no network) — used by tests and by the first deploy of the database.
        if args.pg_sink_snapshot:
            from .postgres_sink import snapshot_to_database
            summary = snapshot_to_database(args.pg_sink_snapshot, database_url)
            print(json.dumps(summary, indent=2, default=str))
            return

        report = run_ingestion(
            greenhouse_boards=boards,
            remotive=remotive,
            arbeitnow=arbeitnow,
            jobicy=jobicy,
            max_per_source=args.max_per_source,
        )
        records = report.pop("records")
        write_records(records, args.out / "live_jobs.jsonl")
        if args.write_report:
            write_report(report, Path(args.write_report))
        summary = {k: v for k, v in report.items() if k != "records"}

        # Phase 5 sink: opt-in, behind JOBIQ_DATABASE_URL. Failures propagate —
        # the nightly workflow opens an issue on failure, never silent (MLOPS.md).
        if args.pg_sink and database_url:
            from .postgres_sink import upsert_records
            summary["postgres"] = upsert_records(records, database_url)

        print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
