"""Ingestion tests: recorded raw payloads → normalization, dedup, upsert, fail-soft.

Payload shapes below were RECORDED from the live APIs on 2026-12-21 (contents
replaced with synthetic text) so the normalizers are pinned to reality, not to
what we assumed the APIs return.
"""

from __future__ import annotations

import json
from pathlib import Path

from ingestion.normalize import (
    dedup,
    normalize_arbeitnow,
    normalize_greenhouse,
    normalize_jobicy,
    normalize_remotive,
    parse_salary,
    upsert,
)
from ingestion.pipeline import run_ingestion, write_records, write_report

# ---------- recorded raw payloads (real shapes, synthetic contents) ----------

# Greenhouse ?content=true payload — note: content, company_name and
# departments only exist with ?content=true (see clients.py).
GH_RAW = {
    "id": 555001,
    "title": "Senior Backend Engineer",
    "company_name": "ExampleCorp",
    "absolute_url": "https://job-boards.example/gh/555001",
    "location": {"name": "Remote"},
    "content": "<p>Python, SQL and Docker required. Kubernetes a plus.</p>",
    "departments": [{"name": "Engineering"}],
    "first_published": "2026-12-01T10:00:00+00:00",
    "application_deadline": "2026-12-31T23:59:59+00:00",
}
# Remotive payload: company_name (not company), candidate_required_locations
# (plural, nullable), job_type "full_time", tags, salary free text.
REM_RAW = {
    "id": 9987,
    "title": "ML Engineer (Remote)",
    "company_name": "RemoCo",
    "candidate_required_locations": "Anywhere",
    "url": "https://remotive.example/job/9987",
    "description": "<p>PyTorch, Docker, AWS, MLOps for production models.</p>",
    "job_type": "full_time",
    "salary": "$120k - $150k",
    "publication_date": "2026-12-18T17:17:18",
    "category": "Software Development",
    "tags": ["python", "pytorch", "aws"],
}
# Arbeitnow payload: slug (stable id), entity-escaped HTML, remote flag,
# job_types list, epoch created_at.
ARB_RAW = {
    "slug": "forward-deployed-engineer-munich-449268",
    "company_name": "Auterion",
    "title": "Forward Deployed Engineer",
    "description": "&lt;p&gt;Design, write and debug C++ and Python code on a Linux-based autonomy stack.&lt;/p&gt;",
    "job_types": ["full_time"],
    "location": "Munich",
    "remote": False,
    "tags": ["Engineering"],
    "url": "https://www.arbeitnow.example/jobs/auterion/fde",
    "created_at": 1764460800,
}
# Jobicy payload: jobTitle/jobName conventions, jobLevel, jobGeo, pubDate ISO.
JOBICY_RAW = {
    "id": 163604,
    "url": "https://jobicy.example/jobs/163604",
    "jobTitle": "Senior Data Engineer",
    "companyName": "National Life Co",
    "jobDescription": "<p>Build Airflow pipelines with Python, Spark and Kafka.</p>",
    "jobExcerpt": "Own the data platform.",
    "jobIndustry": ["Tech"],
    "jobType": ["Full-Time"],
    "jobLevel": "Senior",
    "jobGeo": "USA",
    "pubDate": "2026-12-21T01:11:39+00:00",
    "salary": "$95,000 - $115,000 annually",
}


def test_greenhouse_normalization():
    j = normalize_greenhouse(GH_RAW, "examplecorp")
    assert j.job_id == "gh-examplecorp-555001"
    assert j.title == "Senior Backend Engineer" and j.company == "ExampleCorp"
    assert j.seniority == "senior"
    assert j.remote is True
    assert "<p>" not in j.description  # HTML stripped
    assert j.department == "Engineering"
    assert j.posted_at is not None and j.posted_at.year == 2026
    assert set(j.skills) & {"python", "sql", "docker", "kubernetes"}
    assert j.source == "greenhouse" and j.origin_url


