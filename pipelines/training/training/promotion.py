"""The promotion gate: the MLOps heart of the repo (docs/MLOPS.md §1).

A candidate model is promoted to staging/champion ONLY if its nDCG@10 on the
same eval split beats the champion by MIN_DELTA. Rejections are recorded —
that's the point: a gate that never rejects is theater.
"""

from __future__ import annotations

from .registry import Registry

METRIC = "ndcg@10"
MIN_DELTA = 0.005  # minimum meaningful improvement over the incumbent


def gate_decision(candidate_metrics: dict, champion_metrics: dict | None,
                  min_delta: float = MIN_DELTA) -> dict:
    """Pure function: compare metrics dicts → decision record."""
    champ = (champion_metrics or {}).get(METRIC)
    cand = candidate_metrics.get(METRIC)
    if cand is None:
        return {"decision": "reject", "reason": f"missing {METRIC} in candidate", "promoted": False}
    if champ is None:
        return {"decision": "promote", "reason": "no incumbent champion", "promoted": True,
                "delta": None}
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
    decision = gate_decision(metrics, champ["metrics"] if champ else None, min_delta)
    stage = "champion" if decision["promoted"] else "staging"
    entry = registry.register(name, version, metrics, params, data_fingerprint,
                              stage=stage if decision["promoted"] else "staging", notes=notes)
    entry["gate"] = decision
    if decision["promoted"]:
        registry.promote(name, "champion")
    return {"entry": entry, "decision": decision}
