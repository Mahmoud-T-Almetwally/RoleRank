"""Phase 4: LTR (learning-to-rank) re-ranker on top of retrieval.

Two-stage serving pattern (docs/PLAN.md Phase 4):
  retrieval (dual-encoder, top-N) → LTR re-rank (this module) → top-k

- Features: rolerank_core.features.pair_features — built on the rich
  Phase-1 fields (previous job titles, per-stint skills/responsibilities,
  projects, seniority bands, employment-type/location fit) plus the
  first-stage retrieval score.
- Model: LightGBM LambdaRank (lambdarank objective), the standard choice
  for listwise LTR with graded relevance.
- Export: trees serialize to plain JSON; a tiny pure-Python scorer
  (ltr_scorer.py) walks them at serve time, so the API process needs no
  lightgbm/numpy — same trick as the dual-encoder artifact.
"""

from __future__ import annotations

import json
from pathlib import Path

from rolerank_core.features import LTR_FEATURES, feature_vector
from rolerank_core.schemas import CandidateProfile, JobRecord


class LTRReRanker:
    """Trains on (candidate → jobs with graded labels) lists; re-ranks a
    retrieved shortlist. Wraps LightGBM but exposes the same rank() interface
    as the baselines so the experiment runner treats it uniformly."""

    name = "ltr"

    def __init__(self, params: dict | None = None, retrieval_depth: int = 150):
        self.params = {
            "objective": "lambdarank",
            "metric": "ndcg",
            "ndcg_eval_at": [10],
            "learning_rate": 0.08,
            "num_leaves": 15,
            "min_data_in_leaf": 10,
            "feature_fraction": 0.9,
            "bagging_fraction": 0.9,
            "bagging_freq": 1,
            "seed": 42,
            "verbose": -1,
            "num_threads": 2,
        }
        self.params.update(params or {})
        self.retrieval_depth = retrieval_depth
        self.booster: object | None = None
        self.model_meta: dict = {}

    # -- features → matrices -----------------------------------------------
    @staticmethod
    def build_training_lists(
        jobs: list[JobRecord],
        candidates: list[CandidateProfile],
        labels: list[tuple[str, str, int]],
        retrieval_scores: dict[str, dict[str, float]] | None = None,
        neg_per_pos: int = 4,
        hard_neg_frac: float = 0.5,
        seed: int = 42,
    ) -> tuple[list[list[float]], list[int], list[int]]:
        """Per-candidate lists (LightGBM group format): X rows, graded labels,
        group sizes. `retrieval_scores` maps cand_id → job_id → dual-encoder
        cosine, threaded into the feature vector so the re-ranker sees
        first-stage output (two-stage pattern).

        Relevance labels are binary (1 = relevant) — but a LambdaRank group
        of only positives cannot learn order (all permutations tie). Each
        group therefore mixes its positives with `neg_per_pos` sampled
        non-relevant jobs (label 0): half drawn from the retrieval's top
        scores (hard negatives — the pairs a re-ranker actually confuses),
        half uniform. Measured on the fixture split (seed 42): this mix
        beats both all-uniform and all-hard sampling.
        """
        import random

        job_by_id = {j.job_id: j for j in jobs}
        rel: dict[str, dict[str, int]] = {}
        for cid, jid, lab in labels:
            rel.setdefault(cid, {})[jid] = int(lab)
        rng = random.Random(seed)
        X, y, groups = [], [], []
        all_ids = sorted(job_by_id)
        for c in candidates:
            pairs = rel.get(c.candidate_id, {})
            if not pairs:
                continue
            n_rows = 0
            for jid, lab in sorted(pairs.items()):
                job = job_by_id.get(jid)
                if job is None:
                    continue
                rs = (retrieval_scores or {}).get(c.candidate_id, {}).get(jid)
                X.append(feature_vector(c, job, retrieval_score=rs))
                y.append(lab)
                n_rows += 1
            # negatives: half hard (top retrieval-scored non-relevant), half uniform
            n_neg = neg_per_pos * len(pairs)
            hard = [jid for jid, _s in sorted(
                (retrieval_scores or {}).get(c.candidate_id, {}).items(),
                key=lambda t: -t[1])[:100] if jid not in pairs]
            uniform = [jid for jid in all_ids if jid not in pairs]
            rng.shuffle(uniform)
            n_hard = int(hard_neg_frac * n_neg)
            negs = hard[:n_hard] + uniform[:n_neg - n_hard]
            for jid in negs:
                rs = (retrieval_scores or {}).get(c.candidate_id, {}).get(jid)
                X.append(feature_vector(c, job_by_id[jid], retrieval_score=rs))
                y.append(0)
                n_rows += 1
            groups.append(n_rows)
        return X, y, groups

    def fit(self, X: list[list[float]], y: list[int], groups: list[int]) -> dict:
        import lightgbm as lgb
        import numpy as np

        Xa = np.asarray(X, dtype=np.float64)
        dtrain = lgb.Dataset(Xa, label=np.asarray(y), group=np.asarray(groups),
                             feature_name=LTR_FEATURES, free_raw_data=False)
        self.booster = lgb.train(self.params, dtrain, num_boost_round=200)
        self.model_meta = {
            "n_features": len(LTR_FEATURES),
            "feature_names": list(LTR_FEATURES),
            "num_trees": self.booster.num_trees(),
        }
        return self.model_meta

    # -- inference ------------------------------------------------------------
    def score(self, candidate: CandidateProfile, job: JobRecord,
              retrieval_score: float | None = None) -> float:
        import numpy as np

        assert self.booster is not None, "fit() first"
        return float(self.booster.predict(np.asarray([feature_vector(candidate, job, retrieval_score)]))[0])

    def rerank(self, candidate: CandidateProfile, shortlist: list[tuple[str, float]],
               job_by_id: dict[str, JobRecord], top_k: int = 10) -> list[tuple[str, float]]:
        """shortlist = [(job_id, retrieval_score)] → re-ranked top_k."""
        import numpy as np

        assert self.booster is not None, "fit() first"
        rows = np.asarray([feature_vector(candidate, job_by_id[jid], retrieval_score=rs)
                           for jid, rs in shortlist])
        preds = self.booster.predict(rows)
        scored = sorted(zip((j for j, _ in shortlist), preds, strict=True),
                        key=lambda t: (-t[1], t[0]))
        return scored[:top_k]

    def rank(self, jobs: list[JobRecord], candidate: CandidateProfile, top_k: int = 10) -> list[str]:
        """Full-corpus ranking (no retrieval stage) — used by the offline
        experiment runner to measure the re-ranker's standalone quality."""
        import numpy as np

        assert self.booster is not None, "fit() first"
        rows = np.asarray([feature_vector(candidate, j) for j in jobs])
        preds = self.booster.predict(rows)
        scored = sorted(zip((j.job_id for j in jobs), preds, strict=True),
                        key=lambda t: (-t[1], t[0]))
        return [jid for jid, _s in scored[:top_k]]

    # -- persistence -------------------------------------------------------------
    def to_json(self) -> dict:
        """LightGBM model → plain-JSON trees for the dependency-free scorer.
        Format: {feature_names, trees: [{feature, threshold, left, right, leaf}...]}"""
        assert self.booster is not None, "fit() first"
        dump = self.booster.dump_model()
        trees = [_convert_tree(t["tree_structure"]) for t in dump["tree_info"]]
        return {
            "model": self.name,
            "feature_names": dump["feature_names"],
            "objective": dump.get("objective", ""),
            "feature_importances": self.booster.feature_importance().tolist(),
            "trees": trees,
            "retrieval_depth": self.retrieval_depth,
            "feature_version": 1,
        }

    def save(self, path: Path) -> dict:
        artifact = self.to_json()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(artifact), encoding="utf-8")
        return artifact

    @classmethod
    def from_booster_json(cls, data: dict) -> LTRReRanker:
        """Rehydrate from the JSON artifact (trees only — training weights
        stay offline; serving uses TreeScorer)."""
        m = cls(params=None, retrieval_depth=data.get("retrieval_depth", 150))
        m.model_meta = {"n_features": len(data["feature_names"]),
                        "feature_names": data["feature_names"],
                        "num_trees": len(data["trees"])}
        m.json_artifact = data
        return m


def _convert_tree(node: dict) -> dict:
    """LightGBM dump node → compact recursive dict for the JSON scorer."""
    if "split_feature" not in node:  # leaf node
        return {"leaf": node["leaf_value"]}
    return {
        "feature": node["split_feature"],
        "threshold": node["threshold"],
        "left": _convert_tree(node["left_child"]),
        "right": _convert_tree(node["right_child"]),
    }
