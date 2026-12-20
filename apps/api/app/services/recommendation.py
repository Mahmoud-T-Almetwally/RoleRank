"""Recommendation service: thin orchestration over rolerank-core ranker.

The v0 "model" is the hand-crafted ranker in rolerank_core.rank; when a trained
model is promoted (Phase 3+), this module swaps its scoring function without
changing the API contract.
"""

from __future__ import annotations

from rolerank_core.rank import rank_jobs_for_candidate, score_breakdown
from rolerank_core.schemas import CandidateProfile, JobRecord, RankedJob, Recommendation

MODEL_VERSION = "fixture-baseline-v0"


class RecommendationService:
    def __init__(self, model_version: str = MODEL_VERSION):
        self.model_version = model_version

    def recommend(self, candidate: CandidateProfile, jobs: list[JobRecord], top_k: int = 10) -> Recommendation:
        ranked_ids = rank_jobs_for_candidate(candidate, jobs, top_k=top_k)
        {j.job_id: j for j in jobs}
        ranked = [RankedJob(job_id=jid, score=round(s, 4)) for jid, s in ranked_ids]
        return Recommendation(candidate_id=candidate.candidate_id, model_version=self.model_version, ranked=ranked)

    def explain(self, job: JobRecord, candidate: CandidateProfile):
        """Per-pair feature-level breakdown — powers the 'why this job' panel."""
        return score_breakdown(job, candidate)
