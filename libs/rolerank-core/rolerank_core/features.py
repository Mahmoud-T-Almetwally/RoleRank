"""Pair features shared by retrieval (Phase 3) and LTR re-ranking (Phase 4).

One module, imported by BOTH training (pipelines/training) and serving
(apps/api): a (candidate, job) pair must become the exact same feature
vector offline and online — train/serve skew is the bug this file exists
to prevent (docs/ARCHITECTURE.md "Data flow contract" #2).

Feature groups, deliberately built on the *rich* Phase-1 fields (previous
jobs, per-stint responsibilities/skills, projects, education), not just the
flat skill lists the v0 ranker saw:
  - skill overlap (declared skills, plus skills mined from work history)
  - title / career-track match against the candidate's full title history
  - responsibilities text overlap (job responsibilities vs resume prose)
  - seniority and experience fit
  - logistics: remote, location, employment type
  - signals: recency of the stint that matched, project stack overlap

Pure functions, no I/O, no heavy deps — importable from the API process.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from .schemas import CandidateProfile, JobRecord
from .text import STOPWORDS, tokenize

# Tokens that carry no matching signal in titles (every role has them).
_TITLE_STOP = STOPWORDS | {"engineer", "developer", "senior", "junior", "lead",
                           "principal", "staff", "associate", "technical"}

SENIORITY_ORDER = {"junior": 0, "mid": 1, "senior": 2}
# Years bands mirror the fixture generator's SENIORITY_BAND_YEARS.
SENIORITY_BAND_YEARS = {"junior": (0.5, 2), "mid": (2, 5), "senior": (5, 8)}


def _norm_set(items: list[str]) -> set[str]:
    return {s.strip().lower() for s in items if s and s.strip()}


def candidate_skill_set(candidate: CandidateProfile) -> set[str]:
    """Declared skills PLUS every skill used in any work stint or project —
    a resume says more than its skills line. Cached on the instance: this is
    called once per (candidate × job) pair at serve time and the result never
    changes for a loaded record."""
    cached = getattr(candidate, "_skill_set_cache", None)
    if cached is not None:
        return cached
    skills = _norm_set(candidate.skills)
    for w in candidate.work_history:
        skills |= _norm_set(w.skills_used)
    for p in candidate.projects:
        skills |= _norm_set(p.tech_stack)
    try:
        object.__setattr__(candidate, "_skill_set_cache", skills)
    except (AttributeError, TypeError):  # pragma: no cover - exotic models
        pass
    return skills


def job_skill_set(job: JobRecord) -> set[str]:
    """Job skills PLUS skills named in requirements text (mined via the
    ESCO-anchored lexicon so 'PyTorch' in prose matches 'pytorch' in a list).
    Cached: the tag_skills regex scan is the most expensive feature and its
    result is immutable per record."""
    cached = getattr(job, "_skill_set_cache", None)
    if cached is not None:
        return cached
    from .skills import tag_skills

    skills = _norm_set(job.skills)
    for req in job.requirements:
        skills |= set(tag_skills(req))
    try:
        object.__setattr__(job, "_skill_set_cache", skills)
    except (AttributeError, TypeError):  # pragma: no cover
        pass
    return skills


def title_tokens(title: str) -> set[str]:
    """Signal-bearing tokens of a role title."""
    return {t for t in tokenize(title) if t not in _TITLE_STOP}


def candidate_title_history(candidate: CandidateProfile) -> list[str]:
    """All titles the candidate has held, newest first — previous jobs are
    first-class matching signal (user requirement), not just current title."""
    titles = [w.title for w in candidate.work_history if w.title]
    if candidate.title and candidate.title not in titles:
        titles.insert(0, candidate.title)
    return titles


def skill_features(candidate: CandidateProfile, job: JobRecord) -> dict:
    """Overlap between the candidate's full skill inventory and the job's
    skill set (list + requirements prose)."""
    cskills = candidate_skill_set(candidate)
    jskills = job_skill_set(job)
    matched = cskills & jskills
    missing = jskills - cskills
    denom = max(len(jskills), 1)
    return {
        "skill_overlap": len(matched),
        "skill_overlap_ratio": round(len(matched) / denom, 6),
        # overlap relative to what the candidate claims (coverage of the resume)
        "skill_coverage_of_candidate": round(len(matched) / max(len(cskills), 1), 6),
        "matched_skills": sorted(matched),
        "missing_skills": sorted(missing),
    }


def title_features(candidate: CandidateProfile, job: JobRecord) -> dict:
    """Match job title against the candidate's current title, desired roles,
    and FULL title history (previous jobs count, weighted toward recent)."""
    jtokens = title_tokens(job.title)
    best_current = 0.0
    if jtokens:
        ctokens = title_tokens(candidate.title) | {
            t for r in candidate.desired_roles for t in title_tokens(r)
        }
        best_current = len(ctokens & jtokens) / len(jtokens)
    best_history, recent_weight = 0.0, 0.0
    history = candidate_title_history(candidate)
    for i, t in enumerate(history):
        ttokens = title_tokens(t)
        if not jtokens or not ttokens:
            continue
        sim = len(ttokens & jtokens) / len(jtokens)
        best_history = max(best_history, sim)
        if i == 0:  # most recent / current role
            recent_weight = sim
    return {
        "title_match": round(best_current, 6),
        "title_match_history": round(best_history, 6),
        "title_match_recent_role": round(recent_weight, 6),
    }


def responsibility_features(candidate: CandidateProfile, job: JobRecord) -> dict:
    """Responsibilities overlap: do the things this job asks for appear in the
    candidate's resume prose (stint responsibilities, summary, projects)?"""
    if not job.responsibilities:
        return {"resp_overlap": 0.0, "resp_overlap_ratio": 0.0}
    # resume prose: every stint's responsibilities + summary + project descriptions
    prose_parts: list[str] = [candidate.summary]
    for w in candidate.work_history:
        prose_parts.extend(w.responsibilities)
    for p in candidate.projects:
        prose_parts.append(p.description)
    resume_tokens: set[str] = set()
    for part in prose_parts:
        resume_tokens |= set(tokenize(part))
    hits = 0
    for resp in job.responsibilities:
        rtokens = set(tokenize(resp))
        if rtokens and rtokens <= resume_tokens:
            hits += 1
    return {
        # fraction of the job's responsibility lines the resume fully covers
        "resp_overlap": hits,
        "resp_overlap_ratio": round(hits / len(job.responsibilities), 6),
    }


