# Live jobs snapshot — provenance

This file is the provenance record for `live_jobs.jsonl` in this directory:
**real job listings pulled from public, key-free APIs**, normalized to
`JobRecord` and deduplicated. It is committed so the repo demonstrates real
data in offline mode, but it is a **snapshot** — it will go stale; regenerate
with the command below.

## Pull record

| Field | Value |
|---|---|
| Fetched at | 2026-12-21 04:29:20 UTC |
| Generator | `python -m ingestion.cli run --boards stripe,figma --remotive --arbeitnow --jobicy --max-per-source 40 --out data/live --write-report reports/ingestion_runs` |
| Raw records kept | 174 |
| After cross-source dedup | **173 unique** (1 duplicate collapsed) |

| Source | Endpoint | Fetched | Kept | Terms |
|---|---|---|---|---|
| Greenhouse (stripe board) | `boards-api.greenhouse.io/v1/boards/stripe/jobs?content=true` | 739 | 40 | public ATS endpoint, no key |
| Greenhouse (figma board) | `boards-api.greenhouse.io/v1/boards/figma/jobs?content=true` | 152 | 40 | public ATS endpoint, no key |
| Remotive | `remotive.com/api/remote-jobs` | 14 | 14 | free feed; ≤4 calls/day, 24h delay, **attribution required** |
| Arbeitnow | `www.arbeitnow.com/api/job-board-api` | 300 | 40 | free job-board API, no key |
| Jobicy | `jobicy.com/api/v2/remote-jobs` | 40 | 40 | free remote-jobs API, no key |

Every row carries `source`, `origin_url`, `ingested_at` (and `posted_at` when
the source provides it), so any listing can be traced back to its origin and
removed on request. Salary is stored only when the listing states one (8 of
173 do) — never invented.

## Attribution (required by Remotive, good practice for the rest)

Job data in this snapshot comes from the public boards of **Greenhouse**
customers (Stripe, Figma), **Remotive** (remotive.com), **Arbeitnow**
(arbeitnow.com), and **Jobicy** (jobicy.com), fetched via their public APIs on
2026-12-21. Listings belong to their originating companies.

## Notes

- Skills are tagged with the shared ESCO-anchored lexicon
  (`rolerank_core.skills`) — a listing only gets a skill tag that its own text
  (or the source's tags) supports.
- To refresh: re-run the command above (network required). CI never does this.
- To use in the API: `ROLERANK_LIVE_SNAPSHOT=1 make api` merges this snapshot
  with the fixture corpus; `make api` stays fixture-only (zero-config default).
- Deletion requests: remove the row(s) by `origin_url` and commit — provenance
  fields exist exactly to make that possible (right-to-be-forgotten hygiene).
