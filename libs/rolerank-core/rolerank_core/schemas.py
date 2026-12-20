"""Data contracts shared by training, ingestion, and serving."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    """UTC now, seconds precision — used for every provenance timestamp."""
    return datetime.now(UTC).replace(microsecond=0)


class JobRecord(BaseModel):
    """A normalized job posting from any source (fixture, Kaggle, live ATS)."""

    job_id: str
    title: str
    company: str = ""
    location: str = ""
    description: str = ""
    skills: list[str] = Field(default_factory=list)
    seniority: str = ""  # junior | mid | senior | "" (unknown)
    remote: bool = False
    source: str = "fixture"  # fixture | kaggle | greenhouse | lever | remotive
    origin_url: str = ""
    ingested_at: datetime = Field(default_factory=utcnow)

    def text_blob(self) -> str:
        """Single lowercase text blob used by all text-matching baselines."""
        return " ".join([self.title, self.company, self.description, " ".join(self.skills)]).lower()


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

    def text_blob(self) -> str:
        return " ".join([self.title, *self.desired_roles, *self.skills]).lower()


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
