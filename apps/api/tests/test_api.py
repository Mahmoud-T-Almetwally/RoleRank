"""API tests: fixture-mode endpoints via TestClient (no network, no keys)."""

from __future__ import annotations

import json
from pathlib import Path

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
    # model_version reflects what is actually served: two-stage when trained
    # artifacts exist (make train), fixture-baseline fallback otherwise
    assert h["model_version"].startswith(("two-stage", "fixture-baseline"))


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
    assert body["model_version"].startswith(("two-stage", "fixture-baseline"))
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
    if ex.get("pipeline") == "two-stage":
        # LTR score is the model output; attribution sum ≈ total (leave-one-out)
        assert "retrieval_score" in ex and "attributions" in ex
        assert ex["total"] == pytest.approx(ex["ltr_score"], abs=1e-6)
    else:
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


# ---------- Phase 1: rich records, detail endpoints, live snapshot ----------

def test_job_detail_endpoint():
    r = client.get("/api/jobs/job-0000").json()
    for key in ("description", "responsibilities", "requirements", "nice_to_have",
                "benefits", "employment_type", "industry", "department",
                "required_experience_years", "posted_at", "application_deadline"):
        assert key in r
    assert len(r["responsibilities"]) >= 3
    assert r["requirements"][0].endswith("experience as a Frontend Engineer") or "experience" in r["requirements"][0]
    assert client.get("/api/jobs/nope").status_code == 404


def test_jobs_list_carries_rich_fields():
    r = client.get("/api/jobs", params={"limit": 5}).json()
    first = r["jobs"][0]
    assert {"employment_type", "industry", "salary", "posted_at", "source"} <= set(first)


def test_candidate_full_profile():
    r = client.get("/api/candidates/cand-000").json()
    for key in ("summary", "location", "work_history", "projects", "education",
                "languages", "employment_type_preference"):
        assert key in r
    wh = r["work_history"]
    assert len(wh) >= 1
    assert {"company", "title", "location", "start", "end", "duration",
            "responsibilities", "skills_used"} <= set(wh[0])
    assert wh[0]["responsibilities"] and wh[0]["duration"]


def test_recommend_includes_salary_and_type():
    r = client.post("/api/recommend", json={"candidate_id": "cand-000", "top_k": 3}).json()
    assert {"employment_type", "salary", "source"} <= set(r["ranked"][0])


def test_fixture_store_live_snapshot_merge(tmp_path):
    """The opt-in live snapshot (data/live/live_jobs.jsonl) merges into the
    corpus through the same store — fixture rows stay untouched."""
    from app.store.fixture_store import FixtureStore

    live_row = {
        "job_id": "rem-999999", "title": "Remote Python Developer", "company": "LiveCo",
        "location": "Anywhere", "description": "python remote work", "skills": ["python"],
        "seniority": "mid", "remote": True, "source": "remotive",
        "origin_url": "https://remotive.example/999999",
    }
    live_path = tmp_path / "live_jobs.jsonl"
    live_path.write_text(json.dumps(live_row) + "\n", encoding="utf-8")

    store = FixtureStore(Path(__file__).resolve().parents[3] / "data" / "fixtures",
                         live_snapshot=live_path)
    assert store.counts["jobs"] == 200 and store.counts["live_jobs"] == 1
    assert store.get_job("rem-999999") is not None
    # search spans both corpora
    hits = [j.job_id for j in store.list_jobs(q="LiveCo")]
    assert hits == ["rem-999999"]
    # source filter isolates live rows
    rem = [j.job_id for j in store.list_jobs(source="remotive")]
    assert rem == ["rem-999999"]
    # missing snapshot file is fine (zero-config default)
    plain = FixtureStore(Path(__file__).resolve().parents[3] / "data" / "fixtures",
                         live_snapshot=tmp_path / "missing.jsonl")
    assert plain.counts["live_jobs"] == 0


def test_health_reports_live_count_default_zero():
    h = client.get("/api/health").json()
    assert h["counts"]["live_jobs"] == 0  # default mode: fixture only
    assert h["env"] == "fixture-mode"


# ---------- Phase 6 (UI overhaul): candidate browser + full inline profiles ----------

def test_list_candidates_endpoint():
    r = client.get("/api/candidates").json()
    assert r["count"] == 100
    first = r["candidates"][0]
    assert {"candidate_id", "name", "title", "skills", "experience_years",
            "location", "remote_only", "summary"} <= set(first)
    # filter by skill
    r2 = client.get("/api/candidates", params={"q": "python"}).json()
    assert 0 < r2["count"] < 100
    assert all("python" in " ".join(c["skills"]).lower() or
               "python" in c["title"].lower() or
               "python" in c["name"].lower() for c in r2["candidates"])


def test_recommend_full_inline_profile():
    """The Studio's create-from-scratch flow: an inline profile carrying the
    FULL resume contract (work history, project, education) must rank through
    the same pipeline as stored candidates — rich fields included."""
    profile = {
        "candidate_id": "studio-001",
        "name": "Studio Test",
        "title": "Platform Engineer",
        "skills": ["python", "docker", "kubernetes"],
        "experience_years": 5.5,
        "summary": "Platform engineer who likes automation.",
        "location": "Cairo, Egypt",
        "remote_only": True,
        "work_history": [
            {"company": "Cloud Nine", "title": "Platform Engineer",
             "location": "Cairo, Egypt", "start": "2021-06", "end": None,
             "responsibilities": ["Automate infrastructure with python"],
             "skills_used": ["python", "docker"]},
        ],
        "projects": [
            {"name": "Homelab GitOps", "description": "self-hosted services",
             "tech_stack": ["kubernetes", "docker"], "role": "solo build"},
        ],
        "education": [{"degree": "BSc", "field": "Computer Science",
                       "institution": "AUC", "graduation_year": 2020}],
    }
    r = client.post("/api/recommend", json={"profile": profile, "top_k": 5})
    assert r.status_code == 200
    body = r.json()
    assert body["candidate_id"] == "studio-001"
    assert len(body["ranked"]) == 5


def test_explain_full_inline_profile():
    """Explain must accept the same full inline profile contract."""
    profile = {
        "candidate_id": "studio-002",
        "title": "Data Engineer",
        "skills": ["python", "sql", "airflow"],
        "experience_years": 4,
        "work_history": [
            {"company": "Stream Co", "title": "Data Engineer", "start": "2022-01",
             "end": None, "responsibilities": ["Build airflow DAGs"],
             "skills_used": ["python", "sql", "airflow"]},
        ],
    }
    rec = client.post("/api/recommend", json={"profile": profile, "top_k": 1}).json()
    top = rec["ranked"][0]
    ex = client.post("/api/explain", json={"profile": profile, "job_id": top["job_id"]}).json()
    assert "total" in ex and "matched_skills" in ex
    assert set(ex["matched_skills"]) <= {"python", "sql", "airflow"}


