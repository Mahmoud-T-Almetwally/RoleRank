"""Training-pipeline tests: baselines beat random, registry flows, gate rejects
worse models, rollback works, drift flags."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from rolerank_core.schemas import JobRecord
from training.baselines import BM25Model, RandomModel, RuleBasedRanker
from training.drift import check_drift
from training.experiments import load_corpus, run_experiment, split_candidates
from training.promotion import MIN_DELTA, gate_decision, promote_candidate
from training.registry import Registry

FIXTURES = Path(__file__).resolve().parents[3] / "data" / "fixtures"


@pytest.fixture(scope="module")
def corpus():
    return load_corpus(FIXTURES)


@pytest.fixture(scope="module")
def split(corpus):
    _jobs, cands, _labels = corpus
    return split_candidates(cands)


def test_fixture_corpus_shape(corpus):
    jobs, cands, labels = corpus
    assert len(jobs) == 200 and len(cands) == 100
    assert labels and all(len(t) == 3 for t in labels)
    assert all(j.source == "fixture" for j in jobs)  # provenance on every row


def test_split_is_disjoint_and_deterministic(split):
    train, eval_ = split
    assert not (train & eval_)
    assert len(train) + len(eval_) == 100
    train2, _eval2 = split_candidates([type("C", (), {"candidate_id": i})() for i in sorted(train | eval_)])
    assert train2 == train  # same seed → same split


def test_baselines_beat_random_on_fixture(corpus, split):
    """The core sanity claim of Phase 2: signal exists in the fixture corpus."""
    jobs, cands, labels = corpus
    from rolerank_core.metrics import evaluate, group_relevance_by_candidate

    relevance = group_relevance_by_candidate(labels)
    _, eval_ids = split
    eval_cands = [c for c in cands if c.candidate_id in eval_ids]

    def rankings_for(model):
        return {c.candidate_id: model.rank(jobs, c, top_k=10) for c in eval_cands}

    rnd = evaluate(rankings_for(RandomModel(seed=7)), relevance, k=10)
    bm25 = evaluate(rankings_for(BM25Model(jobs)), relevance, k=10)
    rule = evaluate(rankings_for(RuleBasedRanker()), relevance, k=10)
    assert bm25["ndcg@10"] > rnd["ndcg@10"]
    assert rule["ndcg@10"] > rnd["ndcg@10"]


def test_run_experiment_writes_manifest(tmp_path: Path):
    run = run_experiment(FIXTURES, tmp_path)
    saved = tmp_path / f"run-{run['run_id']}.json"
    assert saved.exists()
    body = json.loads(saved.read_text())
    # Phase 2 set + Phase 3/4 ML models (run_experiment now trains them by default)
    assert {"random", "popularity", "bm25", "rule-based",
            "dual-encoder", "ltr", "two-stage"} <= set(body["results"])
    assert body["data"]["jobs"] == 200
    for m in body["results"].values():
        assert 0 <= m["ndcg@10"] <= 1 and 0 <= m["recall@10"] <= 1


# ---------- registry + gate ----------

def test_gate_promotes_when_no_champion():
    d = gate_decision({"ndcg@10": 0.42}, None)
    assert d["promoted"] and d["reason"] == "no incumbent champion"


def test_gate_rejects_regression():
    d = gate_decision({"ndcg@10": 0.40}, {"ndcg@10": 0.42})
    assert not d["promoted"] and d["delta"] == -0.02
    assert "reject" == d["decision"]


def test_gate_requires_min_delta():
    tiny = gate_decision({"ndcg@10": 0.4200}, {"ndcg@10": 0.4200})
    assert not tiny["promoted"]  # equal is not enough
    enough = gate_decision({"ndcg@10": 0.4200 + MIN_DELTA}, {"ndcg@10": 0.4200})
    assert enough["promoted"] and enough["delta"] >= MIN_DELTA


def test_gate_re_baseline_on_new_corpus():
    """Phase 1: a new data fingerprint restarts the leaderboard — comparing
    nDCG across corpora is meaningless, and the reason says so."""
    old_fp = {"jobs": 200, "candidates": 100, "relevance_pairs": 3613,
              "label_source": "fixture-generator-overlap"}
    new_fp = {**old_fp, "relevance_pairs": 4353}
    d = gate_decision({"ndcg@10": 0.80}, {"ndcg@10": 0.94},  # candidate looks 'worse'
                      candidate_fingerprint=new_fp, champion_fingerprint=old_fp)
    assert d["promoted"] and d.get("re_baseline") and "re-baseline" in d["reason"]
    # same fingerprint → classic delta rule still applies
    d2 = gate_decision({"ndcg@10": 0.80}, {"ndcg@10": 0.94},
                       candidate_fingerprint=old_fp, champion_fingerprint=old_fp)
    assert not d2["promoted"] and d2["decision"] == "reject"


def test_promotion_flow_same_name_rebaseline(tmp_path: Path):
    """Registering v2 of the same model family on new data: champion pointer
    moves to v2, v1 retires, rollback can re-point to v1."""
    reg = Registry(tmp_path / "registry.json")
    fp1 = {"jobs": 200, "candidates": 100, "relevance_pairs": 3613, "label_source": "s"}
    fp2 = {**fp1, "relevance_pairs": 4353}
    promote_candidate(reg, "rule-based-fixture", 1, {"ndcg@10": 0.94}, {}, fp1, notes="gen1")
    out2 = promote_candidate(reg, "rule-based-fixture", 2, {"ndcg@10": 0.90}, {}, fp2, notes="gen2")
    assert out2["decision"]["promoted"] and out2["decision"]["re_baseline"]
    assert reg.champion["version"] == 2 and reg.champion["metrics"]["ndcg@10"] == 0.90
    assert reg.get("rule-based-fixture", version=1)["stage"] == "retired"
    assert len(reg.versions()) == 2  # append-only
    assert reg.rollback_champion() == "rule-based-fixture"
    assert reg.champion["version"] == 1  # rolled back to v1


def test_promotion_flow_and_rollback(tmp_path: Path):
    reg = Registry(tmp_path / "registry.json")
    fp = {"jobs": 200, "candidates": 100, "label_source": "fixture-generator-overlap"}

    out1 = promote_candidate(reg, "bm25-fixture", 1, {"ndcg@10": 0.55, "recall@10": 0.5, "mrr": 0.6},
                             {}, fp, notes="first")
    assert out1["decision"]["promoted"] and reg.champion["name"] == "bm25-fixture"

    # a WORSE model: registered to staging, champion unchanged
    out2 = promote_candidate(reg, "worse-fixture", 1, {"ndcg@10": 0.50, "recall@10": 0.4, "mrr": 0.5},
                             {}, fp)
    assert not out2["decision"]["promoted"]
    assert reg.get("worse-fixture")["stage"] == "staging"
    assert reg.champion["name"] == "bm25-fixture"

    # a BETTER model: promoted, old champion retired (append-only history)
    out3 = promote_candidate(reg, "dual-encoder-fixture", 1,
                             {"ndcg@10": 0.60, "recall@10": 0.55, "mrr": 0.65}, {}, fp)
    assert out3["decision"]["promoted"] and reg.champion["name"] == "dual-encoder-fixture"
    assert reg.get("bm25-fixture")["stage"] == "retired"
    assert len(reg.versions()) == 3  # nothing deleted

    # rollback: champion re-points to the retired predecessor
    assert reg.rollback_champion() == "bm25-fixture"
    assert reg.champion["name"] == "bm25-fixture"
    assert reg.get("dual-encoder-fixture")["stage"] == "retired"

    reg.save()
    reloaded = Registry(tmp_path / "registry.json")
    assert reloaded.champion["name"] == "bm25-fixture"
    assert len(reloaded.versions()) == 3


def test_registry_rejects_bad_stage_and_duplicate(tmp_path: Path):
    reg = Registry(tmp_path / "r.json")
    with pytest.raises(ValueError):
        reg.register("m", 1, {}, {}, {}, stage="prod")  # invalid stage
    reg.register("m", 1, {}, {}, {})
    with pytest.raises(ValueError):
        reg.register("m", 1, {}, {}, {})  # duplicate name+version


# ---------- drift ----------

def _job(i, skills):
    return JobRecord(job_id=f"j{i}", title="t", company="c", skills=skills)


def test_drift_stable_same_corpus():
    jobs = [_job(i, ["python", "sql"]) for i in range(50)]
    assert check_drift(jobs, jobs)["status"] == "stable"


def test_drift_flags_shift():
    base = [_job(i, ["python", "sql", "docker"]) for i in range(60)]
    wild = [_job(i, ["terraform", "kubernetes", "aws"]) for i in range(60)]
    out = check_drift(base, wild)
    assert out["status"] == "significant" and out["alert"] and out["psi"] > 0.2
