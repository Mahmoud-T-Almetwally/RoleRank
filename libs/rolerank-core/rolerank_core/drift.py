"""Population-Stability-Index drift check used on the skill-feature distribution."""

from __future__ import annotations

import math
from collections import Counter

MAX_BUCKETS = 10


def psi(expected: Counter[str] | dict[str, int], actual: Counter[str] | dict[str, int], eps: float = 1e-6) -> float:
    """PSI over categorical distributions (skill → count). Symmetric smoothing, 10-bucket cap.

    Returns PSI value; convention: <0.1 stable, 0.1–0.2 moderate shift, >0.2 significant.
    """
    keys = sorted(set(expected) | set(actual))
    e_total = sum(expected.values()) or 1
    a_total = sum(actual.values()) or 1
    e_frac = {k: max(expected.get(k, 0), eps) / e_total for k in keys}
    a_frac = {k: max(actual.get(k, 0), eps) / a_total for k in keys}
    # Keep the top buckets by combined mass, lump the rest (PSI is noise-sensitive to rare buckets).
    top = sorted(keys, key=lambda k: -(e_frac[k] + a_frac[k]))[:MAX_BUCKETS]
    value = sum((a_frac[k] - e_frac[k]) * math.log(a_frac[k] / e_frac[k]) for k in top)
    return round(value, 4)
