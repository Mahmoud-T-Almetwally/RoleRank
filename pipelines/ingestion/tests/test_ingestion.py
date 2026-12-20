"""Ingestion tests: recorded raw payloads → normalization, dedup, upsert, fail-soft."""

from __future__ import annotations

import json
from pathlib import Path

from ingestion.normalize import (
    dedup,
    normalize_greenhouse,
    normalize_lever,
    normalize_remotive,
    upsert,
)
from ingestion.pipeline import run_ingestion, write_records, write_report

# ---------- recorded raw payloads (shapes match the real APIs, contents synthetic) ----------

GH_RAW = {
    "id": 555001,
    "title": "Senior Backend Engineer",
    "company_name": "ExampleCorp",
    "absolute_url": "https://job-boards.example/gh/555001",
    "location": {"name": "Remote"},
    "content": "<p>Python, SQL and Docker required. Kubernetes a plus.</p>",
}
LEV_RAW = {
    "id": "ab11-22",
    "text": "Data Engineer",
    "categories": {"company": "LeverDemo", "location": "Remote (EU)"},
    "hostedUrl": "https://jobs.example/lev/ab11",
    "descriptionPlain": "Python, Airflow, Spark, Kafka ETL pipelines at scale.",
}
REM_RAW = {
    "id": 9987,
    "title": "ML Engineer (Remote)",
    "company": "RemoCo",
    "candidate_required_location": "Anywhere",
    "url": "https://remotive.example/job/9987",
    "description": "PyTorch, Docker, AWS, MLOps for production models.",
}


def test_greenhouse_normalization():
    j = normalize_greenhouse(GH_RAW, "examplecorp")
    assert j.job_id == "gh-examplecorp-555001"
    assert j.title == "Senior Backend Engineer" and j.company == "ExampleCorp"
    assert j.seniority == "senior"
    assert j.remote is True
    assert "<p>" not in j.description  # HTML stripped
    assert set(j.skills) & {"python", "sql", "docker", "kubernetes"}
    assert j.source == "greenhouse" and j.origin_url


def test_lever_normalization():
    j = normalize_lever(LEV_RAW, "leverdemo")
    assert j.job_id == "lev-leverdemo-ab11-22"
    assert j.company == "LeverDemo" and j.remote is True
    assert set(j.skills) & {"python", "airflow", "spark"}
    assert j.source == "lever"


def test_remotive_normalization():
    j = normalize_remotive(REM_RAW)
    assert j.job_id == "rem-9987"
    assert j.remote is True  # Remotive is remote-only
    assert set(j.skills) & {"pytorch", "docker", "aws"}
    assert j.location == "Anywhere"


def test_dedup_collapses_cross_source_duplicate():
    # same company|title|location via two sources → one record, one dupe counted
    a = normalize_greenhouse(GH_RAW, "examplecorp")
    b = normalize_lever({**LEV_RAW, "text": GH_RAW["title"], "categories": {"company": "ExampleCorp", "location": "Remote"}}, "x")
    # force same location bucket for the test
    b.location = a.location
    out, dupes = dedup([a, b])
    assert dupes == 1 and len(out) == 1
    assert out[0].source == "greenhouse"  # first wins, provenance kept


def test_upsert_adds_and_updates(tmp_path: Path):
    a = normalize_remotive(REM_RAW)
    fresh = normalize_remotive({**REM_RAW, "title": "ML Engineer II (Remote)"})
    merged, added, updated = upsert([a], [fresh, normalize_greenhouse(GH_RAW, "examplecorp")])
    assert added == 1 and updated == 1
    by_id = {r.job_id: r for r in merged}
    assert by_id["rem-9987"].title == "ML Engineer II (Remote)"


def test_run_ingestion_fail_soft_and_report(tmp_path: Path):
    def gh_ok(board):
        return [GH_RAW]

    def lev_dead(site):
        raise ConnectionError("lever is down")

    def rem_ok():
        return [REM_RAW]

    report = run_ingestion(
        greenhouse_boards=["examplecorp"],
        lever_sites=["dead"],
        remotive=True,
        fetchers={"greenhouse": gh_ok, "lever": lev_dead, "remotive": rem_ok},
    )
    srcs = {s["source"]: s for s in report["sources"]}
    assert srcs["greenhouse:examplecorp"]["fetched"] == 1
    assert "ConnectionError" in srcs["lever:dead"]["error"]
    assert srcs["remotive"]["fetched"] == 1
    assert report["total_unique"] == 2 and report["cross_source_duplicates"] == 0
    # records written + report file written
    p = write_records(report["records"], tmp_path / "live_jobs.jsonl")
    assert p.exists() and len(p.read_text().strip().splitlines()) == 2
    rp = write_report(report, tmp_path / "runs")
    saved = json.loads(rp.read_text())
    assert saved["record_count"] == 2 and "records" not in saved
    # every record carries provenance
    rec = json.loads(p.read_text().strip().splitlines()[0])
    assert rec["source"] in {"greenhouse", "lever", "remotive"} and rec["origin_url"]


def test_cli_run_offline(tmp_path: Path, monkeypatch, capsys):
    from ingestion.cli import main as cli_main

    monkeypatch.setenv("GREENHOUSE_BOARDS", "examplecorp")
    monkeypatch.setenv("LEVER_SITES", "dead")
    monkeypatch.setattr(
        "ingestion.pipeline.run_ingestion",
        lambda **kw: run_ingestion(
            greenhouse_boards=kw.get("greenhouse_boards"),
            lever_sites=kw.get("lever_sites"),
            remotive=kw.get("remotive", False),
            fetchers={"greenhouse": lambda b: [GH_RAW], "lever": lambda s: [LEV_RAW], "remotive": lambda: [REM_RAW]},
        ),
    )
    import sys

    sys.argv = ["ingestion", "run", "--remotive", "--out", str(tmp_path),
                "--write-report", str(tmp_path / "runs")]
    cli_main()
    out = json.loads(capsys.readouterr().out)
    # 3 distinct raw pulls (gh/lever/remotive) — distinct companies → no dupes
    assert out["total_unique"] == 3 and out["cross_source_duplicates"] == 0
    assert (tmp_path / "live_jobs.jsonl").exists()


def test_clients_construct_urls():
    # pure URL-string checks; no network touched
    from ingestion.sources.clients import GREENHOUSE_URL, LEVER_URL, REMOTIVE_URL

    assert GREENHOUSE_URL.format(board="stripe").endswith("/boards/stripe/jobs")
    assert LEVER_URL.format(site="netflix").endswith("/postings")
    assert REMOTIVE_URL.startswith("https://remotive.com")
