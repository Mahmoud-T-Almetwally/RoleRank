# Architectural overview

```
            ┌────────────────────────── offline world ──────────────────────────┐
            │                                                                  │
 fixtures ─► scripts/generate_fixtures.py ─► data/fixtures ─► pipelines/      │
 (seed 42)   full postings + full resumes          │            training       │
                                                 ▼                (baselines → │
 live API  ─► pipelines/ingestion ─► data/live (committed  → models → registry  │
 snapshot)     normalize → dedup       + reports)     + reports)                 │
            │                                                                  │
 ESCO taxonomy ─► skill tagging (rolerank_core.skills; anchors in data/reference)│
            │                                                                  │
            └──────────────────────────────────────────────────────────────────┘
            ┌────────────────────────── live world (opt-in) ───────────────────┐
            │                                                                  │
 Greenhouse ─► pipelines/ingestion ─► normalize → dedup ─► Postgres (+SQLite     │
 Remotive   ─   (nightly GH Actions)            fallback)                        │
 Arbeitnow  ─► provenance: source, first_seen, url                               │
 Jobicy     ─► committed snapshot: data/live/live_jobs.jsonl (servable offline)  │
            │                                                                  │
            └──────────────────────────────────────────────────────────────────┘

 apps/api (FastAPI) ──► rolerank_core.schemas  (one contract, everywhere)
        │  └─ store: fixture files (+ optional live snapshot) OR Postgres rows
 apps/web (React SPA) ─► GET /api/jobs(+/{id}), GET /api/candidates/{id},
        └─ POST /api/recommend, POST /api/explain
           match explainer renders feature-level score breakdown per job
```

## Components

| Component | Location | Responsibility | Failure mode |
|-----------|----------|----------------|---------------|
| Core lib | `libs/rolerank-core` | Rich schemas, overlap scoring, nDCG/Recall/MRR, ESCO-anchored skill tagging | Pure functions; unit-tested, no I/O |
| API | `apps/api` | Serves `/api/jobs(+/{id})`, `/api/candidates/{id}`, `/api/recommend`, `/api/explain`, `/api/health` | Fixture store when no DB configured; 503 + clear error when data dir missing |
| Ingestion | `pipelines/ingestion` | Poll free public APIs (Greenhouse/Remotive/Arbeitnow/Jobicy), normalize to `JobRecord`, dedup; normalizers pinned to recorded real payloads | Skips unreachable source, continues others; never aborts the run |
| Training | `pipelines/training` | Baselines → dual-encoder → LTR; writes run manifests + `reports/metrics.json` + registry updates | Promotion gate blocks any model that regresses nDCG@10 |
| Web | `apps/web` | Search with expandable postings, ranked cards, candidate profile preview, "why this job" explainer panel | Falls back to fixture mode banner when API unreachable |

## The promotion gate (the MLOps heart of the repo)

`pipelines/training/promotion.py` implements a hard rule: a candidate model is promoted to
`staging` **only if** `ndcg@10(candidate) ≥ ndcg@10(champion) + MIN_DELTA` on the held-out
split. When the corpus fingerprint changes, the gate explicitly **re-baselines** instead —
cross-corpus nDCG comparisons are meaningless, so the leaderboard restarts on the new data
generation and the reason is recorded. Champions live in `models/registry.json` (committed);
binaries are gitignored. This file — not a README claim — defines what "better" means here.

## Data flow contract

1. Everything that enters `data/processed/` has `source`, `ingested_at`, `license` columns.
2. Everything the API serves comes from `rolerank_core.schemas` — one contract, no drift between
   training and serving.
3. Every model in the registry records its training data fingerprint (rows, sha1 of the
   processed dataset) so a metrics claim is always traceable to a dataset version.
