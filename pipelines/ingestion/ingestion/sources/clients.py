"""Source clients: public, key-free job APIs → raw posting dicts.

Design: each client returns a list of *raw* dicts (source-shaped); normalization
to JobRecord happens in normalize.py. Keeping raw shapes separate makes fixture
tests trivial: feed a recorded payload, assert on the normalized output.

Sources (docs/DATA_SOURCES.md):
- Greenhouse: public ATS job-board endpoints, no auth, no key.
  `?content=true` is required — the plain list endpoint has no description.
- Remotive: free remote-jobs feed; ≤4 calls/day, 24h delay, attribution
  required (rendered in the web UI footer when live mode is on).
- Arbeitnow: free job-board API (EU-centric), no key.
- Jobicy: free remote-jobs API, no key.
- Lever: REMOVED — the public postings API was retired upstream (all sites
  return 404); see docs/DECISIONS.md #10.
"""

from __future__ import annotations

import httpx2

GREENHOUSE_URL = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"
REMOTIVE_URL = "https://remotive.com/api/remote-jobs"
ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"
JOBICY_URL = "https://jobicy.com/api/v2/remote-jobs"
TIMEOUT = httpx2.Timeout(15.0)
UA = "RoleRank-demo/0.1 (github.com/Mahmoud-T-Almetwally/RoleRank; educational demo)"


def _get(client: httpx2.Client | None, url: str) -> list | dict:
    own = client is None
    c = client or httpx2.Client(timeout=TIMEOUT, headers={"User-Agent": UA})
    try:
        r = c.get(url)
        r.raise_for_status()
        return r.json()
    finally:
        if own:
            c.close()


def fetch_greenhouse(board: str, client: httpx2.Client | None = None) -> list[dict]:
    """One Greenhouse board (e.g. 'stripe', 'figma') → raw job dicts (with content)."""
    payload = _get(client, GREENHOUSE_URL.format(board=board))
    return payload.get("jobs", []) if isinstance(payload, dict) else []


def fetch_remotive(limit: int = 50, client: httpx2.Client | None = None) -> list[dict]:
    """Remotive remote-jobs feed → raw job dicts. Respect: ≤4 calls/day."""
    payload = _get(client, f"{REMOTIVE_URL}?limit={max(1, limit)}")
    return payload.get("jobs", []) if isinstance(payload, dict) else []


def fetch_arbeitnow(client: httpx2.Client | None = None) -> list[dict]:
    """Arbeitnow job-board feed → raw job dicts (EU-centric)."""
    payload = _get(client, ARBEITNOW_URL)
    return payload.get("data", []) if isinstance(payload, dict) else []


def fetch_jobicy(count: int = 50, client: httpx2.Client | None = None) -> list[dict]:
    """Jobicy remote-jobs feed → raw job dicts."""
    payload = _get(client, f"{JOBICY_URL}?count={max(1, count)}")
    return payload.get("jobs", []) if isinstance(payload, dict) else []
