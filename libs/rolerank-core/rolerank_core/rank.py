"""Deterministic hand-crafted ranker: the v0 champion the ML models must beat.

Feature weights are fixed (see docs/PLAN.md Phase 2): this is the baseline that
anchors every promotion-gate comparison, and also powers /explain at runtime
because it produces a fully interpretable ScoreBreakdown.
"""

from __future__ import annotations

from rolerank_core.schemas import CandidateProfile, JobRecord, ScoreBreakdown

# Feature weights — the "model parameters" of the v0 baseline.
W_SKILL = 0.55
W_TITLE = 0.25
W_SENIORITY = 0.10
W_REMOTE = 0.10

SENIORITY_ORDER = {"junior": 0, "mid": 1, "senior": 2}


def _norm(s: str) -> str:
    return s.strip().lower()


def score_breakdown(job: JobRecord, cand: CandidateProfile) -> ScoreBreakdown:
    """Fully interpretable per-pair score. Deterministic, pure, no I/O."""
    cand_skills = {_norm(s) for s in cand.skills}
    job_skills = {_norm(s) for s in job.skills}
    matched = sorted(cand_skills & job_skills)
    missing = sorted(job_skills - cand_skills)
    denom = max(len(job_skills), 1)
    overlap_ratio = len(matched) / denom
    skill_score = overlap_ratio  # 0..1

    # Title/role: token overlap between candidate roles/title and job title.
    cand_tokens = set(_norm(f"{cand.title} {' '.join(cand.desired_roles)}").split())
    job_tokens = set(_norm(job.title).split()) - {"&", "-", "–", "—"}
    title_score = len(cand_tokens & job_tokens) / max(len(job_tokens), 1) if job_tokens else 0.0

    # Seniority: distance between candidate years and job seniority band.
    band = {"junior": (0, 2), "mid": (2, 5), "senior": (5, 99)}
    lo, hi = band.get(job.seniority, (0, 99))
    yrs = cand.experience_years
    seniority_score = 1.0 if lo <= yrs <= hi else max(0.0, 1.0 - (min(abs(yrs - lo), abs(yrs - hi)) / 5.0))

    # Remote fit: candidate needs remote but job is not remote → 0.
    remote_score = 1.0 if (not cand.remote_only) or job.remote else 0.0

    total = (
        W_SKILL * skill_score
        + W_TITLE * title_score
        + W_SENIORITY * seniority_score
        + W_REMOTE * remote_score
    )
    return ScoreBreakdown(
        skill_overlap=len(matched),
        skill_overlap_ratio=round(skill_score, 4),
        title_match=round(title_score, 4),
        seniority_fit=round(seniority_score, 4),
        remote_fit=remote_score,
        total=round(total, 4),
        matched_skills=matched,
        missing_skills=missing,
    )


def rank_jobs_for_candidate(
    candidate: CandidateProfile, jobs: list[JobRecord], top_k: int = 10
) -> list[tuple[str, float]]:
    """Rank all jobs for one candidate. Returns (job_id, score) sorted desc, ties by job_id."""
    scored = [(job.job_id, score_breakdown(job, candidate).total) for job in jobs]
    scored.sort(key=lambda t: (-t[1], t[0]))
    return scored[:top_k]
