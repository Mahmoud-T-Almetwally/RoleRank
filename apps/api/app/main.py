"""RoleRank FastAPI application: fixture-mode by default, zero config.

Run: uvicorn app.main:app --reload   (from apps/api; see Makefile `make api`)
"""

from __future__ import annotations

import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .routers.api import router
from .store.fixture_store import FixtureStore

ROOT = Path(__file__).resolve().parents[3]  # repo root (apps/api/app/main.py → ../../..)


def _data_dir() -> Path:
    import os
    d = Path(os.environ.get("JOBIQ_DATA_DIR", ROOT / "data"))
    if not d.is_absolute():
        d = ROOT / d
    return d / "fixtures"


app = FastAPI(title="RoleRank API", version="0.1.0", description="Job recommendation demo API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],  # vite dev
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def latency_log(request: Request, call_next):
    """Serving-latency middleware → the 'monitoring' hook at demo scale (docs/MLOPS.md)."""
    start = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - start) * 1000
    response.headers["X-Process-Ms"] = f"{ms:.1f}"
    return response


store = FixtureStore(_data_dir())
app.include_router(router)


@app.get("/")
def root() -> dict:
    return {"service": "RoleRank API", "docs": "/docs", "data": store.counts}
