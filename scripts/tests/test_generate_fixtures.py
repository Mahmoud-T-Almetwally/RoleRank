"""Fixture generator tests: realism invariants + determinism + the committed
corpus staying loadable. These run offline in ~2s (generator is pure)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

_spec = importlib.util.spec_from_file_location(
    "generate_fixtures", REPO / "scripts" / "generate_fixtures.py")
gen = importlib.util.module_from_spec(_spec)
sys.modules["generate_fixtures"] = gen
_spec.loader.exec_module(gen)

from rolerank_core.schemas import CandidateProfile, JobRecord


def _read_jsonl(path: Path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _generate(tmp_path: Path):
    out = tmp_path / "fixtures"
    gen.generate(out, seed=42)
    jobs = [JobRecord(**r) for r in _read_jsonl(out / "jobs.jsonl")]
    cands = [CandidateProfile(**r) for r in _read_jsonl(out / "candidates.jsonl")]
    rel = _read_jsonl(out / "relevance.jsonl")
    return jobs, cands, rel


def _assert_invariants(jobs, cands, rel):
    assert len(jobs) == 200 and len(cands) == 100
    # -- jobs: full postings --
    for j in jobs:
        assert len(j.responsibilities) >= 4, j.job_id
        assert len(j.requirements) >= 3, j.job_id
        assert 1 <= len(j.nice_to_have) <= 3 and len(j.benefits) >= 3
        assert j.employment_type in {"full-time", "part-time", "contract", "internship"}
        assert j.department and j.industry and j.company_size
        if j.salary is not None:
            assert 1000 <= j.salary.min <= j.salary.max <= 5_000_000
        if j.posted_at and j.application_deadline:
            assert j.posted_at < j.application_deadline
        assert j.text_blob()  # searchable
    # -- candidates: full resumes --
    for c in cands:
        assert c.summary and c.location and c.education, c.candidate_id
        assert c.work_history, c.candidate_id
        total = sum(w.duration_months for w in c.work_history)
        assert abs(total - c.experience_years * 12) <= 6, c.candidate_id  # stints ≈ stated years
        current, *past = c.work_history
        assert current.end is None  # first stint = present role
        assert all(w.end for w in past)
        for w in c.work_history:
            assert w.responsibilities and w.skills_used and w.company and w.start
        for p in c.projects:
            assert p.name and p.description and p.tech_stack
        assert "English" in c.languages
        # title/location reflect the CURRENT stint, not the oldest one
        assert c.title == c.work_history[0].title
        assert c.location == c.work_history[0].location
    # -- labels: every candidate has ≥3 relevant jobs --
    by_cand: dict[str, set[str]] = {}
    for row in rel:
        assert row["label"] == 1
        by_cand.setdefault(row["candidate_id"], set()).add(row["job_id"])
    assert len(by_cand) == 100
    assert all(len(v) >= 3 for v in by_cand.values())


def test_generated_corpus_invariants(tmp_path: Path):
    jobs, cands, rel = _generate(tmp_path)
    _assert_invariants(jobs, cands, rel)


def test_generation_is_deterministic(tmp_path: Path):
    gen.generate(tmp_path / "a", seed=42)
    gen.generate(tmp_path / "b", seed=42)  # same seed → identical content

    def strip(path: Path) -> list[str]:
        rows = _read_jsonl(path)
        return [json.dumps({k: v for k, v in r.items() if k != "ingested_at"}, sort_keys=True)
                for r in rows]

    for name in ("jobs.jsonl", "candidates.jsonl", "relevance.jsonl"):
        assert strip(tmp_path / "a" / name) == strip(tmp_path / "b" / name), name


def test_committed_fixtures_satisfy_contract():
    """The committed corpus (what CI and the API run on) must load and obey
    the same invariants as a fresh generation."""
    data = REPO / "data" / "fixtures"
    if not (data / "jobs.jsonl").exists():
        raise AssertionError("committed fixtures missing — run `make data` and commit")
    jobs = [JobRecord(**r) for r in _read_jsonl(data / "jobs.jsonl")]
    cands = [CandidateProfile(**r) for r in _read_jsonl(data / "candidates.jsonl")]
    rel = _read_jsonl(data / "relevance.jsonl")
    _assert_invariants(jobs, cands, rel)
