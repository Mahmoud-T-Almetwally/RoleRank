"""Dependency-free scorer for exported model artifacts (Phase 3 + 4 serving).

apps/api serves trained models WITHOUT numpy/lightgbm: both artifacts are
plain JSON and this module walks them in pure Python. Train/serve parity is
asserted by pipelines/training/tests/test_serving_parity.py — the offline
library's predictions and these scorers must agree to 1e-6.

Artifacts:
- dual-encoder (retrieval.py): hashed two-tower weights → JSON matrices
- LTR (ltr.py): LightGBM trees → JSON trees walked here

Kept in rolerank-core (not apps/api) so training tests can import it for
the parity checks — one contract, everywhere (docs/DECISIONS.md #2).
"""

from __future__ import annotations

import math
from pathlib import Path

from .features import (
    candidate_embedding_fields,
    field_counter,
    job_embedding_fields,
)


class DualEncoderJSON:
    """Serving-side twin of training.retrieval.DualEncoder — same vocabulary,
    same IDF table, same weights, pure-Python towers."""

    def __init__(self, data: dict):
        self.cfg = data["arch"]
        self.vocab: list[str] = data["vocab"]
        self.vocab_idx = {t: i for i, t in enumerate(self.vocab)}
        self.idf: dict[str, float] = data.get("idf", {})
        self.idf_default: float = data.get("idf_default", 1.0)
        self.W_q = data["W_q"]
        self.W_j = data["W_j"]
        self.k = self.cfg["embed_dim"]
        self._job_cache: dict[str, list[float]] = {}

    @classmethod
    def load(cls, path: Path | str) -> DualEncoderJSON:
        import json
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def _dense(self, counter: dict[str, int]) -> list[float]:
        """Term counter → dense vocab-length vector: count × IDF, L2-normalized.
        Unknown terms are dropped (mirrors the training-side encoder)."""
        v = [0.0] * len(self.vocab)
        for term, w in counter.items():
            i = self.vocab_idx.get(term)
            if i is not None:
                v[i] = w * self.idf.get(term, self.idf_default)
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def _tower(self, x: list[float], W: list[list[float]]) -> list[float]:
        out = [0.0] * self.k
        for i, val in enumerate(x):
            if val:
                row = W[i]
                for j in range(self.k):
                    out[j] += val * row[j]
        norm = math.sqrt(sum(t * t for t in out)) or 1.0
        return [t / norm for t in out]

    def embed_candidate(self, candidate) -> list[float]:
        return self._tower(self._dense(field_counter(candidate_embedding_fields(candidate))), self.W_q)

    def embed_job(self, job) -> list[float]:
        if job.job_id not in self._job_cache:
            self._job_cache[job.job_id] = self._tower(
                self._dense(field_counter(job_embedding_fields(job))), self.W_j)
        return self._job_cache[job.job_id]

    def score(self, candidate, job) -> float:
        q = self.embed_candidate(candidate)
        j = self.embed_job(job)
        return sum(a * b for a, b in zip(q, j, strict=True))

    def precompute_job_embeddings(self, jobs) -> None:
        for j in jobs:
            self.embed_job(j)


class TreeScorer:
    """Walks exported LightGBM trees in pure Python. Scores agree with
    booster.predict to float rounding (parity-tested)."""

    def __init__(self, data: dict):
        self.feature_names: list[str] = data["feature_names"]
        self.feature_idx = {n: i for i, n in enumerate(self.feature_names)}
        self.trees: list[dict] = data["trees"]
        self.retrieval_depth: int = data.get("retrieval_depth", 150)
        self.feature_importances: list[float] = data.get("feature_importances", [])

    @classmethod
    def load(cls, path: Path | str) -> TreeScorer:
        import json
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def _walk(self, node: dict, x: list[float]) -> float:
        while "leaf" not in node:
            if x[node["feature"]] <= node["threshold"]:
                node = node["left"]
            else:
                node = node["right"]
        return node["leaf"]

    def predict(self, x: list[float]) -> float:
        s = 0.0
        for t in self.trees:
            s += self._walk(t, x)
        return s

    def score_features(self, feature_dict: dict[str, float]) -> float:
        x = [float(feature_dict.get(n, 0.0)) for n in self.feature_names]
        return self.predict(x)

    def feature_attributions(self, feature_dict: dict[str, float],
                             baseline: dict[str, float] | None = None) -> dict[str, float]:
        """Leave-one-out attribution: contribution of feature f ≈ how much
        the prediction drops when f is replaced by its baseline value.
        Cheap, faithful enough for an explainer, and honest about being an
        approximation (vs full TreeSHAP)."""
        base = baseline or {n: 0.0 for n in self.feature_names}
        full = self.score_features(feature_dict)
        out: dict[str, float] = {}
        for name in self.feature_names:
            if feature_dict.get(name, 0.0) == base.get(name, 0.0):
                out[name] = 0.0
                continue
            ablated = dict(feature_dict)
            ablated[name] = base[name]
            out[name] = full - self.score_features(ablated)
        return out
