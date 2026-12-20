"""Drift check on the skill-feature distribution (docs/MLOPS.md §3)."""

from __future__ import annotations

from collections import Counter

from rolerank_core.drift import psi
from rolerank_core.schemas import JobRecord

STABLE, MODERATE, SIGNIFICANT = 0.1, 0.15, 0.2


def skill_distribution(jobs: list[JobRecord]) -> Counter[str]:
    c: Counter[str] = Counter()
    for j in jobs:
        for s in j.skills:
            c[s.lower()] += 1
    return c


def check_drift(baseline_jobs: list[JobRecord], current_jobs: list[JobRecord]) -> dict:
    """Compare skill distributions of two corpora (e.g., fixture-week vs live-week)."""
    value = psi(skill_distribution(baseline_jobs), skill_distribution(current_jobs))
    status = "stable" if value < STABLE else "moderate" if value < SIGNIFICANT else "significant"
    return {
        "psi": value,
        "status": status,
        "thresholds": {"stable_lt": STABLE, "significant_gt": SIGNIFICANT},
        "alert": status == "significant",
    }
