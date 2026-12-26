"""Postgres sink tests — no database, no network.

A fake connection implements the slice of the psycopg interface the sink uses
(connect/execute/commit/cursor context-manager). The tests verify:
- SQL shape: schema + upsert with ON CONFLICT keep-first_seen semantics
- record → row mapping (JSON columns, tz-aware timestamps, raw payload)
- idempotence at the SQL level (upsert key = job_id)
- RuntimeError with a helpful message when the driver is missing
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from ingestion.postgres_sink import (
    UPSERT_SQL,
    _row,
    snapshot_to_database,
    upsert_records,
)
from rolerank_core.schemas import JobRecord, SalaryRange

T0 = datetime(2026, 12, 26, 2, 30, 0, tzinfo=UTC)


def rec(job_id="rem-1", title="Remote Dev", source="remotive", salary=True) -> JobRecord:
    return JobRecord(
        job_id=job_id, title=title, company="LiveCo", location="Anywhere",
        description="python remote work", skills=["python"], seniority="mid",
        remote=True, source=source, origin_url=f"https://ex/{job_id}",
        ingested_at=T0,
        employment_type="full-time",
        salary=SalaryRange(currency="USD", min=90000, max=110000, period="year") if salary else None,
        responsibilities=["Ship features"],
    )


class FakeCursor:
    def __init__(self, conn): self.conn = conn
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, params=None):
        self.conn.statements.append((sql, params))
        if sql.startswith("SELECT source"):
            self._rows = [("remotive", 2), ("greenhouse", 1)]
        if sql.startswith("SELECT max(first_seen)"):
            self._rows = [(T0,)]
    def fetchall(self): return self._rows
    def fetchone(self): return self._rows[0]


class FakeConn:
    def __init__(self): self.statements = []
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql): self.statements.append((sql, None))
    def commit(self): pass
    def cursor(self): return FakeCursor(self)


def test_upsert_records_sql_and_rows(monkeypatch):
    conn = FakeConn()
    fake_psycopg = type("M", (), {"connect": staticmethod(lambda url: conn)})
    import sys
    monkeypatch.setitem(sys.modules, "psycopg", fake_psycopg)

    records = [rec(), rec("gh-1", "Platform Eng", "greenhouse", salary=False), rec("rem-2")]
    result = upsert_records(records, "postgresql://fake")

    assert result["upserted"] == 3
    assert result["by_source"] == {"greenhouse": 1, "remotive": 2}

    sqls = [s for s, _ in conn.statements]
    assert any("CREATE TABLE IF NOT EXISTS jobs" in s for s in sqls)
    upserts = [p for s, p in conn.statements if s.strip().startswith("INSERT INTO jobs")]
    assert len(upserts) == 3
    # row mapping: JSON columns serialized, tz-aware timestamps kept
    first = upserts[0]
    assert first["job_id"] == "rem-1"
    assert json.loads(first["skills"]) == ["python"]
    assert first["first_seen"] == T0 and first["ingested_at"] == T0
    raw = json.loads(first["raw"])
    assert raw["salary"]["min"] == 90000 and raw["responsibilities"] == ["Ship features"]


def test_upsert_sql_keeps_first_seen():
    """The ON CONFLICT branch must refresh mutable fields but NOT first_seen
    (provenance semantics — first sighting wins)."""
    conflict = UPSERT_SQL[UPSERT_SQL.index("ON CONFLICT"):]
    for refreshed in ("title", "description", "skills", "ingested_at"):
        assert f"{refreshed} = EXCLUDED.{refreshed}" in conflict
    assert "first_seen = EXCLUDED" not in conflict
    assert "source = EXCLUDED" not in conflict and "origin_url = EXCLUDED" not in conflict


def test_row_mapping_no_salary_stays_null():
    r = _row(rec(salary=False))
    assert json.loads(r["raw"])["salary"] is None


def test_snapshot_to_database_reads_committed_file(tmp_path: Path, monkeypatch):
    snap = tmp_path / "live_jobs.jsonl"
    snap.write_text(json.dumps(rec().model_dump(), default=str) + "\n", encoding="utf-8")

    conn = FakeConn()
    fake_psycopg = type("M", (), {"connect": staticmethod(lambda url: conn)})
    import sys
    monkeypatch.setitem(sys.modules, "psycopg", fake_psycopg)

    result = snapshot_to_database(snap, "postgresql://fake")

    assert result["upserted"] == 1
    upserts = [p for s, p in conn.statements if s.strip().startswith("INSERT INTO jobs")]
    assert upserts[0]["job_id"] == "rem-1"


def test_driver_missing_raises_helpful_error(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_psycopg(name, *a, **k):
        if "psycopg" in name:
            raise ImportError("No module named 'psycopg'")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_psycopg)
    with pytest.raises(RuntimeError, match="psycopg"):
        upsert_records([rec()], "postgresql://fake")
