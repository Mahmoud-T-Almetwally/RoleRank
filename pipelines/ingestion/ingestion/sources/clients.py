"""Source clients: public, key-free job APIs → raw posting dicts.

Design: each client returns a list of *raw* dicts (source-shaped); normalization
to JobRecord happens in normalize.py. Keeping raw shapes separate makes fixture
tests trivial: feed a recorded payload, assert on the normalized output.

ToS notes (docs/DATA_SOURCES.md):
- Greenhouse/Lever: public ATS job-board endpoints, no auth, no key.
- Remotive: free feed; ≤4 calls/day, 24h delay, attribution required (enforced
  in the web UI footer when live mode is on).
"""

from __future__ import annotations

import httpx2

GREENHOUSE_URL = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs"
LEVER_URL = "https://api.lever.co/v0/a/{site}/postings"
REMOTIVE_URL = "https://remotive.com/api/remote-jobs"
TIMEOUT = httpx2.Timeout(15.0)
UA = "RoleRank-demo/0.1 (github.com/Mahmoud-T-Almetwally/RoleRank; educational demo)"


def fetch_greenhouse(board: str, client: httpx2.Client | None = None) -> list[dict]:
    """One Greenhouse board (e.g. 'stripe', 'figma', 'linear') → raw job dicts."""
    own = client is None
    c = client or httpx2.Client(timeout=TIMEOUT, headers={"User-Agent": UA})
    try:
        r = c.get(GREENHOUSE_URL.format(board=board))
        r.raise_for_status()
        return r.json().get("jobs", [])
    finally:
        if own:
            c.close()


def fetch_lever(site: str, client: httpx2.Client | None = None) -> list[dict]:
    """One Lever posting site (e.g. 'netflix') → raw posting dicts."""
    own = client is None
    c = client or httpx2.Client(timeout=TIMEOUT, headers={"User-Agent": UA})
    try:
        r = c.get(LEVER_URL.format(site=site))
        r.raise_for_status()
        return r.json()
    finally:
        if own:
            c.close()


def fetch_remotive(client: httpx2.Client | None = None) -> list[dict]:
    """Remotive remote-jobs feed → raw job dicts. Respect: ≤4 calls/day."""
    own = client is None
    c = client or httpx2.Client(timeout=TIMEOUT, headers={"User-Agent": UA})
    try:
        r = c.get(REMOTIVE_URL)
        r.raise_for_status()
        return r.json().get("jobs", [])
    finally:
        if own:
            c.close()
