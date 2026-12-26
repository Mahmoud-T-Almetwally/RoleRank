"""API routers: health, jobs browse, candidate profiles, recommend, explain."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from rolerank_core.schemas import CandidateProfile, Education, Project, WorkExperience

from ..services.recommendation import RecommendationService
from ..store.fixture_store import FixtureStore

router = APIRouter(prefix="/api")


def get_store() -> FixtureStore:  # pragma: no cover - wiring shortcut
    from app.main import store
    return store


_svc = None


def get_service():  # pragma: no cover - wiring shortcut
    """Cached RecommendationService: artifacts load once, job embeddings
    cache across requests — the p95<300ms requirement (PLAN.md Phase 4)
    is unreachable if every request re-loads JSON and re-embeds the corpus."""
    global _svc
    if _svc is None:
        _svc = RecommendationService()
    return _svc


def _salary_label(job) -> str:
    return job.salary.display() if job.salary else ""


def _inline_candidate(p: dict) -> CandidateProfile:
    """Build a full CandidateProfile from an inline JSON profile (the Studio's
    create-from-scratch / customize flow). Accepts the complete resume contract
    — work history, projects, education — so rich fields feed the same LTR
    feature pipeline stored candidates use. Tolerant of partial input: the
    v0 quick-form (skills + title + years) still works unchanged."""
    return CandidateProfile(
        candidate_id=p.get("candidate_id", "adhoc-000"),
        name=p.get("name", ""),
        title=p.get("title", ""),
        skills=list(p.get("skills", []) or []),
        experience_years=float(p.get("experience_years", 0) or 0),
        desired_roles=list(p.get("desired_roles", []) or []),
        remote_only=bool(p.get("remote_only", False)),
        summary=p.get("summary", ""),
        location=p.get("location", ""),
        preferred_locations=list(p.get("preferred_locations", []) or []),
        languages=list(p.get("languages", []) or []),
        employment_type_preference=p.get("employment_type_preference", ""),
        work_history=[WorkExperience(**w) for w in p.get("work_history", []) or []],
        projects=[Project(**pr) for pr in p.get("projects", []) or []],
        education=[Education(**e) for e in p.get("education", []) or []],
    )


@router.get("/health")
def health() -> dict:
    """Liveness + data counts + model version (what monitoring pings)."""
    s = get_store()
    svc = get_service()
    return {
        "status": "ok",
        "env": "fixture-mode" if not s.live_jobs else "fixture+live",
        "counts": s.counts,
        "model_version": svc.model_version,
    }


@router.get("/jobs")
def list_jobs(
    q: str = Query("", description="Free-text filter over title/company/skills/description"),
    remote: bool | None = Query(None, description="true = remote only"),
    source: str | None = Query(None, description="filter by source (fixture|greenhouse|remotive|arbeitnow|jobicy)"),
    limit: int = Query(50, ge=1, le=200),
) -> dict:
    s = get_store()
    jobs = s.list_jobs(q=q, remote=remote, source=source, limit=limit)
    return {
        "count": len(jobs),
        "jobs": [
            {
                "job_id": j.job_id, "title": j.title, "company": j.company,
                "location": j.location, "skills": j.skills, "seniority": j.seniority,
                "remote": j.remote, "source": j.source,
                "employment_type": j.employment_type, "industry": j.industry,
                "department": j.department, "salary": _salary_label(j),
                "posted_at": j.posted_at.isoformat() if j.posted_at else None,
            }
            for j in jobs
        ],
    }


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    """Full posting: description, responsibilities, requirements, benefits."""
    s = get_store()
    j = s.get_job(job_id)
    if j is None:
        raise HTTPException(status_code=404, detail=f"job {job_id} not found")
    return {
        "job_id": j.job_id, "title": j.title, "company": j.company,
        "location": j.location, "description": j.description,
        "skills": j.skills, "seniority": j.seniority, "remote": j.remote,
        "source": j.source, "origin_url": j.origin_url,
        "employment_type": j.employment_type, "department": j.department,
        "industry": j.industry, "company_size": j.company_size,
        "salary": j.salary.model_dump() if j.salary else None,
        "responsibilities": j.responsibilities, "requirements": j.requirements,
        "nice_to_have": j.nice_to_have, "benefits": j.benefits,
        "required_experience_years": j.required_experience_years,
        "posted_at": j.posted_at.isoformat() if j.posted_at else None,
        "application_deadline": j.application_deadline.isoformat() if j.application_deadline else None,
    }


def _candidate_summary(c) -> dict:
    """Light row for the candidates browser (the Studio list): enough to
    pick a candidate without shipping 100 full resumes over the wire."""
    return {
        "candidate_id": c.candidate_id,
        "name": c.name,
        "title": c.title,
        "skills": c.skills,
        "experience_years": c.experience_years,
        "location": c.location,
        "remote_only": c.remote_only,
        "desired_roles": c.desired_roles,
        "summary": c.summary,
    }


@router.get("/candidates")
def list_candidates(q: str = Query("", description="Filter by name/title/skill"),
                     limit: int = Query(100, ge=1, le=200)) -> dict:
    """Candidate browser: id, name, title, top skills, seniority — powers
    the SPA's candidate picker (search + customize + create flow)."""
    s = get_store()
    qn = q.strip().lower()
    out = []
    for c in s.candidates:
        if qn and qn not in f"{c.name} {c.title} {' '.join(c.skills)}".lower():
            continue
        out.append(_candidate_summary(c))
        if len(out) >= limit:
            break
    return {"count": len(out), "candidates": out}


