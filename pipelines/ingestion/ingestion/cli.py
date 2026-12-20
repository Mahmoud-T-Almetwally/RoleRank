"""Ingestion CLI: `python -m ingestion.cli run [--boards ... --sites ... --remotive]`."""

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
    run.add_argument("--sites", default="", help="comma list of Lever sites")
    run.add_argument("--remotive", action="store_true", help="poll Remotive (respect ≤4 calls/day)")
    run.add_argument("--out", default="data/processed", type=Path, help="where to write jobs.jsonl")
    run.add_argument("--write-report", default="", help="dir for run reports (e.g. reports/ingestion_runs)")

    args = ap.parse_args()
    if args.cmd == "run":
        from .pipeline import run_ingestion, write_records, write_report

        boards = [b.strip() for b in (args.boards or os.environ.get("GREENHOUSE_BOARDS", "")).split(",") if b.strip()]
        sites = [s.strip() for s in (args.sites or os.environ.get("LEVER_SITES", "")).split(",") if s.strip()]
        remotive = args.remotive or os.environ.get("REMOTIVE_FETCH", "0") == "1"

        report = run_ingestion(greenhouse_boards=boards, lever_sites=sites, remotive=remotive)
        write_records(report.pop("records"), args.out / "live_jobs.jsonl")
        if args.write_report:
            write_report(report, Path(args.write_report))
        summary = {k: v for k, v in report.items() if k != "records"}
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
