"""Postgres sink for nightly ingestion (Phase 5, docs/PLAN.md).

Upserts deduplicated JobRecords into a `jobs` table keyed by job_id, with
provenance columns (source, origin_url, first_seen, ingested_at) per the
data-flow contract in docs/ARCHITECTURE.md. Designed to run inside the nightly
GH Actions workflow behind `JOBIQ_DATABASE_URL`; when that env var is empty
the CLI skips the sink entirely (zero-config rule: no database required).

Implementation notes:
- stdlib-only SQL through `psycopg` (v3) if available — the repo avoids a hard
  dependency: import is deferred so fixture-mode CI never needs the driver.
- idempotent: re-running a night twice produces the same rows (ON CONFLICT
  updates mutable posting fields, keeps first_seen).
- `first_seen` semantics: the FIRST time a job_id entered the table — the
  upsert contract the fixture-store `upsert()` implements, in SQL form.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from rolerank_core.schemas import JobRecord

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id        TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    company       TEXT NOT NULL DEFAULT '',
    location      TEXT NOT NULL DEFAULT '',
    description   TEXT NOT NULL DEFAULT '',
    skills        JSONB  NOT NULL DEFAULT '[]'::jsonb,
    seniority     TEXT NOT NULL DEFAULT '',
    remote        BOOLEAN NOT NULL DEFAULT FALSE,
    source        TEXT NOT NULL DEFAULT '',
    origin_url    TEXT NOT NULL DEFAULT '',
    first_seen    TIMESTAMPTZ NOT NULL DEFAULT now(),
    ingested_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    raw           JSONB
);
CREATE INDEX IF NOT EXISTS jobs_source_idx ON jobs (source);
CREATE INDEX IF NOT EXISTS jobs_first_seen_idx ON jobs (first_seen DESC);
"""

UPSERT_SQL = """
INSERT INTO jobs (job_id, title, company, location, description, skills,
                  seniority, remote, source, origin_url, first_seen, ingested_at, raw)
VALUES (%(job_id)s, %(title)s, %(company)s, %(location)s, %(description)s,
        %(skills)s, %(seniority)s, %(remote)s, %(source)s, %(origin_url)s,
        %(first_seen)s, %(ingested_at)s, %(raw)s)
ON CONFLICT (job_id) DO UPDATE SET
    title = EXCLUDED.title,
    company = EXCLUDED.company,
    location = EXCLUDED.location,
    description = EXCLUDED.description,
    skills = EXCLUDED.skills,
    seniority = EXCLUDED.seniority,
    remote = EXCLUDED.remote,
    ingested_at = EXCLUDED.ingested_at,
    raw = EXCLUDED.raw
-- first_seen and source/origin_url stay from the first insert (provenance)
"""

COUNTS_SQL = "SELECT source, count(*) FROM jobs GROUP BY source ORDER BY source"


def _row(record: JobRecord) -> dict:
    """JobRecord → upsert parameters (JSON-serializable, tz-aware)."""
    return {
        "job_id": record.job_id,
        "title": record.title,
        "company": record.company,
        "location": record.location,
        "description": record.description,
        "skills": json.dumps(record.skills),
        "seniority": record.seniority,
        "remote": record.remote,
        "source": record.source,
        "origin_url": record.origin_url,
        "first_seen": record.ingested_at,
        "ingested_at": record.ingested_at,
        "raw": json.dumps({
            "employment_type": record.employment_type,
            "salary": record.salary.model_dump() if record.salary else None,
            "responsibilities": record.responsibilities,
            "requirements": record.requirements,
            "nice_to_have": record.nice_to_have,
            "benefits": record.benefits,
            "posted_at": record.posted_at.isoformat() if record.posted_at else None,
        }, default=str),
    }


def upsert_records(records: list[JobRecord], database_url: str) -> dict:
    """Upsert all records; returns {"upserted": n, "by_source": {...}}.
    Raises on connection/SQL errors — the caller (nightly workflow) turns a
    raise into a workflow failure + an auto-opened issue, never silence."""
    try:
        import psycopg  # deferred: only nightly ingestion needs the driver
    except ImportError as err:  # pragma: no cover - env-dependent
        raise RuntimeError(
            "psycopg (v3) is required for the Postgres sink: "
            "pip install psycopg[binary]"
        ) from err

    with psycopg.connect(database_url) as conn:
        conn.execute(SCHEMA_SQL)
        with conn.cursor() as cur:
            for record in records:
                cur.execute(UPSERT_SQL, _row(record))
        conn.commit()
        with conn.cursor() as cur:
            cur.execute(COUNTS_SQL)
            by_source = {src: cnt for src, cnt in cur.fetchall()}
    return {"upserted": len(records), "by_source": by_source}


def latest_first_seen(database_url: str) -> datetime | None:
    """Newest first_seen in the table — the freshness signal the nightly
    workflow checks (alert when stale > 48h, docs/MLOPS.md)."""
    try:
        import psycopg
    except ImportError:  # pragma: no cover
        return None
    with psycopg.connect(database_url) as conn, conn.cursor() as cur:
        cur.execute("SELECT max(first_seen) FROM jobs")
        (val,) = cur.fetchone()
    return val or None


def snapshot_to_database(live_snapshot: Path, database_url: str) -> dict:
    """Load a committed live snapshot file and upsert it (seeding path —
    lets a fresh database start from the committed provenance corpus)."""
    records = []
    with open(live_snapshot, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                records.append(JobRecord(**json.loads(line)))
    return upsert_records(records, database_url)


def _now() -> datetime:  # tests patch this to pin freshness checks
    return datetime.now(UTC).replace(microsecond=0)
