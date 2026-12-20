"""Baselines: random, popularity, BM25-style keyword overlap. Phase 2 deliverables.

Every model exposes the same interface: rank(jobs, candidate) → ranked job_ids,
so the experiment runner and promotion gate treat them uniformly.
"""

from __future__ import annotations

import math
import random
from collections import Counter

from rolerank_core.schemas import CandidateProfile, JobRecord
from rolerank_core.text import term_freq, tokenize

idf_cache: dict[str, float] = {}


class RandomModel:
    """Sanity floor: nDCG@10 should beat this trivially."""

    name = "random"

    def __init__(self, seed: int = 42):
        self.rng = random.Random(seed)

    def rank(self, jobs: list[JobRecord], candidate: CandidateProfile, top_k: int = 10) -> list[str]:
        ids = [j.job_id for j in jobs]
        self.rng.shuffle(ids)
        return ids[:top_k]


class PopularityModel:
    """Ranks by global skill-frequency of the job (no personalization) —
    the classic non-personalized baseline every recsys must beat."""

    name = "popularity"

    def __init__(self, jobs: list[JobRecord]):
        self.pop: Counter[str] = Counter()
        for j in jobs:
            for s in j.skills:
                self.pop[s] += 1

    def score(self, job: JobRecord) -> float:
        return sum(self.pop.get(s, 0) for s in job.skills)

    def rank(self, jobs: list[JobRecord], candidate: CandidateProfile, top_k: int = 10) -> list[str]:
        ids = sorted(jobs, key=lambda j: (-self.score(j), j.job_id))
        return [j.job_id for j in ids[:top_k]]


class BM25Model:
    """TF-IDF/BM25-lite scoring of candidate text against job text blobs.

    k1/b are BM25 constants; no true doc-length normalization because jobs
    descriptions are truncated to similar lengths anyway.
    """

    name = "bm25"
    k1 = 1.5
    b = 0.0  # length normalization off for short blobs

    def __init__(self, jobs: list[JobRecord]):
        self.docs = [tokenize(j.text_blob()) for j in jobs]
        self.ids = [j.job_id for j in jobs]
        self.n = max(len(jobs), 1)
        self.tfs = [term_freq(d) for d in self.docs]
        df: Counter[str] = Counter()
        for tf in self.tfs:
            df.update(tf.keys())
        self.idf = {t: math.log(1 + self.n / c) for t, c in df.items()}

    def score(self, tokens: list[str], tf: dict[str, int]) -> float:
        s = 0.0
        for t in tokens:
            if t in tf:
                s += self.idf.get(t, 0.0) * tf[t] * (self.k1 + 1) / (tf[t] + self.k1)
        return s

    def rank(self, jobs: list[JobRecord], candidate: CandidateProfile, top_k: int = 10) -> list[str]:
        q = tokenize(candidate.text_blob())
        scored = [(self.ids[i], self.score(q, self.tfs[i])) for i in range(len(jobs))]
        scored.sort(key=lambda t: (-t[1], t[0]))
        return [i for i, _ in scored[:top_k]]


class RuleBasedRanker:
    """Adapts rolerank_core.rank (the v0 hand-crafted champion) to the model interface."""

    name = "rule-based"

    def rank(self, jobs: list[JobRecord], candidate: CandidateProfile, top_k: int = 10) -> list[str]:
        from rolerank_core.rank import rank_jobs_for_candidate

        return [j for j, _ in rank_jobs_for_candidate(candidate, jobs, top_k=top_k)]
