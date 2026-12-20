"""Offline IR metrics: nDCG@k, Recall@k, MRR. Computed from ranked lists vs. relevance labels.

These are the *only* numbers the promotion gate reads — see docs/MLOPS.md.
"""

from __future__ import annotations

import math
from collections import defaultdict


def ndcg_at_k(ranked_ids: list[str], relevant: set[str], k: int = 10) -> float:
    """nDCG@k with binary gains: DCG = sum(gain_i / log2(i + 2)), ideal DCG from |relevant ∩ pool|."""
    if not relevant:
        return 0.0
    dcg = 0.0
    for i, jid in enumerate(ranked_ids[:k]):
        if jid in relevant:
            dcg += 1.0 / math.log2(i + 2)
    ideal_hits = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(i + 2) for i in range(ideal_hits))
    return dcg / idcg if idcg > 0 else 0.0


def recall_at_k(ranked_ids: list[str], relevant: set[str], k: int = 10) -> float:
    if not relevant:
        return 0.0
    hits = len({jid for jid in ranked_ids[:k]} & relevant)
    return hits / len(relevant)


def mrr(ranked_ids: list[str], relevant: set[str]) -> float:
    if not relevant:
        return 0.0
    for i, jid in enumerate(ranked_ids):
        if jid in relevant:
            return 1.0 / (i + 1)
    return 0.0


def evaluate(
    rankings: dict[str, list[str]], relevance: dict[str, set[str]], k: int = 10
) -> dict[str, float]:
    """Aggregate metrics over candidates. `relevance[cand_id]` = set of relevant job_ids."""
    ndcgs, recalls, mrrs = [], [], []
    for cand_id, ranked_ids in rankings.items():
        rel = relevance.get(cand_id, set())
        ndcgs.append(ndcg_at_k(ranked_ids, rel, k))
        recalls.append(recall_at_k(ranked_ids, rel, k))
        mrrs.append(mrr(ranked_ids, rel))
    n = max(len(ndcgs), 1)
    return {
        f"ndcg@{k}": round(sum(ndcgs) / n, 4),
        f"recall@{k}": round(sum(recalls) / n, 4),
        "mrr": round(sum(mrrs) / n, 4),
        "candidates": len(ndcgs),
    }


def group_relevance_by_candidate(
    labels: list[tuple[str, str, int]],
) -> dict[str, set[str]]:
    """(candidate_id, job_id, label) pairs → candidate_id → {relevant job_ids}. label >= 1 = relevant."""
    by_cand: dict[str, set[str]] = defaultdict(set)
    for cand_id, job_id, label in labels:
        if label >= 1:
            by_cand[cand_id].add(job_id)
    return dict(by_cand)