def seniority_features(candidate: CandidateProfile, job: JobRecord) -> dict:
    """Years-of-experience fit against the job's seniority band and its
    stated required_experience_years (a Phase-1 field)."""
    yrs = candidate.experience_years
    lo, hi = SENIORITY_BAND_YEARS.get(job.seniority, (0.0, 99.0))
    in_band = 1.0 if lo <= yrs <= hi else 0.0
    if lo <= yrs <= hi:
        band_fit = 1.0
    else:
        dist = min(abs(yrs - lo), abs(yrs - hi))
        band_fit = max(0.0, 1.0 - dist / 5.0)
    req_gap = 0.0
    if job.required_experience_years is not None:
        req_gap = round(yrs - job.required_experience_years, 4)
    return {
        "seniority_fit": round(band_fit, 6),
        "seniority_in_band": in_band,
        "experience_gap_years": req_gap,
        "experience_over_required": 1.0 if req_gap >= 0 else 0.0,
    }


def logistics_features(candidate: CandidateProfile, job: JobRecord) -> dict:
    """Remote / location / employment-type compatibility."""
    remote_fit = 1.0 if (not candidate.remote_only) or job.remote else 0.0
    # same metro if both carry a location (exact city string match — coarse
    # but honest; no geo inference without real geo data)
    same_metro = 0.0
    if candidate.location and job.location:
        same_metro = 1.0 if _same_city(candidate.location, job.location) else 0.0
    loc_ok = 1.0
    if candidate.preferred_locations:
        prefs = {p.lower() for p in candidate.preferred_locations}
        jl = job.location.lower()
        remote_pref = any("remote" in p for p in prefs)
        loc_ok = 1.0 if (job.remote and remote_pref) or jl in prefs or not prefs else 0.0
        if not loc_ok and _same_city(candidate.location, job.location):
            loc_ok = 0.5  # same metro softens a mismatch
    emp_fit = 1.0
    if candidate.employment_type_preference and job.employment_type:
        emp_fit = 1.0 if candidate.employment_type_preference == job.employment_type else 0.0
    return {
        "remote_fit": remote_fit,
        "location_fit": loc_ok,
        "same_metro": same_metro,
        "employment_type_fit": emp_fit,
    }


_CITY_RE = re.compile(r"^[^,]+")


def _same_city(a: str, b: str) -> bool:
    """'Cairo, Egypt' vs 'Cairo, Egypt' → True; remote strings never match."""
    if "remote" in a.lower() or "remote" in b.lower():
        return False
    ca, cb = _CITY_RE.match(a.strip()).group(0), _CITY_RE.match(b.strip()).group(0)
    return ca.lower() == cb.lower()


def project_features(candidate: CandidateProfile, job: JobRecord) -> dict:
    """Side-project signal: stack overlap with the job's skills."""
    jskills = job_skill_set(job)
    proj_stacks: list[set[str]] = []
    for p in candidate.projects:
        stack = _norm_set(p.tech_stack)
        if stack:
            proj_stacks.append(stack)
    if not proj_stacks or not jskills:
        return {"project_stack_overlap": 0.0, "has_projects": 0.0}
    overlaps = [len(s & jskills) / max(len(jskills), 1) for s in proj_stacks]
    return {
        "project_stack_overlap": round(max(overlaps), 6),
        "has_projects": 1.0,
    }


