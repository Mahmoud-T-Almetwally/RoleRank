"""Fixture-backed data store: jsonl files → JobRecord/CandidateProfile/relevance labels.

This is the zero-config default. Postgres (Phase 5) plugs in behind the same
interface, so the API layer never learns about storage details.
"""

from __future__ import annotations

import json
from pathlib import Path

from rolerank_core.schemas import CandidateProfile, JobRecord


def load_jobs(path: Path) -> list[JobRecord]:
    with open(path, encoding="utf-8") as f:
        return [JobRecord(**json.loads(line)) for line in f if line.strip()]


def load_candidates(path: Path) -> list[CandidateProfile]:
    with open(path, encoding="utf-8") as f:
        return [CandidateProfile(**json.loads(line)) for line in f if line.strip()]


def load_relevance(path: Path) -> list[tuple[str, str, int]]:
    out: list[tuple[str, str, int]] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            out.append((row["candidate_id"], row["job_id"], int(row["label"])))
    return out


class FixtureStore:
    """Load-once, index-in-memory store over data/fixtures."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.jobs: list[JobRecord] = load_jobs(self.data_dir / "jobs.jsonl")
        self.candidates: list[CandidateProfile] = load_candidates(self.data_dir / "candidates.jsonl")
        self.relevance: list[tuple[str, str, int]] = load_relevance(self.data_dir / "relevance.jsonl")
        self._jobs_by_id = {j.job_id: j for j in self.jobs}
        self._cands_by_id = {c.candidate_id: c for c in self.candidates}

    # -- jobs --
    def list_jobs(self, q: str = "", remote: bool | None = None, limit: int = 50) -> list[JobRecord]:
        qn = q.strip().lower()
        out = []
        for j in self.jobs:
            if qn and qn not in j.text_blob():
                continue
            if remote is True and not j.remote:
                continue
            out.append(j)
            if len(out) >= limit:
                break
        return out

    def get_job(self, job_id: str) -> JobRecord | None:
        return self._jobs_by_id.get(job_id)

    # -- candidates --
    def get_candidate(self, candidate_id: str) -> CandidateProfile | None:
        return self._cands_by_id.get(candidate_id)

    @property
    def counts(self) -> dict[str, int]:
        return {"jobs": len(self.jobs), "candidates": len(self.candidates),
                "relevance_pairs": len(self.relevance)}
