"""Experiment runner: train/eval models on the fixture corpus, writing run
manifests to reports/runs/.

Phases 2–4 in one runner (each phase's models join the same leaderboard so
the promotion gate compares like for like):
- Phase 2: random / popularity / BM25 / rule-based baselines
- Phase 3: dual-encoder retriever (beats BM25 → registered stage=staging)
- Phase 4: two-stage pipeline (dual-encoder retrieval → LightGBM LTR
  re-rank over rich pair features) and the LTR full-scan ablation

The number chain: load data → split by candidate (no leakage: no candidate
appears in both train relevance and eval) → train on train side → rank for
every eval candidate → aggregate nDCG@10 / Recall@10 / MRR → manifest json.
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
    models_dir: Path | None = None,
    train_ml: bool = True,
) -> dict:
    """Full leaderboard run. `train_ml=False` skips the Phase-3/4 models
    (fast CI path for the baselines-only smoke); `models_dir` receives the
    exported JSON artifacts (dual-encoder + LTR trees) for serving."""
    jobs, cands, labels = load_corpus(data_dir)
    relevance = group_relevance_by_candidate(labels)
    train_ids, eval_ids = split_candidates(cands, seed=seed)
    train_cands = [c for c in cands if c.candidate_id in train_ids]
    eval_cands = [c for c in cands if c.candidate_id in eval_ids]
    if not eval_cands:
        raise ValueError("empty eval split — corpus too small")
    train_labels = [(c, j, l) for c, j, l in labels if c in train_ids]

    models: list = [
        RandomModel(seed=seed),
        PopularityModel(jobs),
        BM25Model(jobs),
        RuleBasedRanker(),
    ]
    artifacts: dict[str, dict] = {}

    if train_ml:
        from .ltr import LTRReRanker
        from .retrieval import DualEncoder

        # Phase 3: dual-encoder retriever — trained on the train split only
        de = DualEncoder(seed=seed)
        de_info = de.fit(jobs, train_cands, train_labels)
        models.append(de)
        artifacts["dual_encoder"] = {"info": de_info, "model": de}

        # Phase 4: LTR re-ranker, two variants on the same features
        #   ltr-full-scan: rank() scans the whole corpus (offline ablation)
        #   two-stage (served): retrieve top-50 → re-rank — evaluated via
        #     the same rank() interface through a wrapper
        retrieval_scores: dict[str, dict[str, float]] = {}
        for c in train_cands:
            retrieval_scores[c.candidate_id] = dict(de.retrieve(c, jobs, top_n=len(jobs)))
        X, y, groups = LTRReRanker.build_training_lists(
            jobs, train_cands, train_labels, retrieval_scores=retrieval_scores)
        ltr = LTRReRanker()
        ltr_info = ltr.fit(X, y, groups)
        models.append(ltr)

        class _TwoStage:
            """Serving-shaped model: dual-encoder top-50 → LTR re-rank."""

            name = "two-stage"

            def __init__(self):
                self.de = de
                self.ltr = ltr

            def rank(self, jobs, candidate, top_k=10):
                shortlist = self.de.retrieve(candidate, jobs, top_n=self.ltr.retrieval_depth)
                job_by_id = {j.job_id: j for j in jobs}
                out = self.ltr.rerank(candidate, shortlist, job_by_id, top_k=top_k)
                return [jid for jid, _s in out]

        models.append(_TwoStage())
        artifacts["ltr"] = {"info": ltr_info, "model": ltr}

    results: dict[str, dict] = {}
    for m in models:
        rankings: dict[str, list[str]] = {}
        for c in eval_cands:
            rankings[c.candidate_id] = m.rank(jobs, c, top_k=k)
        results[m.name] = evaluate(rankings, relevance, k=k)

    # export serving artifacts (models/ is gitignored except registry.json —
    # the artifacts are reproducible from `make train` by design)
    if train_ml and models_dir is not None:
        models_dir.mkdir(parents=True, exist_ok=True)
        de_path = models_dir / "dual_encoder.json"
        ltr_path = models_dir / "ltr_trees.json"
        de.save(de_path)
        ltr.save(ltr_path)
        artifacts_out = {
            "dual_encoder": str(de_path),
            "ltr_trees": str(ltr_path),
        }
    else:
        artifacts_out = {}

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
        "training_info": {
            name: payload["info"] for name, payload in
            (("dual-encoder", artifacts.get("dual_encoder")),
             ("ltr", artifacts.get("ltr")))
            if payload is not None
        },
        "artifacts": artifacts_out,
    }
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / f"run-{run['run_id']}.json").write_text(
        json.dumps(run, indent=2), encoding="utf-8")
    return run
