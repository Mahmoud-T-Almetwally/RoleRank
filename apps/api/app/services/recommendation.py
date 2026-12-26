"""Recommendation service: two-stage ranking over the loaded model artifacts.

Phase 4 serving shape (docs/PLAN.md):
  /recommend → dual-encoder retrieval (top-150, pure-Python JSON artifact)
             → LightGBM LTR re-rank (top-k, pure-Python tree walker)
  /explain   → per-pair breakdown: retrieval cosine + every LTR feature
             value + leave-one-out feature attributions + matched/missing
             skills (rich fields: previous jobs, responsibilities, projects)

Model loading is env-driven and fail-soft:
  ROLERANK_MODELS_DIR (default: <repo>/models) is scanned for
  dual_encoder.json + ltr_trees.json. Missing/partial artifacts → fall back
  to the v0 rule-based ranker (rolerank_core.rank), so the zero-config
  `make api` path stays green with no trained models — the same contract
  the fixture store has always had.
"""

from __future__ import annotations

import os
from pathlib import Path

from rolerank_core.features import LTR_FEATURES, pair_features
from rolerank_core.inference import DualEncoderJSON, TreeScorer
from rolerank_core.rank import rank_jobs_for_candidate, score_breakdown
from rolerank_core.schemas import CandidateProfile, JobRecord, RankedJob, Recommendation

ROOT = Path(__file__).resolve().parents[4]  # apps/api/app/services/… → repo root
FALLBACK_MODEL_VERSION = "fixture-baseline-v0"


def _models_dir() -> Path:
    d = Path(os.environ.get("ROLERANK_MODELS_DIR", ROOT / "models"))
    return d if d.is_absolute() else ROOT / d


class RecommendationService:
    """Two-stage ranker with a rule-based fallback (the MLOps story: serving
    degrades to the interpretable baseline, never to a 500)."""

    def __init__(self, models_dir: Path | None = None):
        self.models_dir = models_dir or _models_dir()
        self.retriever: DualEncoderJSON | None = None
        self.ranker: TreeScorer | None = None
        self._load_models()

    def _load_models(self) -> None:
        de_path = self.models_dir / "dual_encoder.json"
        ltr_path = self.models_dir / "ltr_trees.json"
        if de_path.exists():
            try:
                self.retriever = DualEncoderJSON.load(de_path)
            except (ValueError, KeyError):  # corrupted artifact → fallback
                self.retriever = None
        if ltr_path.exists():
            try:
                self.ranker = TreeScorer.load(ltr_path)
            except (ValueError, KeyError):
                self.ranker = None
        # partial artifacts (retriever without ranker or vice versa) are
        # treated as "no ML models" — two-stage is all-or-nothing by design
        if self.retriever is None or self.ranker is None:
            self.retriever = None
            self.ranker = None

    @property
    def model_version(self) -> str:
        if self.retriever and self.ranker:
            return "two-stage-v1 (dual-encoder → lightgbm-ltr)"
        return FALLBACK_MODEL_VERSION

    @property
    def two_stage_active(self) -> bool:
        return self.retriever is not None and self.ranker is not None

    # -- /recommend -----------------------------------------------------------
    def recommend(self, candidate: CandidateProfile, jobs: list[JobRecord],
                  top_k: int = 10) -> Recommendation:
        if self.two_stage_active:
            ranked = self._two_stage_rank(candidate, jobs, top_k)
            version = self.model_version
        else:
            ranked_ids = rank_jobs_for_candidate(candidate, jobs, top_k=top_k)
            ranked = [RankedJob(job_id=jid, score=round(s, 4)) for jid, s in ranked_ids]
            version = self.model_version
        return Recommendation(candidate_id=candidate.candidate_id,
                              model_version=version, ranked=ranked,
                              meta={"pipeline": "two-stage" if self.two_stage_active else "rule-based-fallback"})

    def _two_stage_rank(self, candidate: CandidateProfile, jobs: list[JobRecord],
                        top_k: int) -> list[RankedJob]:
        # stage 1: retrieval over the full corpus (embeddings cached per job)
        self.retriever.precompute_job_embeddings(jobs)
        shortlist = []  # (job_id, retrieval_score)
        q = self.retriever.embed_candidate(candidate)
        for job in jobs:
            jv = self.retriever.embed_job(job)
            cos = sum(a * b for a, b in zip(q, jv, strict=True))
            shortlist.append((job.job_id, cos))
        shortlist.sort(key=lambda t: (-t[1], t[0]))
        shortlist = shortlist[:self.ranker.retrieval_depth]
        # stage 2: LTR re-rank over pair features (incl. retrieval score)
        by_id = {j.job_id: j for j in jobs}
        scored = []
        for jid, rs in shortlist:
            feats = pair_features(candidate, by_id[jid], retrieval_score=rs)
            scored.append((jid, self.ranker.score_features(feats)))
        scored.sort(key=lambda t: (-t[1], t[0]))
        return [RankedJob(job_id=jid, score=round(s, 4)) for jid, s in scored[:top_k]]

    # -- /explain ---------------------------------------------------------------
    def explain(self, job: JobRecord, candidate: CandidateProfile):
        """Per-pair breakdown. Two-stage mode returns the rich LTR feature
        set + attributions; fallback mode returns the v0 ScoreBreakdown
        (same contract as before — the explainer UI renders both)."""
        if not self.two_stage_active:
            return score_breakdown(job, candidate)

        retrieval = self.retriever.score(candidate, job)
        feats = pair_features(candidate, job, retrieval_score=retrieval)
        attributions = self.ranker.feature_attributions(feats)
        ltr_score = self.ranker.score_features(feats)
        # top positive/negative drivers for the UI
        drivers = sorted(
            ((a, n) for n, a in attributions.items() if abs(a) > 1e-6),
            key=lambda t: -abs(t[0]),
        )[:8]
        return {
            "pipeline": "two-stage",
            "retrieval_score": round(retrieval, 4),
            "ltr_score": round(ltr_score, 4),
            "features": {k: round(v, 4) for k, v in feats.items()
                         if isinstance(v, (int, float))},
            "feature_names": LTR_FEATURES,
            "attributions": {n: round(a, 4) for a, n in drivers},
            "skill_overlap": int(feats["skill_overlap"]),
            "skill_overlap_ratio": round(feats["skill_overlap_ratio"], 4),
            "title_match": round(feats["title_match_recent_role"], 4),
            "seniority_fit": round(feats["seniority_fit"], 4),
            "remote_fit": feats["remote_fit"],
            "total": round(ltr_score, 4),
            "matched_skills": feats["matched_skills"],
            "missing_skills": feats["missing_skills"],
        }
