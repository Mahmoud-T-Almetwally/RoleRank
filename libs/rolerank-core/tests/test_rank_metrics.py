import math

import pytest
from rolerank_core.metrics import evaluate, mrr, ndcg_at_k, recall_at_k
from rolerank_core.rank import rank_jobs_for_candidate, score_breakdown
from rolerank_core.schemas import CandidateProfile, JobRecord


def _job(job_id: str, **kw) -> JobRecord:
    base = {
        "job_id": job_id,
        "title": "Backend Engineer",
        "company": "Acme",
        "skills": ["python", "sql", "docker"],
        "seniority": "mid",
        "remote": True,
        "source": "fixture",
    }
    base.update(kw)
    return JobRecord(**base)


def _cand(cid: str, **kw) -> CandidateProfile:
    base = {
        "candidate_id": cid,
        "title": "Backend Engineer",
        "skills": ["python", "sql"],
        "experience_years": 3,
        "desired_roles": ["Backend Engineer"],
    }
    base.update(kw)
    return CandidateProfile(**base)


# ---------- rank.py ----------

def test_perfect_match_scores_high():
    j, c = _job("j1"), _cand("c1")
    b = score_breakdown(j, c)
    assert b.skill_overlap_ratio == pytest.approx(2 / 3, abs=1e-4)  # stored rounded to 4dp
    assert b.title_match == 1.0  # exact title token overlap
    assert b.seniority_fit == 1.0  # 3 yrs in mid band (2..5)
    assert b.remote_fit == 1.0
    assert b.total == pytest.approx(0.55 * (2 / 3) + 0.25 + 0.10 + 0.10, abs=1e-3)
    assert set(b.matched_skills) == {"python", "sql"}
    assert b.missing_skills == ["docker"]


def test_zero_skill_match_is_low():
    j = _job("j2", skills=["rust", "kubernetes", "terraform"])
    b = score_breakdown(j, _cand("c2"))
    assert b.skill_overlap == 0 and b.skill_overlap_ratio == 0
    assert b.total < 0.5  # still nonzero from title/seniority/remote
    assert set(b.missing_skills) == {"rust", "kubernetes", "terraform"}


def test_remote_penalty():
    j = _job("j3", remote=False)
    c = _cand("c3", remote_only=True)
    assert score_breakdown(j, c).remote_fit == 0.0
    assert score_breakdown(j, _cand("c3")).remote_fit == 1.0


def test_seniority_band_falloff():
    j = _job("j4", seniority="senior")
    assert score_breakdown(j, _cand("c4", experience_years=7)).seniority_fit == 1.0
    assert score_breakdown(j, _cand("c4", experience_years=0)).seniority_fit == 0.0


def test_rank_prefers_fully_covered_requirements():
    # Coverage semantics: ratio = matched / |job skills|. Job "a" (python, sql) is
    # fully covered by the candidate; job "b" adds docker the candidate lacks.
    jobs = [
        _job("a", skills=["python", "sql"]),
        _job("b", skills=["python", "sql", "docker"]),
        _job("c", skills=["rust", "haskell"]),
    ]
    out = rank_jobs_for_candidate(_cand("c1"), jobs, top_k=2)
    assert [i for i, _ in out] == ["a", "b"]
    ties = [_job("x"), _job("y")]  # identical → tie broken by job_id
    out2 = rank_jobs_for_candidate(_cand("c1"), ties, top_k=2)
    assert [i for i, _ in out2] == ["x", "y"]


def test_rank_respects_top_k():
    jobs = [_job(f"j{i}") for i in range(20)]
    assert len(rank_jobs_for_candidate(_cand("c1"), jobs, top_k=5)) == 5


# ---------- metrics.py ----------

def test_ndcg_perfect_is_one():
    rel = {"a", "b"}
    assert ndcg_at_k(["a", "b", "z"], rel, 10) == 1.0


def test_ndcg_worse_rank_scores_lower():
    rel = {"a", "b"}
    good = ndcg_at_k(["a", "b", "z"], rel, 10)
    bad = ndcg_at_k(["z", "a", "b"], rel, 10)
    assert bad < good
    assert good == 1.0  # both relevant items within k in an ideal arrangement
    assert 0 < bad < 1.0


def test_ndcg_empty_relevance_is_zero():
    assert ndcg_at_k(["a"], set(), 10) == 0.0


def test_ndcg_at_k_truncates():
    rel = {"j9"}
    assert ndcg_at_k(["x"] * 9 + ["j9"], rel, k=10) > 0
    assert ndcg_at_k(["x"] * 10 + ["j9"], rel, k=10) == 0.0  # beyond cutoff


def test_recall_and_mrr():
    rel = {"a", "b", "c"}
    assert recall_at_k(["a", "b"], rel, k=2) == 2 / 3
    assert mrr(["z", "a"], rel) == 1 / 2
    assert mrr(["z", "z"], rel) == 0.0


def test_evaluate_aggregates():
    rankings = {"c1": ["a", "b"], "c2": ["b", "a"]}
    relevance = {"c1": {"a"}, "c2": {"c"}}
    m = evaluate(rankings, relevance, k=10)
    assert m["candidates"] == 2
    assert 0 <= m["ndcg@10"] <= 1 and 0 <= m["recall@10"] <= 1 and 0 <= m["mrr"] <= 1
    # c2 gets zero on all three (its relevant item never appears)
    assert m["mrr"] == 0.5


def test_evaluate_label_grouping():
    from rolerank_core.metrics import group_relevance_by_candidate

    labels = [("c1", "j1", 1), ("c1", "j2", 0), ("c2", "j1", 1)]
    grouped = group_relevance_by_candidate(labels)
    assert grouped == {"c1": {"j1"}, "c2": {"j1"}}


def test_metrics_math_matches_hand_computation():
    # ranked [a, z, b] vs relevant {a, b}: DCG = 1/log2(2) + 1/log2(4);
    # iDCG for 2 relevant items = 1/log2(2) + 1/log2(3).
    rel = {"a", "b"}
    val = ndcg_at_k(["a", "z", "b"], rel, k=3)
    manual = (1 / math.log2(2) + 1 / math.log2(4)) / (1 / math.log2(2) + 1 / math.log2(3))
    assert abs(val - manual) < 1e-9
