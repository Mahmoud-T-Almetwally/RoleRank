"""Ingestion pipeline orchestrator: poll sources, normalize, dedup, report.

Fail-soft by design (docs/ARCHITECTURE.md): one unreachable source never aborts
the run; every attempt lands in the run report. Each source is capped at
`max_per_source` records — politeness to free APIs and a bound on corpus drift
per run.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from rolerank_core.schemas import JobRecord

from .normalize import (
    dedup,
    normalize_arbeitnow,
    normalize_greenhouse,
    normalize_jobicy,
    normalize_remotive,
)
from .sources.clients import (
    fetch_arbeitnow,
    fetch_greenhouse,
    fetch_jobicy,
    fetch_remotive,
)


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_ingestion(
    greenhouse_boards: list[str] | None = None,
    remotive: bool = False,
    arbeitnow: bool = False,
    jobicy: bool = False,
    max_per_source: int = 50,
    fetchers: dict | None = None,  # injectable for tests: {"greenhouse": fn, ...}
) -> dict:
    """One ingestion pass. Returns a run report dict (also JSON-written by the CLI)."""
    f = fetchers or {}
    gh_fetch = f.get("greenhouse", fetch_greenhouse)
    rem_fetch = f.get("remotive", fetch_remotive)
    arb_fetch = f.get("arbeitnow", fetch_arbeitnow)
    job_fetch = f.get("jobicy", fetch_jobicy)

    records: list[JobRecord] = []
    report = {"started_at": _now_iso(), "sources": []}

    def _entry(name: str) -> dict:
        e = {"source": name, "fetched": 0, "kept": 0, "error": None}
        report["sources"].append(e)
        return e

    for board in greenhouse_boards or []:
        e = _entry(f"greenhouse:{board}")
        try:
            raws = gh_fetch(board)
            e["fetched"] = len(raws)
            kept = raws[:max_per_source]
            records.extend(normalize_greenhouse(raw, board) for raw in kept)
            e["kept"] = len(kept)
        except Exception as err:  # noqa: BLE001 — fail-soft per source
            e["error"] = f"{type(err).__name__}: {err}"

    if remotive:
        e = _entry("remotive")
        try:
            raws = rem_fetch(max_per_source)
            e["fetched"] = len(raws)
            kept = raws[:max_per_source]
            records.extend(normalize_remotive(raw) for raw in kept)
            e["kept"] = len(kept)
        except Exception as err:  # noqa: BLE001
            e["error"] = f"{type(err).__name__}: {err}"

    if arbeitnow:
        e = _entry("arbeitnow")
        try:
            raws = arb_fetch()
            e["fetched"] = len(raws)
            kept = raws[:max_per_source]
            records.extend(normalize_arbeitnow(raw) for raw in kept)
            e["kept"] = len(kept)
        except Exception as err:  # noqa: BLE001
            e["error"] = f"{type(err).__name__}: {err}"

    if jobicy:
        e = _entry("jobicy")
        try:
            raws = job_fetch(max_per_source)
            e["fetched"] = len(raws)
            kept = raws[:max_per_source]
            records.extend(normalize_jobicy(raw) for raw in kept)
            e["kept"] = len(kept)
        except Exception as err:  # noqa: BLE001
            e["error"] = f"{type(err).__name__}: {err}"

    deduped, dupes = dedup(records)
    report.update({
        "finished_at": _now_iso(),
        "total_raw": len(records),
        "total_unique": len(deduped),
        "cross_source_duplicates": dupes,
        "records": deduped,
    })
    return report


def write_report(report: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = report["finished_at"].replace(":", "").replace("-", "")
    path = out_dir / f"ingestion-{stamp}.json"
    slim = {k: v for k, v in report.items() if k != "records"}
    slim["record_count"] = len(report.get("records", []))
    path.write_text(json.dumps(slim, indent=2, default=str), encoding="utf-8")
    return path


def write_records(records: list[JobRecord], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(r.model_dump(), default=str) + "\n" for r in records)
    return out_path
