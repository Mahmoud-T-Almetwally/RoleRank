# MLOps runbook

Everything "ops" about this repo, in one page: how a model is trained, gated, promoted,
served, and monitored.

## 1. Lifecycle

```
make data (Phase 1) or fixtures ─► data/processed
        │
        ▼
pipelines/training (make train)
        │  baselines → dual-encoder → two-stage LTR (retrieval → re-rank)
        │  each run: reports/runs/<ts>.json  {metrics, params, data_fingerprint}
        ▼
promotion gate (promotion.py)
        │  ndcg@10(candidate) ≥ champion + MIN_DELTA  → stage=staging
        │  corpus fingerprint changed → explicit re-baseline (new leaderboard generation)
        │  else → rejected, recorded in run manifest
        ▼
models/registry.json  (committed; git history = promotion history)
        │
        ▼
apps/api serves the champion (pure-JSON artifacts, no ML deps; /api/health reports model version)
```

## 2. CI/CD (GitHub Actions)

- **ci.yml (every push/PR):** ruff lint + pytest over `libs/`, `pipelines/`, `apps/api`,
  `scripts/tests`; vite build + vitest over `apps/web`; zero network, fixture mode only.
- **nightly-ingestion.yml (Phase 5, schedule):** polls live sources on opt-in
  (`ENABLE_LIVE_INGESTION` repo variable + `JOBIQ_DATABASE_URL` secret), upserts Postgres via
  `ingestion/postgres_sink.py` (ON CONFLICT keeps `first_seen` provenance), runs the
  freshness check (newest `first_seen` older than 48h fails the workflow), writes
  `reports/ingestion_runs/<date>.json`, opens an issue on failure (never fails silently).
- **retrain.yml (manual/scheduled):** `make train`, then the promotion gate; on a new
  champion it commits `models/registry.json` + `reports/metrics.json` back to the branch
  via `[bot] model promotion` commit.

## 3. Monitoring hooks (what "monitoring" means at demo scale)

| Signal | Where | How |
|--------|-------|-----|
| Feature drift (PSI) | `pipelines/training/drift.py` | skill-distribution PSI fixture-week vs live-week; alert > 0.2 |
| Serving latency | API middleware → `reports/api_metrics.jsonl` | p50/p95 per endpoint; logged per request |
| Data freshness | Postgres `jobs.first_seen` + `reports/ingestion_runs/*.json` | nightly workflow checks newest `first_seen`; staleness alert at 48h |
| Model version | `GET /api/health` | registry version + data fingerprint served at runtime |

## 4. Rollback

The registry is append-only: promoting v(n+1) never deletes v(n). Serving loads
`champion`; rollback = re-pointing `champion` to the previous entry (a one-line JSON
edit + redeploy) and is a documented, tested path (`tests/test_promotion.py::test_rollback`).

## 5. Honest-scale disclaimer

This is a portfolio system on free tiers: SQLite in dev, Neon/Render Postgres in prod
deployment, one API dyno, nightly (not streaming) ETL. The *discipline* (gates, provenance,
drift checks, rollback) is the transferable part; the infrastructure is deliberately tiny.
