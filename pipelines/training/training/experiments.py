"""Experiment runner: train/eval models on the fixture corpus (Phase 2) and
later real data (Phase 1+), writing run manifests to reports/runs/.

The number chain: load data → split by candidate (no leakage: no candidate
appears in both train relevance and eval) → rank for every eval candidate →
aggregate nDCG@10 / Recall@10 / MRR → manifest json.
"""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime
from pathlib import Path

from rolerank_core.metrics import evaluate, group_relevance_by_candidate
from rolerank_core.schemas import CandidateProfile, JobRecord

from .baselines import BM25Model, PopularityModel, RandomModel, RuleBasedRanker


def load_corpus(data_dir: Path) -> tuple[list[JobRecord], list[CandidateProfile], list[tuple[str, str, int]]]:
    def read_jsonl(name, model):
        with open(data_dir / name, encoding="utf-8") as f:
            return [model(**json.loads(line)) for line in f if line.strip()]

    jobs = read_jsonl("jobs.jsonl", JobRecord)
    cands = read_jsonl("candidates.jsonl", CandidateProfile)
    with open(data_dir / "relevance.jsonl", encoding="utf-8") as f:
        labels = [(r["candidate_id"], r["job_id"], r["label"])
                  for r in (json.loads(line) for line in f if line.strip())]
    return jobs, cands, labels


def split_candidates(cands: list[CandidateProfile], seed: int = 42, frac: float = 0.7):
    """Candidate-level split — no leakage across train/eval."""
    ids = [c.candidate_id for c in cands]
    rng = random.Random(seed)
    rng.shuffle(ids)
    cut = int(len(ids) * frac)
    return set(ids[:cut]), set(ids[cut:])


def _ts() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def run_experiment(
    data_dir: Path,
    reports_dir: Path,
    seed: int = 42,
    k: int = 10,
) -> dict:
    jobs, cands, labels = load_corpus(data_dir)
    relevance = group_relevance_by_candidate(labels)
    train_ids, eval_ids = split_candidates(cands, seed=seed)
    eval_cands = [c for c in cands if c.candidate_id in eval_ids]
    if not eval_cands:
        raise ValueError("empty eval split — corpus too small")

    models = [
        RandomModel(seed=seed),
        PopularityModel(jobs),
        BM25Model(jobs),
        RuleBasedRanker(),
    ]
    results: dict[str, dict] = {}
    for m in models:
        rankings: dict[str, list[str]] = {}
        for c in eval_cands:
            rankings[c.candidate_id] = m.rank(jobs, c, top_k=k)
        results[m.name] = evaluate(rankings, relevance, k=k)

    run = {
        "run_id": _ts(),
        "seed": seed,
        "k": k,
        "data": {
            "dir": str(data_dir),
            "jobs": len(jobs),
            "candidates": len(cands),
            "relevance_pairs": len(labels),
            "train_candidates": len(train_ids),
            "eval_candidates": len(eval_ids),
            "label_source": "fixture-generator-overlap",
        },
        "results": results,
    }
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / f"run-{run['run_id']}.json").write_text(
        json.dumps(run, indent=2), encoding="utf-8")
    return run
