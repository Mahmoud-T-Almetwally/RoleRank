"""API routers: health, jobs browse, recommend, explain."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from rolerank_core.schemas import CandidateProfile

from ..services.recommendation import RecommendationService
from ..store.fixture_store import FixtureStore

router = APIRouter(prefix="/api")


def get_store() -> FixtureStore:  # pragma: no cover - wiring shortcut
    from app.main import store
    return store


@router.get("/health")
def health() -> dict:
    """Liveness + data counts + model version (what monitoring pings)."""
    s = get_store()
    svc = RecommendationService()
    return {
        "status": "ok",
        "env": "fixture-mode",
        "counts": s.counts,
        "model_version": svc.model_version,
    }


@router.get("/jobs")
def list_jobs(
    q: str = Query("", description="Free-text filter over title/company/skills"),
    remote: bool | None = Query(None, description="true = remote only"),
    limit: int = Query(50, ge=1, le=200),
) -> dict:
    s = get_store()
    jobs = s.list_jobs(q=q, remote=remote, limit=limit)
    return {
        "count": len(jobs),
        "jobs": [
            {
                "job_id": j.job_id, "title": j.title, "company": j.company,
                "location": j.location, "skills": j.skills, "seniority": j.seniority,
                "remote": j.remote, "source": j.source,
            }
            for j in jobs
        ],
    }


@router.get("/candidates/{candidate_id}")
def get_candidate(candidate_id: str) -> dict:
    s = get_store()
    c = s.get_candidate(candidate_id)
    if c is None:
        raise HTTPException(status_code=404, detail=f"candidate {candidate_id} not found")
    return {
        "candidate_id": c.candidate_id, "name": c.name, "title": c.title,
        "skills": c.skills, "experience_years": c.experience_years,
        "desired_roles": c.desired_roles, "remote_only": c.remote_only,
    }


@router.post("/recommend")
def recommend(body: dict) -> dict:
    """Rank jobs for a candidate. Body:
    {"candidate_id": "cand-000", "top_k": 10}
    or an inline profile: {"profile": {"skills": [...], "title": "...", "experience_years": 3}, "top_k": 10}
    """
    s = get_store()
    top_k = int(body.get("top_k", 10))
    top_k = max(1, min(top_k, 50))
    if "profile" in body:
        p = body["profile"]
        candidate = CandidateProfile(
            candidate_id=p.get("candidate_id", "adhoc-000"),
            title=p.get("title", ""),
            skills=p.get("skills", []),
            experience_years=float(p.get("experience_years", 0)),
            desired_roles=p.get("desired_roles", []),
            remote_only=bool(p.get("remote_only", False)),
        )
    else:
        cid = body.get("candidate_id")
        candidate = s.get_candidate(cid) if cid else None
        if candidate is None:
            raise HTTPException(status_code=404, detail=f"candidate {cid} not found")
    svc = RecommendationService()
    rec = svc.recommend(candidate, s.jobs, top_k=top_k)
    by_id = {j.job_id: j for j in s.jobs}
    return {
        "candidate_id": rec.candidate_id,
        "model_version": rec.model_version,
        "ranked": [
            {
                "job_id": r.job_id, "score": r.score,
                "title": by_id[r.job_id].title,
                "company": by_id[r.job_id].company,
                "location": by_id[r.job_id].location,
                "skills": by_id[r.job_id].skills,
                "remote": by_id[r.job_id].remote,
            }
            for r in rec.ranked
        ],
    }


@router.post("/explain")
def explain(body: dict) -> dict:
    """Feature-level score breakdown for one (candidate, job) pair.

    Accepts a stored candidate_id OR an inline profile (same contract as
    /api/recommend) — inline recommendations must be explainable too.
    """
    s = get_store()
    cand_id, job_id = body.get("candidate_id"), body.get("job_id")
    job = s.get_job(job_id) if job_id else None
    if "profile" in body:
        p = body["profile"]
        candidate = CandidateProfile(
            candidate_id=p.get("candidate_id", "adhoc-000"),
            title=p.get("title", ""),
            skills=p.get("skills", []),
            experience_years=float(p.get("experience_years", 0)),
            desired_roles=p.get("desired_roles", []),
            remote_only=bool(p.get("remote_only", False)),
        )
    else:
        candidate = s.get_candidate(cand_id) if cand_id else None
    if job is None:
        raise HTTPException(status_code=404, detail=f"job {job_id} not found")
    if candidate is None:
        raise HTTPException(status_code=404, detail=f"candidate {cand_id} not found")
    b = RecommendationService().explain(job, candidate)
    d = b.model_dump()
    d.update({"job_id": job.job_id, "candidate_id": candidate.candidate_id,
              "job_title": job.title, "weights": {"skill": 0.55, "title": 0.25,
              "seniority": 0.10, "remote": 0.10}})
    return d
