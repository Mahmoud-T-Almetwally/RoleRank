"""API tests: fixture-mode endpoints via TestClient (no network, no keys)."""

from __future__ import annotations

import pytest
from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_root_and_health():
    r = client.get("/")
    assert r.status_code == 200
    assert r.json()["service"] == "RoleRank API"
    h = client.get("/api/health").json()
    assert h["status"] == "ok"
    assert h["counts"]["jobs"] == 200 and h["counts"]["candidates"] == 100
    assert h["model_version"].startswith("fixture-baseline")


def test_list_jobs_filter_and_shape():
    r = client.get("/api/jobs").json()
    assert r["count"] == 50  # default limit
    first = r["jobs"][0]
    assert {"job_id", "title", "company", "skills", "remote"} <= set(first)
    r2 = client.get("/api/jobs", params={"q": "python", "remote": "true", "limit": 5})
    assert all(j["remote"] for j in r2.json()["jobs"])


def test_candidate_lookup_404():
    assert client.get("/api/candidates/cand-000").status_code == 200
    assert client.get("/api/candidates/nope").status_code == 404


def test_recommend_by_id_and_inline_profile():
    r = client.post("/api/recommend", json={"candidate_id": "cand-000", "top_k": 5})
    assert r.status_code == 200
    body = r.json()
    assert body["model_version"].startswith("fixture-baseline")
    assert len(body["ranked"]) == 5
    scores = [j["score"] for j in body["ranked"]]
    assert scores == sorted(scores, reverse=True)  # descending order
    # inline profile path
    r2 = client.post("/api/recommend", json={
        "profile": {"skills": ["python", "sql", "docker"], "title": "Backend Engineer",
                    "experience_years": 3}, "top_k": 3})
    assert r2.status_code == 200 and len(r2.json()["ranked"]) == 3


def test_recommend_missing_candidate_404():
    r = client.post("/api/recommend", json={"candidate_id": "ghost"})
    assert r.status_code == 404


def test_explain_breakdown_math():
    rec = client.post("/api/recommend", json={"candidate_id": "cand-000", "top_k": 1}).json()
    top = rec["ranked"][0]
    ex = client.post("/api/explain", json={"candidate_id": "cand-000", "job_id": top["job_id"]}).json()
    for key in ("skill_overlap", "skill_overlap_ratio", "title_match", "seniority_fit",
                "remote_fit", "total", "matched_skills", "missing_skills"):
        assert key in ex
    assert 0 <= ex["skill_overlap_ratio"] <= 1
    assert ex["matched_skills"] or ex["missing_skills"]
    assert ex["total"] == pytest.approx(
        0.55 * ex["skill_overlap_ratio"] + 0.25 * ex["title_match"]
        + 0.10 * ex["seniority_fit"] + 0.10 * ex["remote_fit"], abs=1e-2)


def test_explain_404s():
    assert client.post("/api/explain", json={"candidate_id": "cand-000", "job_id": "nope"}).status_code == 404
    assert client.post("/api/explain", json={"candidate_id": "nope", "job_id": "job-0000"}).status_code == 404


def test_explain_accepts_inline_profile():
    """Regression: inline-profile recommendations (the SPA's main flow) must be explainable."""
    rec = client.post("/api/recommend", json={
        "profile": {"skills": ["python", "sql", "docker"], "title": "Backend Engineer",
                    "experience_years": 3}, "top_k": 1}).json()
    top = rec["ranked"][0]
    ex = client.post("/api/explain", json={
        "profile": {"skills": ["python", "sql", "docker"], "title": "Backend Engineer",
                    "experience_years": 3}, "job_id": top["job_id"]}).json()
    assert "total" in ex and "matched_skills" in ex
    assert set(ex["matched_skills"]) <= {"python", "sql", "docker"}