def test_remotive_normalization_real_shape():
    j = normalize_remotive(REM_RAW)
    assert j.job_id == "rem-9987"
    assert j.company == "RemoCo"  # company_name, not company
    assert j.location == "Anywhere"  # candidate_required_locations (plural)
    assert j.remote is True  # Remotive is remote-only
    assert j.employment_type == "full-time"
    assert j.salary is not None and j.salary.min == 120_000 and j.salary.max == 150_000
    assert j.salary.currency == "USD" and j.salary.period == "year"
    assert set(j.skills) & {"pytorch", "docker", "aws"}
    assert j.posted_at is not None and j.posted_at.year == 2026


def test_arbeitnow_normalization():
    j = normalize_arbeitnow(ARB_RAW)
    assert j.job_id == "arb-forward-deployed-engineer-munich-449268"
    assert j.company == "Auterion" and j.remote is False
    assert "<p>" not in j.description and "C++ and Python" in j.description
    assert j.employment_type == "full-time"
    assert j.posted_at is not None and j.posted_at.year == 2025
    assert "python" in j.skills


def test_jobicy_normalization():
    j = normalize_jobicy(JOBICY_RAW)
    assert j.job_id == "jobicy-163604"
    assert j.company == "National Life Co" and j.remote is True
    assert j.seniority == "senior"  # from jobLevel
    assert j.employment_type == "full-time"
    assert j.salary is not None and j.salary.min == 95_000
    assert set(j.skills) & {"airflow", "python", "spark", "kafka"}
    assert j.industry == "Tech" and j.location == "USA"


def test_parse_salary_variants():
    cases = [
        ("$120k - $150k", "USD", 120_000, 150_000),
        ("€60,000 - €80,000", "EUR", 60_000, 80_000),
        ("£40k-£60k / year", "GBP", 40_000, 60_000),
        ("Up to $95k", "USD", None, 95_000),
        ("150K - 175K", "USD", 150_000, 175_000),  # Jobicy style, no currency
        ("3,500 - 4,500 EUR per month", "EUR", 3_500, 4_500),  # monthly
    ]
    for raw, cur, lo, hi in cases:
        s = parse_salary(raw)
        assert s is not None, raw
        assert s.currency == cur and s.min == lo and s.max == hi, (raw, s)
        assert s.period in {"year", "month"}, raw
    assert parse_salary("") is None
    assert parse_salary(None) is None
    assert parse_salary("Competitive salary") is None  # no numbers → None


def test_dedup_collapses_cross_source_duplicate():
    a = normalize_greenhouse(GH_RAW, "examplecorp")
    b = normalize_jobicy({**JOBICY_RAW, "jobTitle": GH_RAW["title"],
                          "companyName": "ExampleCorp", "jobGeo": "Remote",
                          "jobLevel": "Senior", "salary": None})
    b.location = a.location  # force same location bucket for the test
    out, dupes = dedup([a, b])
    assert dupes == 1 and len(out) == 1
    assert out[0].source == "greenhouse"  # first wins, provenance kept


def test_upsert_adds_and_updates():
    a = normalize_remotive(REM_RAW)
    fresh = normalize_remotive({**REM_RAW, "title": "ML Engineer II (Remote)"})
    merged, added, updated = upsert([a], [fresh, normalize_greenhouse(GH_RAW, "examplecorp")])
    assert added == 1 and updated == 1
    by_id = {r.job_id: r for r in merged}
    assert by_id["rem-9987"].title == "ML Engineer II (Remote)"


