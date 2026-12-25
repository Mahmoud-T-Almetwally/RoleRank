"""The promotion gate: the MLOps heart of the repo (docs/MLOPS.md §1).

A candidate model is promoted to staging/champion ONLY if its nDCG@10 on the
same eval split beats the champion by MIN_DELTA. Rejections are recorded —
that's the point: a gate that never rejects is theater.

Re-baseline rule (added Phase 1): when the corpus changes (new data
fingerprint), comparing nDCG across datasets is apples-to-oranges — the old
champion was never measured on this data. So a fingerprint mismatch promotes
the new best model as the new-generation baseline, and says so in `reason`.
"""

from __future__ import annotations

from .registry import Registry

METRIC = "ndcg@10"
MIN_DELTA = 0.005  # minimum meaningful improvement over the incumbent

_FP_KEYS = ("jobs", "candidates", "relevance_pairs", "label_source")


def _fingerprint_differs(a: dict | None, b: dict | None) -> bool:
    """True when the two data fingerprints describe different corpora."""
    if not a or not b:
        return False  # unknown fingerprint → behave like the classic gate
    return any(a.get(k) != b.get(k) for k in _FP_KEYS)


def _fp_summary(fp: dict | None) -> str:
    if not fp:
        return "unknown"
    return f"{fp.get('jobs', '?')} jobs / {fp.get('candidates', '?')} candidates"


def gate_decision(candidate_metrics: dict, champion_metrics: dict | None,
                  min_delta: float = MIN_DELTA,
                  candidate_fingerprint: dict | None = None,
                  champion_fingerprint: dict | None = None) -> dict:
    """Pure function: compare metrics dicts → decision record."""
    champ = (champion_metrics or {}).get(METRIC)
    cand = candidate_metrics.get(METRIC)
    if cand is None:
        return {"decision": "reject", "reason": f"missing {METRIC} in candidate", "promoted": False}
    if champ is None:
        return {"decision": "promote", "reason": "no incumbent champion", "promoted": True,
                "delta": None}
    if _fingerprint_differs(candidate_fingerprint, champion_fingerprint):
        return {"decision": "promote", "reason": (
                    "re-baseline: incumbent was trained on a different corpus "
                    f"({_fp_summary(champion_fingerprint)}); the leaderboard restarts "
                    "on the new data generation"),
                "promoted": True, "delta": None, "re_baseline": True}
    delta = round(cand - champ, 4)
    if delta >= min_delta:
        return {"decision": "promote", "reason": f"{METRIC} {champ} → {cand} (Δ{delta:+.4f} ≥ {min_delta})",
                "promoted": True, "delta": delta}
    return {"decision": "reject", "reason": f"{METRIC} {champ} → {cand} (Δ{delta:+.4f} < {min_delta})",
            "promoted": False, "delta": delta}


def promote_candidate(
    registry: Registry,
    name: str,
    version: int,
    metrics: dict,
    params: dict,
    data_fingerprint: dict,
    min_delta: float = MIN_DELTA,
    notes: str = "",
) -> dict:
    """Full gate + register + promote flow against a Registry instance."""
    champ = registry.champion
    decision = gate_decision(
        metrics, champ["metrics"] if champ else None, min_delta,
        candidate_fingerprint=data_fingerprint,
        champion_fingerprint=champ.get("data_fingerprint") if champ else None,
    )
    entry = registry.register(name, version, metrics, params, data_fingerprint,
                              stage="champion" if decision["promoted"] else "staging", notes=notes)
    entry["gate"] = decision
    if decision["promoted"]:
        registry.promote(name, "champion", version=version)
    return {"entry": entry, "decision": decision}
