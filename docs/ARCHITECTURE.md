# Architectural overview

```
            ┌────────────────────────── offline world ──────────────────────────┐
            │                                                                  │
 Kaggle 33K ─► scripts/pull_datasets.py ─► data/raw ─► pipelines/training      │
 HF matches ─┘        (make data)                    (baselines → models →     │
                                                        registry + reports)      │
 ESCO taxonomy ─► skill tagging (rolerank_core.skills)                              │
            │                                                                  │
            └──────────────────────────────────────────────────────────────────┘
            ┌────────────────────────── live world (opt-in) ────────────────────┐
            │                                                                  │
 Greenhouse ─► pipelines/ingestion ─► normalize → dedup ─► Postgres (+SQLite     │
 Lever      ─   (nightly GH Actions)            fallback)                        │
 Remotive   ─► provenance: source, first_seen, url                               │
            │                                                                  │
            └──────────────────────────────────────────────────────────────────┘

 apps/api (FastAPI) ──► rolerank_core.schemas  (one contract, everywhere)
        │  └─ store: fixture files OR Postgres rows (same shape)
 apps/web (React SPA) ─► GET /api/jobs, POST /api/recommend, POST /api/explain
        └─ match explainer renders feature-level score breakdown per job
```

## Components

| Component | Location | Responsibility | Failure mode |
|-----------|----------|----------------|---------------|
| Core lib | `libs/rolerank-core` | Schemas, cosine/overlap scoring, nDCG/Recall/MRR, skill extraction | Pure functions; unit-tested, no I/O |
| API | `apps/api` | Serves `/api/jobs`, `/api/recommend`, `/api/explain`, `/api/health` | Fixture store when no DB configured; 503 + clear error when data dir missing |
| Ingestion | `pipelines/ingestion` | Poll ATS/API sources, normalize to `JobRecord`, dedup by URL/title-hash | Skips unreachable source, continues others; never aborts the run |
| Training | `pipelines/training` | Baselines → dual-encoder → LTR; writes run manifests + registry updates | Promotion gate blocks any model that regresses nDCG@10 |
| Web | `apps/web` | Search UI + ranked results + "why this job" explainer panel | Falls back to fixture mode banner when API unreachable |

## The promotion gate (the MLOps heart of the repo)

`pipelines/training/promotion.py` implements a hard rule: a candidate model is promoted to
`staging` **only if** `ndcg@10(candidate) ≥ ndcg@10(champion) + MIN_DELTA` on the held-out
split. Champions live in `models/registry.json` (committed); binaries are gitignored. This
file — not a README claim — defines what "better" means in this repo.

## Data flow contract

1. Everything that enters `data/processed/` has `source`, `ingested_at`, `license` columns.
2. Everything the API serves comes from `rolerank_core.schemas` — one contract, no drift between
   training and serving.
3. Every model in the registry records its training data fingerprint (rows, sha1 of the
   processed dataset) so a metrics claim is always traceable to a dataset version.
