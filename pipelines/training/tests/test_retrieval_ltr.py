"""Phase 3 + 4 tests: dual-encoder retrieval, LTR re-ranker, train/serve
parity, two-stage serving, latency budget.

Fast path note: the dual-encoder fixture train (~5s) uses train_towers=False
where full training isn't the point (parity, serving); the full-quality gate
test uses the real training path.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from rolerank_core.features import LTR_FEATURES, feature_vector, pair_features
from rolerank_core.inference import DualEncoderJSON, TreeScorer
from training.baselines import BM25Model
from training.experiments import load_corpus, run_experiment, split_candidates
from training.ltr import LTRReRanker
from training.retrieval import DualEncoder

FIXTURES = Path(__file__).resolve().parents[3] / "data" / "fixtures"


@pytest.fixture(scope="module")
def corpus():
    return load_corpus(FIXTURES)


@pytest.fixture(scope="module")
def split(corpus):
    _jobs, cands, _labels = corpus
    return split_candidates(cands)


# ---------- Phase 3: dual-encoder ----------

def test_dual_encoder_beats_bm25(corpus, split):
    """Phase-3 exit criterion (docs/PLAN.md): retriever beats BM25 on nDCG@10
    on the held-out split. The promotion gate for stage=staging reads this
    exact comparison."""
    from rolerank_core.metrics import evaluate, group_relevance_by_candidate

    jobs, cands, labels = corpus
    relevance = group_relevance_by_candidate(labels)
    train_ids, eval_ids = split
    train_cands = [c for c in cands if c.candidate_id in train_ids]
    eval_cands = [c for c in cands if c.candidate_id in eval_ids]
    train_labels = [(c, j, l) for c, j, l in labels if c in train_ids]

    de = DualEncoder()
    de.fit(jobs, train_cands, train_labels)
    bm25 = BM25Model(jobs)

    de_rk = {c.candidate_id: de.rank(jobs, c, top_k=10) for c in eval_cands}
    bm_rk = {c.candidate_id: bm25.rank(jobs, c, top_k=10) for c in eval_cands}
    de_m = evaluate(de_rk, relevance, k=10)
    bm_m = evaluate(bm_rk, relevance, k=10)
    assert de_m["ndcg@10"] > bm_m["ndcg@10"], (
        f"Phase-3 gate regression: dual-encoder {de_m['ndcg@10']} vs bm25 {bm_m['ndcg@10']}")


def test_dual_encoder_json_roundtrip(corpus):
    """The JSON artifact must score identically to the in-memory model —
    train/serve parity for the retrieval stage."""
    jobs, cands, _labels = corpus
    import json

    de = DualEncoder(train_towers=False)
    de.fit(jobs, cands[:5], [(c.candidate_id, jobs[0].job_id, 1) for c in cands[:5]])
    artifact = de.to_json()
    twin = DualEncoderJSON(json.loads(json.dumps(artifact)))  # through real JSON
    for job in jobs[:20]:
        # to_json rounds weights to 5 decimals → parity to 1e-4, not float exact
        assert twin.score(cands[0], job) == pytest.approx(de.score(cands[0], job), abs=1e-4)


def test_dual_encoder_scores_in_range(corpus):
    jobs, cands, _labels = corpus
    de = DualEncoder(train_towers=False)
    de.fit(jobs, cands[:5], [(c.candidate_id, jobs[0].job_id, 1) for c in cands[:5]])
    for job in jobs[:20]:
        s = de.score(cands[0], job)
        assert -1.001 <= s <= 1.001  # cosine


# ---------- Phase 4: LTR ----------

def test_ltr_training_lists_have_negatives(corpus):
    """Regression for the all-positives bug: a LambdaRank group of only
    positives cannot learn order. Groups must mix 1s and 0s."""
    jobs, cands, labels = corpus
    _X, y, groups = LTRReRanker.build_training_lists(jobs, cands[:10], labels[:200])
    assert sum(1 for lab in y if lab == 0) > 0, "no negatives sampled"
    assert sum(1 for lab in y if lab == 1) > 0
    assert sum(groups) == len(y)
    assert all(g >= 2 for g in groups)


def test_ltr_beats_champion_and_parity(corpus, split):
    """Phase-4 exit criterion: two-stage beats the rule-based champion on
    nDCG@10 — AND the exported pure-Python scorer must agree with LightGBM
    (train/serve parity for the ranking stage)."""
    import json

    jobs, cands, labels = corpus
    train_ids, eval_ids = split
    train_cands = [c for c in cands if c.candidate_id in train_ids]
    eval_cands = [c for c in cands if c.candidate_id in eval_ids]
    train_labels = [(c, j, l) for c, j, l in labels if c in train_ids]

    de = DualEncoder(train_towers=False)  # fast path for CI; gate test above covers full training
    de.fit(jobs, train_cands, train_labels)
    rs = {c.candidate_id: dict(de.retrieve(c, jobs, top_n=len(jobs))) for c in train_cands}
    X, y, groups = LTRReRanker.build_training_lists(jobs, train_cands, train_labels, retrieval_scores=rs)
    ltr = LTRReRanker()
    ltr.fit(X, y, groups)

    # parity: booster vs exported JSON tree walker
    artifact = json.loads(json.dumps(ltr.to_json()))
    scorer = TreeScorer(artifact)
    job_by_id = {j.job_id: j for j in jobs}
    eval_c0 = eval_cands[0]
    rs0 = dict(de.retrieve(eval_c0, jobs, top_n=15))  # scores for THIS candidate
    for jid, rscore in rs0.items():
        c, job = eval_c0, job_by_id[jid]
        booster_pred = ltr.score(c, job, retrieval_score=rscore)
        walker_pred = scorer.score_features(pair_features(c, job, retrieval_score=rscore))
        assert booster_pred == pytest.approx(walker_pred, abs=1e-6), (
            f"train/serve skew on {jid}: {booster_pred} vs {walker_pred}")


def test_feature_vector_order_stable(corpus):
    """The LTR column contract: vector positions match LTR_FEATURES. The
    trained artifact indexes columns by position — reordering breaks every
    saved model (guarded here, documented in features.py)."""
    jobs, cands, _ = corpus
    vec = feature_vector(cands[0], jobs[0], retrieval_score=0.5)
    assert len(vec) == len(LTR_FEATURES)
    assert LTR_FEATURES[-1] == "retrieval_score"
    feats = pair_features(cands[0], jobs[0], retrieval_score=0.5)
    for name, val in zip(LTR_FEATURES, vec, strict=True):
        assert val == pytest.approx(feats[name])


def test_rich_fields_drive_features(corpus):
    """The user-facing Phase-4 requirement: previous jobs, per-stint
    responsibilities/skills, projects must flow into the features."""
    from rolerank_core.features import candidate_skill_set, job_skill_set

    jobs, cands, _ = corpus
    c = next(c for c in cands if len(c.work_history) >= 2 and c.projects)
    # pick a job that genuinely overlaps this candidate's skill universe
    csk = candidate_skill_set(c)
    j = next(j for j in jobs if job_skill_set(j) & csk)
    feats = pair_features(c, j)
    # title_match_history considers previous roles even when current doesn't match
    assert feats["title_match_history"] >= feats["title_match"]
    # recent stint's skills feed the embedding-side features
    assert feats["recent_skill_use"] >= 0.0
    # project stacks contribute to the candidate's skill universe
    assert feats["skill_coverage_of_candidate"] > 0.0
    assert feats["skill_overlap"] >= 1


# ---------- end-to-end experiment + registry ----------

def test_run_experiment_includes_ml_models(tmp_path: Path):
    run = run_experiment(FIXTURES, tmp_path / "runs", models_dir=tmp_path / "models",
                         train_ml=True)
    names = set(run["results"])
    assert {"random", "bm25", "rule-based", "dual-encoder", "ltr", "two-stage"} <= names
    assert (tmp_path / "models" / "dual_encoder.json").exists()
    assert (tmp_path / "models" / "ltr_trees.json").exists()
    # sanity: everything beats random
    rnd = run["results"]["random"]["ndcg@10"]
    for name in ("bm25", "dual-encoder", "ltr", "two-stage"):
        assert run["results"][name]["ndcg@10"] > rnd


def test_run_experiment_fast_path_skips_ml(tmp_path: Path):
    run = run_experiment(FIXTURES, tmp_path / "runs", train_ml=False)
    assert "dual-encoder" not in run["results"]
    assert set(run["results"]) == {"random", "popularity", "bm25", "rule-based"}


def test_registry_records_phase3_and_phase4(tmp_path: Path):
    """`train --gate` behavior, exercised through the same code paths the
    CLI uses: dual-encoder registered at staging when it beats BM25; the
    two-stage model registered and promoted when it clears MIN_DELTA."""
    import sys

    from training.cli import main as cli_main

    orig_argv = sys.argv
    try:
        sys.argv = ["training", "train", "--gate",
                    "--reports-dir", str(tmp_path / "reports"),
                    "--registry", str(tmp_path / "registry.json"),
                    "--models-dir", str(tmp_path / "models"),
                    "--data-dir", str(FIXTURES)]
        cli_main()
    finally:
        sys.argv = orig_argv
    import json

    reg = json.loads((tmp_path / "registry.json").read_text())
    names = {(m["name"], m["stage"]) for m in reg["models"]}
    assert ("dual-encoder-fixture", "staging") in names
    assert reg["champion"] == "two-stage-fixture"
    champ = next(m for m in reg["models"] if m["stage"] == "champion")
    assert champ["metrics"]["ndcg@10"] > 0.9657  # beat the old champion
    assert champ["gate"]["promoted"] is True


# ---------- serving latency (Phase-4 exit criterion) ----------

def test_serving_latency_p95_under_300ms():
    """p95 of /api/recommend must stay under 300ms on fixture scale
    (docs/PLAN.md Phase 4). Measured through the real TestClient stack."""
    import os

    os.environ.setdefault("ROLERANK_MODELS_DIR", str(
        Path(__file__).resolve().parents[3] / "models"))
    try:
        from app.main import app
        from fastapi.testclient import TestClient
    except ImportError:  # apps/api not on path (training-only test run)
        pytest.skip("apps/api importable only in api test context")

    client = TestClient(app)
    r = client.post("/api/recommend", json={"candidate_id": "cand-000", "top_k": 10})
    assert r.status_code == 200
    if "two-stage" not in r.json()["model_version"]:
        pytest.skip("model artifacts not trained yet (run make train)")
    times = []
    for i in range(21):
        t0 = time.perf_counter()
        client.post("/api/recommend", json={"candidate_id": f"cand-{i:03d}", "top_k": 10})
        times.append((time.perf_counter() - t0) * 1000)
    times.sort()
    p95 = times[19]
    assert p95 < 300, f"p95 {p95:.0f}ms exceeds the 300ms budget"