def test_run_ingestion_fail_soft_and_report(tmp_path: Path):
    def gh_ok(board):
        return [GH_RAW]

    def rem_dead(limit=50):
        raise ConnectionError("remotive is down")

    def arb_ok():
        return [ARB_RAW]

    def jobicy_ok(limit):
        return [JOBICY_RAW]

    report = run_ingestion(
        greenhouse_boards=["examplecorp"],
        remotive=True,
        arbeitnow=True,
        jobicy=True,
        fetchers={"greenhouse": gh_ok, "remotive": rem_dead,
                  "arbeitnow": arb_ok, "jobicy": jobicy_ok},
    )
    srcs = {s["source"]: s for s in report["sources"]}
    assert srcs["greenhouse:examplecorp"]["fetched"] == 1
    assert "ConnectionError" in srcs["remotive"]["error"]
    assert srcs["arbeitnow"]["fetched"] == 1
    assert srcs["jobicy"]["fetched"] == 1
    assert report["total_unique"] == 3 and report["cross_source_duplicates"] == 0
    # records written + report file written
    p = write_records(report["records"], tmp_path / "live_jobs.jsonl")
    assert p.exists() and len(p.read_text().strip().splitlines()) == 3
    rp = write_report(report, tmp_path / "runs")
    saved = json.loads(rp.read_text())
    assert saved["record_count"] == 3 and "records" not in saved
    # every record carries provenance
    rec = json.loads(p.read_text().strip().splitlines()[0])
    assert rec["source"] in {"greenhouse", "remotive", "arbeitnow", "jobicy"} and rec["origin_url"]


def test_run_ingestion_caps_per_source():
    raws = [{"id": i, "title": f"Job {i}", "company_name": "ExampleCorp",
             "location": {"name": "Remote"}, "content": "python role"} for i in range(100)]
    report = run_ingestion(greenhouse_boards=["examplecorp"], max_per_source=7,
                           fetchers={"greenhouse": lambda b: raws})
    src = report["sources"][0]
    assert src["fetched"] == 100 and src["kept"] == 7
    assert report["total_unique"] == 7


def test_cli_run_offline(tmp_path: Path, monkeypatch, capsys):
    from ingestion.cli import main as cli_main

    monkeypatch.setenv("GREENHOUSE_BOARDS", "examplecorp")
    monkeypatch.setenv("ARBEITNOW_FETCH", "1")
    monkeypatch.setenv("JOBICY_FETCH", "1")
    monkeypatch.setattr(
        "ingestion.pipeline.run_ingestion",
        lambda **kw: run_ingestion(
            greenhouse_boards=kw.get("greenhouse_boards"),
            remotive=kw.get("remotive", False),
            arbeitnow=kw.get("arbeitnow", False),
            jobicy=kw.get("jobicy", False),
            max_per_source=kw.get("max_per_source", 50),
            fetchers={"greenhouse": lambda b: [GH_RAW],
                      "remotive": lambda limit=50: [REM_RAW],
                      "arbeitnow": lambda: [ARB_RAW],
                      "jobicy": lambda count=50: [JOBICY_RAW]},
        ),
    )
    import sys

    sys.argv = ["ingestion", "run", "--remotive", "--out", str(tmp_path),
                "--write-report", str(tmp_path / "runs")]
    cli_main()
    out = json.loads(capsys.readouterr().out)
    # 4 distinct sources, 4 distinct companies → no dupes
    assert out["total_unique"] == 4 and out["cross_source_duplicates"] == 0
    assert (tmp_path / "live_jobs.jsonl").exists()


def test_clients_construct_urls():
    # pure URL-string checks; no network touched
    from ingestion.sources.clients import (
        ARBEITNOW_URL,
        GREENHOUSE_URL,
        JOBICY_URL,
        REMOTIVE_URL,
    )

    assert "content=true" in GREENHOUSE_URL  # without it the list has no description
    assert GREENHOUSE_URL.format(board="stripe").startswith("https://boards-api.greenhouse.io")
    assert REMOTIVE_URL.startswith("https://remotive.com")
    assert ARBEITNOW_URL.startswith("https://www.arbeitnow.com")
    assert JOBICY_URL.startswith("https://jobicy.com")