@router.get("/candidates/{candidate_id}")
def get_candidate(candidate_id: str) -> dict:
    """Full resume: summary, work history, projects, education, languages."""
    s = get_store()
    c = s.get_candidate(candidate_id)
    if c is None:
        raise HTTPException(status_code=404, detail=f"candidate {candidate_id} not found")
    return {
        "candidate_id": c.candidate_id, "name": c.name, "title": c.title,
        "skills": c.skills, "experience_years": c.experience_years,
        "desired_roles": c.desired_roles, "remote_only": c.remote_only,
        "summary": c.summary, "location": c.location,
        "preferred_locations": c.preferred_locations,
        "languages": c.languages,
        "employment_type_preference": c.employment_type_preference,
        "work_history": [
            {
                "company": w.company, "title": w.title, "location": w.location,
                "start": w.start, "end": w.end or "Present",
                "duration": w.display_duration(),
                "responsibilities": w.responsibilities, "skills_used": w.skills_used,
            }
            for w in c.work_history
        ],
        "projects": [p.model_dump() for p in c.projects],
        "education": [e.model_dump() for e in c.education],
    }


@router.post("/recommend")
def recommend(body: dict) -> dict:
    """Rank jobs for a candidate. Body:
    {"candidate_id": "cand-000", "top_k": 10}
    or an inline profile: {"profile": {"skills": [...], "title": "...", "experience_years": 3}, "top_k": 10}

    Inline profiles accept the FULL resume contract (work_history, projects,
    education, languages, preferences) — the same fields stored candidates
    carry — so a candidate built from scratch in the Studio ranks through
    the identical feature pipeline (no train/serve skew).
    """
    s = get_store()
    top_k = int(body.get("top_k", 10))
    top_k = max(1, min(top_k, 50))
    if "profile" in body:
        p = body["profile"]
        candidate = _inline_candidate(p)
    else:
        cid = body.get("candidate_id")
        candidate = s.get_candidate(cid) if cid else None
        if candidate is None:
            raise HTTPException(status_code=404, detail=f"candidate {cid} not found")
    svc = get_service()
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
                "employment_type": by_id[r.job_id].employment_type,
                "salary": _salary_label(by_id[r.job_id]),
                "source": by_id[r.job_id].source,
            }
            for r in rec.ranked
        ],
    }


@router.post("/explain")
def explain(body: dict) -> dict:
    """Feature-level score breakdown for one (candidate, job) pair.

    Two-stage mode (Phase 4): retrieval cosine + all LTR pair-feature values
    + leave-one-out feature attributions (which features moved the score).
    Fallback mode: the v0 four-feature weighted breakdown (same contract as
    always). Accepts a stored candidate_id OR an inline profile (same
    contract as /api/recommend) — inline recommendations must be explainable too.
    """
    s = get_store()
    cand_id, job_id = body.get("candidate_id"), body.get("job_id")
    job = s.get_job(job_id) if job_id else None
    if "profile" in body:
        candidate = _inline_candidate(body["profile"])
    else:
        candidate = s.get_candidate(cand_id) if cand_id else None
    if job is None:
        raise HTTPException(status_code=404, detail=f"job {job_id} not found")
    if candidate is None:
        raise HTTPException(status_code=404, detail=f"candidate {cand_id} not found")
    svc = get_service()
    b = svc.explain(job, candidate)
    if isinstance(b, dict):  # two-stage: rich feature breakdown
        d = dict(b)
    else:  # fallback: v0 ScoreBreakdown + weights
        d = b.model_dump()
        d["pipeline"] = "rule-based-fallback"
    d.update({"job_id": job.job_id, "candidate_id": candidate.candidate_id,
              "job_title": job.title})
    if "weights" not in d:  # v0 consumers (web explainer) expect weights
        d["weights"] = ({"skill": 0.55, "title": 0.25, "seniority": 0.10, "remote": 0.10}
                        if d["pipeline"] == "rule-based-fallback" else {})
    return d
