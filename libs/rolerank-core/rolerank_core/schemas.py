"""Data contracts shared by training, ingestion, and serving.

Phase 1 expanded both sides of the retrieval problem:
- JobRecord now carries a full posting: responsibilities, requirements,
  nice-to-haves, benefits, salary, employment type, department/industry.
- CandidateProfile now carries a full resume: personal summary, work history
  (company/title/location/dates/responsibilities per stint), side projects,
  education, languages.

All new fields default so older records (and the first live snapshot) keep
parsing — one contract, no drift between training and serving.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    """UTC now, seconds precision — used for every provenance timestamp."""
    return datetime.now(UTC).replace(microsecond=0)


def months_between(start: str, end: str | None, ref: str = "2026-12") -> int:
    """Whole months between two YYYY-MM strings. `end=None` means "present"
    and is resolved against `ref` (fixed default → deterministic fixtures)."""
    sy, sm = (int(x) for x in start.split("-")[:2])
    ey, em = (int(x) for x in (end or ref).split("-")[:2])
    return max(0, (ey - sy) * 12 + (em - sm))


class SalaryRange(BaseModel):
    """Normalized salary band from any source. min/max are None (not zero!)
    when not disclosed — never invent a number a listing didn't state."""

    currency: str = "USD"  # ISO 4217 code
    min: float | None = None
    max: float | None = None
    period: str = "year"  # year | month | hour
    raw: str = ""  # verbatim upstream string, kept for provenance

    def display(self) -> str:
        """Human label, e.g. '$120k–$150k / year' or 'Salary not disclosed'."""
        if self.min is None and self.max is None:
            return "Salary not disclosed"
        sym = {"USD": "$", "EUR": "€", "GBP": "£"}.get(self.currency, f"{self.currency} ")
        lo = f"{sym}{self.min / 1000:.0f}k" if self.min is not None else ""
        hi = f"{sym}{self.max / 1000:.0f}k" if self.max is not None else ""
        band = lo if lo and lo == hi else f"{lo}–{hi}" if (lo or hi) else "not disclosed"
        return f"{band} / {self.period}"


class WorkExperience(BaseModel):
    """One employment stint on a candidate's resume."""

    company: str
    title: str
    location: str = ""
    start: str  # YYYY-MM
    end: str | None = None  # YYYY-MM; None = current role ("present")
    responsibilities: list[str] = Field(default_factory=list)
    skills_used: list[str] = Field(default_factory=list)

    @property
    def duration_months(self) -> int:
        return months_between(self.start, self.end)

    def display_duration(self) -> str:
        y, m = divmod(self.duration_months, 12)
        parts = []
        if y:
            parts.append(f"{y} yr{'s' if y != 1 else ''}")
        if m:
            parts.append(f"{m} mo{'s' if m != 1 else ''}")
        return " ".join(parts) or "new role"


class Project(BaseModel):
    """A personal / open-source / side project on a resume."""

    name: str
    description: str = ""
    tech_stack: list[str] = Field(default_factory=list)
    role: str = ""  # e.g. "solo build", "tech lead"
    link: str = ""  # repo or live URL (synthetic placeholder in fixture data)


class Education(BaseModel):
    """One degree/diploma entry."""

    degree: str  # BSc | MSc | PhD | Bootcamp ...
    field: str = ""
    institution: str = ""
    graduation_year: int | None = None


class JobRecord(BaseModel):
    """A normalized job posting from any source (fixture, live API)."""

    job_id: str
    title: str
    company: str = ""
    location: str = ""
    description: str = ""
    skills: list[str] = Field(default_factory=list)
    seniority: str = ""  # junior | mid | senior | "" (unknown)
    remote: bool = False
    source: str = "fixture"  # fixture | greenhouse | remotive | arbeitnow | jobicy
    origin_url: str = ""
    ingested_at: datetime = Field(default_factory=utcnow)
    # -- Phase 1: full posting attributes --
    employment_type: str = ""  # full-time | part-time | contract | internship | ""
    department: str = ""
    industry: str = ""
    company_size: str = ""  # e.g. "51-200"
    salary: SalaryRange | None = None
    responsibilities: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=list)
    nice_to_have: list[str] = Field(default_factory=list)
    benefits: list[str] = Field(default_factory=list)
    required_experience_years: float | None = None
    posted_at: datetime | None = None
    application_deadline: datetime | None = None

    def text_blob(self) -> str:
        """Single lowercase text blob used by all text-matching baselines."""
        parts = [
            self.title, self.company, self.location, self.description,
            " ".join(self.skills), " ".join(self.responsibilities),
            " ".join(self.requirements), " ".join(self.nice_to_have),
            self.department, self.industry,
        ]
        return " ".join(p for p in parts if p).lower()


class CandidateProfile(BaseModel):
    """A candidate (resume) — the query side of the retrieval system."""

    candidate_id: str
    name: str = ""
    title: str = ""
    skills: list[str] = Field(default_factory=list)
    experience_years: float = 0.0
    preferred_locations: list[str] = Field(default_factory=list)
    desired_roles: list[str] = Field(default_factory=list)
    remote_only: bool = False
    # -- Phase 1: full resume attributes --
    summary: str = ""  # personal description / "about me"
    location: str = ""
    work_history: list[WorkExperience] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    employment_type_preference: str = ""  # full-time | contract | ...

    def text_blob(self) -> str:
        """Lowercase blob over the whole resume: title, roles, skills, summary,
        every stint's responsibilities and every project's stack."""
        parts = [
            self.title, *self.desired_roles, *self.skills, self.summary,
            *(f"{w.title} at {w.company} {' '.join(w.responsibilities)}" for w in self.work_history),
            *(f"{p.name} {p.description} {' '.join(p.tech_stack)}" for p in self.projects),
            *(f"{e.degree} {e.field}" for e in self.education),
        ]
        return " ".join(p for p in parts if p).lower()


class ScoreBreakdown(BaseModel):
    """Feature-level explanation of a (job, candidate) score — powers /explain."""

    skill_overlap: float = 0.0
    skill_overlap_ratio: float = 0.0
    title_match: float = 0.0
    seniority_fit: float = 0.0
    remote_fit: float = 0.0
    total: float = 0.0
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)


class RankedJob(BaseModel):
    job_id: str
    score: float
    breakdown: ScoreBreakdown | None = None


class Recommendation(BaseModel):
    candidate_id: str
    model_version: str
    ranked: list[RankedJob]
    meta: dict[str, Any] = Field(default_factory=dict)
