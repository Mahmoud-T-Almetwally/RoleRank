# Architectural overview

```
            ┌────────────────── offline world ──────────────────────────┐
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
            ┌────────────────── live world (opt-in) ───────────────────┐
            │                                                                  │
 Greenhouse ─► pipelines/ingestion ─► normalize → dedup ─► Postgres sink     │
 Remotive   │   (nightly GH Actions,        ingestion/postgres_sink.py:      │
 Arbeitnow  │    ENABLE_LIVE_INGESTION)    ON CONFLICT (job_id) keeps        │
 Jobicy     ─► provenance: source, origin_url, first_seen, ingested_at       │
            │                                                                  │
            │   committed snapshot: data/live/live_jobs.jsonl (offline mode) │
            │   freshness alert: newest first_seen stale > 48h → issue      │
            └──────────────────────────────────────────────────────────────────┘

 apps/api (FastAPI) ──► rolerank_core.schemas  (one contract, everywhere)
        │  └─ store: fixture files (+ optional live snapshot) OR Postgres rows
 apps/web (React SPA) ─► GET /api/jobs(+/{id}), GET /api/candidates(+/{id}),
        └─ POST /api/recommend, POST /api/explain
           Jobs tab: search with expandable full postings, ranked cards with
           match meters, two-stage explainer (leave-one-out attributions).
           Candidates tab: Candidate Studio — browse 100 full resumes,
           customize any of them, or create one from scratch; both flows post
           the FULL inline profile contract through /recommend + /explain,
           so ad-hoc profiles rank through the identical feature pipeline.
```

## Components

| Component | Location | Responsibility | Failure mode |
|-----------|----------|----------------|---------------|
| Core lib | `libs/rolerank-core` | Rich schemas, overlap scoring, nDCG/Recall/MRR, ESCO-anchored skill tagging | Pure functions; unit-tested, no I/O |
| API | `apps/api` | Serves `/api/jobs(+/{id})`, `/api/candidates(+/{id})`, `/api/recommend`, `/api/explain`, `/api/health`; inline profiles accept the full resume contract | Fixture store when no DB configured; 503 + clear error when data dir missing |
| Ingestion | `pipelines/ingestion` | Poll free public APIs (Greenhouse/Remotive/Arbeitnow/Jobicy), normalize to `JobRecord`, dedup; normalizers pinned to recorded real payloads; Postgres sink (`postgres_sink.py`) with first_seen-provenance upserts | Skips unreachable source, continues others; never aborts the run; sink failures raise → workflow issue |
| Training | `pipelines/training` | Baselines → dual-encoder → LTR; writes run manifests + `reports/metrics.json` + registry updates | Promotion gate blocks any model that regresses nDCG@10 |
| Web | `apps/web` | Tabbed SPA: Jobs tab (search + expandable postings, ranked cards, two-stage explainer) and Candidates tab (Candidate Studio: browse, customize, create-from-scratch) | Falls back to fixture-mode banner when API unreachable |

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