def recency_features(candidate: CandidateProfile, job: JobRecord) -> dict:
    """Does the candidate's *current or most recent* stint already use the
    skills this job needs? Recent beats decade-old experience."""
    jskills = job_skill_set(job)
    if not candidate.work_history or not jskills:
        return {"recent_skill_use": 0.0, "freshness": 0.0}
    recent = candidate.work_history[0]
    recent_skills = _norm_set(recent.skills_used)
    overlap = len(recent_skills & jskills) / max(len(jskills), 1)
    # freshness: fraction of job skills the candidate used recently
    return {
        "recent_skill_use": round(overlap, 6),
        "freshness": round(overlap, 6),
    }


# Ordered feature list — the LTR model's column contract. Order matters:
# the trained artifact stores indices into this list, so appending is safe
# but reordering breaks every saved model (guarded by a parity test).
LTR_FEATURES: list[str] = [
    "skill_overlap",
    "skill_overlap_ratio",
    "skill_coverage_of_candidate",
    "title_match",
    "title_match_history",
    "title_match_recent_role",
    "resp_overlap",
    "resp_overlap_ratio",
    "seniority_fit",
    "seniority_in_band",
    "experience_gap_years",
    "experience_over_required",
    "remote_fit",
    "location_fit",
    "same_metro",
    "employment_type_fit",
    "project_stack_overlap",
    "has_projects",
    "recent_skill_use",
    "retrieval_score",
]

# Features that must stay in [0, 1] for the JSON export / explainer.
_UNIT = {"skill_overlap": (0, 30), "resp_overlap": (0, 10), "experience_gap_years": (-15, 15)}


def pair_features(candidate: CandidateProfile, job: JobRecord,
                  retrieval_score: float | None = None) -> dict[str, float]:
    """All LTR features for one (candidate, job) pair. `retrieval_score`
    (dual-encoder cosine, Phase 3) is threaded through so the re-ranker sees
    the first-stage score — the classic two-stage pattern."""
    feats = {}
    feats.update(skill_features(candidate, job))
    feats.update(title_features(candidate, job))
    feats.update(responsibility_features(candidate, job))
    feats.update(seniority_features(candidate, job))
    feats.update(logistics_features(candidate, job))
    feats.update(project_features(candidate, job))
    feats.update(recency_features(candidate, job))
    feats["retrieval_score"] = float(retrieval_score if retrieval_score is not None else 0.0)
    return feats


def feature_vector(candidate: CandidateProfile, job: JobRecord,
                   retrieval_score: float | None = None) -> list[float]:
    """Features in LTR_FEATURES order — the exact column layout training
    and serving both use."""
    f = pair_features(candidate, job, retrieval_score)
    return [float(f.get(name, 0.0)) for name in LTR_FEATURES]


# --------------------------------------------------------------------------
# Dual-encoder text fields: how a resume / posting becomes embedding input.
# Skill-side ONLY (Phase-3 finding, docs/DECISIONS.md #12): the fixture labels
# are literal skill-set coverage, so title/responsibility text in the towers
# only dilutes retrieval — those rich fields power the LTR stage instead.
# IDF weighting (learned at fit time, exported with the artifact) supplies
# the discriminative signal raw counts lack.
# --------------------------------------------------------------------------

def candidate_embedding_fields(candidate: CandidateProfile) -> list[tuple[str, str]]:
    """(field, value) skill pairs for the query tower — weighted by career
    recency: the current stint's skills repeat 3×, the previous 2×, the one
    before 1×, so recent experience dominates the embedding."""
    fields: list[tuple[str, str]] = []
    for s in candidate.skills:
        fields.append(("skill", s.lower()))
    # recent stints weigh more (previous jobs are first-class signal here)
    for i, w in enumerate(candidate.work_history[:3]):
        weight = 3 - i
        for s in w.skills_used:
            for _ in range(weight):
                fields.append(("skill", s.lower()))
    for p in candidate.projects:
        for s in p.tech_stack:
            fields.append(("skill", s.lower()))
    return fields


def job_embedding_fields(job: JobRecord) -> list[tuple[str, str]]:
    """(field, value) skill pairs for the document tower: listed skills plus
    skills mined from requirements prose (ESCO-anchored tagger) — a posting
    says more than its skills line."""
    from .skills import tag_skills

    fields: list[tuple[str, str]] = []
    for s in job.skills:
        fields.append(("skill", s.lower()))
    for req in job.requirements:
        for s in tag_skills(req):
            fields.append(("skill", s))
    return fields


def sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    z = math.exp(x)
    return z / (1.0 + z)


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity between two sparse {feature: weight} dicts rendered
    as equal-length lists (kept general; the encoders use dict form)."""
    num = sum(x * y for x, y in zip(a, b, strict=True))
    da = math.sqrt(sum(x * x for x in a))
    db = math.sqrt(sum(y * y for y in b))
    if da == 0 or db == 0:
        return 0.0
    return num / (da * db)


def field_counter(fields: list[tuple[str, str]]) -> Counter[str]:
    """(field, value) pairs → weighted Counter over 'field:value' strings."""
    c: Counter[str] = Counter()
    for f, v in fields:
        c[f"{f}:{v}"] += 1
    return c
