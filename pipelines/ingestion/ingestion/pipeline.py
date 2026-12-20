"""Ingestion pipeline orchestrator: poll sources, normalize, dedup, report.

Fail-soft by design (docs/ARCHITECTURE.md): one unreachable source never aborts
the run; every attempt lands in the run report.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from rolerank_core.schemas import JobRecord

from .normalize import dedup, normalize_greenhouse, normalize_lever, normalize_remotive
from .sources.clients import fetch_greenhouse, fetch_lever, fetch_remotive


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_ingestion(
    greenhouse_boards: list[str] | None = None,
    lever_sites: list[str] | None = None,
    remotive: bool = False,
    fetchers: dict | None = None,  # injectable for tests: {"greenhouse": fn, ...}
) -> dict:
    """One ingestion pass. Returns a run report dict (also JSON-written by the CLI)."""
    f = fetchers or {}
    gh_fetch = f.get("greenhouse", fetch_greenhouse)
    lev_fetch = f.get("lever", fetch_lever)
    rem_fetch = f.get("remotive", fetch_remotive)

    records: list[JobRecord] = []
    report = {"started_at": _now_iso(), "sources": []}

    for board in greenhouse_boards or []:
        entry = {"source": f"greenhouse:{board}", "fetched": 0, "error": None}
        try:
            raws = gh_fetch(board)
            records.extend(normalize_greenhouse(raw, board) for raw in raws)
            entry["fetched"] = len(raws)
        except Exception as e:  # noqa: BLE001 — fail-soft per source
            entry["error"] = f"{type(e).__name__}: {e}"
        report["sources"].append(entry)

    for site in lever_sites or []:
        entry = {"source": f"lever:{site}", "fetched": 0, "error": None}
        try:
            raws = lev_fetch(site)
            records.extend(normalize_lever(raw, site) for raw in raws)
            entry["fetched"] = len(raws)
        except Exception as e:  # noqa: BLE001
            entry["error"] = f"{type(e).__name__}: {e}"
        report["sources"].append(entry)

    if remotive:
        entry = {"source": "remotive", "fetched": 0, "error": None}
        try:
            raws = rem_fetch()
            records.extend(normalize_remotive(raw) for raw in raws)
            entry["fetched"] = len(raws)
        except Exception as e:  # noqa: BLE001
            entry["error"] = f"{type(e).__name__}: {e}"
        report["sources"].append(entry)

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
