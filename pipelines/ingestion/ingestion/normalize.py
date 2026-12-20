"""Normalize raw source payloads → JobRecord; dedup across sources.

Every record carries provenance (source, origin_url, ingested_at) per
docs/ARCHITECTURE.md "Data flow contract".
"""

from __future__ import annotations

import hashlib
import re

from rolerank_core.schemas import JobRecord, utcnow
from rolerank_core.text import tokenize

SENIORITY_PAT = re.compile(r"\b(senior|snr|sr|junior|jr|principal|staff|lead)\b", re.IGNORECASE)
SENIORITY_MAP = {
    "senior": "senior", "snr": "senior", "sr": "senior",
    "principal": "senior", "staff": "senior", "lead": "senior",
    "junior": "junior", "jr": "junior",
}
# Tiny tech-skill lexicon for live pulls (no ML yet): keeps the pipeline honest
# about what "skills" means before Phase 1 ESCO tagging lands.
SKILL_LEXICON = {
    "python", "sql", "docker", "kubernetes", "terraform", "aws", "gcp", "azure",
    "react", "typescript", "javascript", "node.js", "graphql", "postgresql",
    "mysql", "redis", "kafka", "spark", "airflow", "pytorch", "tensorflow",
    "ml", "llm", "nlp", "ci", "cd", "linux", "bash", "git", "go", "rust", "java",
    "css", "html", "figma", "etl", "api", "rest",
}


def _infer_seniority(title: str) -> str:
    m = SENIORITY_PAT.search(title or "")
    return SENIORITY_MAP[m.group(1).lower()] if m else "mid"


def _infer_skills(text: str, limit: int = 8) -> list[str]:
    toks = tokenize(text)
    seen: list[str] = []
    for t in toks:
        if t in SKILL_LEXICON and t not in seen:
            seen.append(t)
        if len(seen) >= limit:
            break
    return seen


def _hash(job_id: str) -> str:
    return hashlib.sha1(job_id.encode()).hexdigest()[:12]


def normalize_greenhouse(raw: dict, board: str) -> JobRecord:
    title = raw.get("title") or "Untitled"
    loc = raw.get("location") or {}
    text = " ".join(filter(None, [title, loc.get("name") or "", str(raw.get("content") or "")]))
    return JobRecord(
        job_id=f"gh-{board}-{raw.get('id')}",
        title=title,
        company=raw.get("company_name") or board,
        location=loc.get("name") or "",
        description=re.sub(r"<[^>]+>", " ", str(raw.get("content") or ""))[:2000],
        skills=_infer_skills(text),
        seniority=_infer_seniority(title),
        remote=bool(loc.get("name") and "remote" in str(loc.get("name", "")).lower()),
        source="greenhouse",
        origin_url=raw.get("absolute_url") or "",
        ingested_at=utcnow(),
    )


def normalize_lever(raw: dict, site: str) -> JobRecord:
    title = raw.get("text") or "Untitled"
    loc = raw.get("categories", {}).get("location") or ""
    text = " ".join(filter(None, [title, loc, raw.get("descriptionPlain") or ""]))
    return JobRecord(
        job_id=f"lev-{site}-{raw.get('id')}",
        title=title,
        company=raw.get("categories", {}).get("company") or site,
        location=loc,
        description=str(raw.get("descriptionPlain") or "")[:2000],
        skills=_infer_skills(text),
        seniority=_infer_seniority(title),
        remote="remote" in str(loc).lower(),
        source="lever",
        origin_url=raw.get("hostedUrl") or "",
        ingested_at=utcnow(),
    )


def normalize_remotive(raw: dict) -> JobRecord:
    title = raw.get("title") or "Untitled"
    text = " ".join(filter(None, [title, raw.get("description") or ""]))
    return JobRecord(
        job_id=f"rem-{raw.get('id')}",
        title=title,
        company=raw.get("company") or "",
        location=raw.get("candidate_required_location") or "Remote",
        description=str(raw.get("description") or "")[:2000],
        skills=_infer_skills(text),
        seniority=_infer_seniority(title),
        remote=True,  # Remotive is remote-only by definition
        source="remotive",
        origin_url=raw.get("url") or "",
        ingested_at=utcnow(),
    )


def dedup(records: list[JobRecord]) -> tuple[list[JobRecord], int]:
    """Dedup by canonical key: lowercase (company|title) hash + location-8 —
    the same posting from two sources collapses to one row (first source wins,
    provenance retained in `source`; cross-source dupes counted for the report)."""
    seen: dict[str, JobRecord] = {}
    dupes = 0
    for r in records:
        key = _hash(f"{r.company.lower().strip()}|{r.title.lower().strip()}|{r.location[:8].lower()}")
        if key in seen:
            dupes += 1
            continue
        seen[key] = r
    return list(seen.values()), dupes


def upsert(existing: list[JobRecord], incoming: list[JobRecord]) -> tuple[list[JobRecord], int, int]:
    """Merge a fresh pull into an existing corpus. Returns (merged, added, updated):
    matched-by-job_id records get field refresh (title/description/skills) keeping
    the original first_seen provenance semantics (ingested_at of first insert)."""
    by_id = {r.job_id: r for r in existing}
    added = updated = 0
    for r in incoming:
        old = by_id.get(r.job_id)
        if old is None:
            by_id[r.job_id] = r
            added += 1
        else:
            old.title, old.description, old.skills = r.title, r.description, r.skills
            updated += 1
    return list(by_id.values()), added, updated
