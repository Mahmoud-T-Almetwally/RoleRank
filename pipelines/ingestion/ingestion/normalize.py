"""Normalize raw source payloads → JobRecord; dedup across sources.

Every record carries provenance (source, origin_url, ingested_at) per
docs/ARCHITECTURE.md "Data flow contract". Payload shapes below were recorded
from the live APIs on 2026-12-21 (tests pin them) — normalizers written
against *real* payloads, not assumed ones.

Skill extraction uses the shared ESCO-anchored lexicon (rolerank_core.skills)
so live listings and fixture resumes speak the same skill vocabulary.
"""

from __future__ import annotations

import hashlib
import html
import re
from datetime import UTC, datetime

from rolerank_core.schemas import JobRecord, SalaryRange, utcnow
from rolerank_core.skills import canonical_skill, tag_skills

SENIORITY_PAT = re.compile(r"\b(senior|snr|sr|junior|jr|principal|staff|lead|head)\b", re.IGNORECASE)
SENIORITY_MAP = {
    "senior": "senior", "snr": "senior", "sr": "senior",
    "principal": "senior", "staff": "senior", "lead": "senior", "head": "senior",
    "junior": "junior", "jr": "junior",
}
EMPLOYMENT_MAP = {
    "full-time": "full-time", "full time": "full-time", "permanent": "full-time",
    "part-time": "part-time", "part time": "part-time",
    "contract": "contract", "contractor": "contract", "temporary": "contract",
    "freelance": "contract", "internship": "internship",
}


# --------------------------------------------------------------------------
# shared helpers
# --------------------------------------------------------------------------

def _infer_seniority(title: str, level: str = "") -> str:
    """Seniority from an explicit source level (best) or the title (fallback)."""
    lv = str(level or "").lower()
    if lv in {"junior", "mid", "senior"}:
        return lv
    if lv in {"executive"}:
        return "senior"
    m = SENIORITY_PAT.search(title or "")
    return SENIORITY_MAP[m.group(1).lower()] if m else "mid"


def normalize_employment_type(raw) -> str:
    s = str(raw or "").lower().replace("_", "-").strip()
    return EMPLOYMENT_MAP.get(s, "")


def _html_to_text(raw, cap: int = 2000) -> str:
    """HTML (possibly entity-escaped once or twice) → plain text."""
    if not raw:
        return ""
    txt = str(raw)
    for _ in range(3):  # some feeds double-escape entities
        unescaped = html.unescape(txt)
        if unescaped == txt:
            break
        txt = unescaped
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = txt.replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", txt).strip()[:cap]


def _parse_dt(raw) -> datetime | None:
    """Epoch seconds or ISO-ish string → aware UTC datetime (None if absent)."""
    if raw in (None, ""):
        return None
    try:
        if isinstance(raw, (int, float)):
            dt = datetime.fromtimestamp(float(raw), tz=UTC)
        else:
            s = str(raw).replace("Z", "+00:00")
            dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC).replace(microsecond=0)
    except (ValueError, TypeError, OSError):
        return None


_CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP"}
_CURRENCY_WORDS = {"usd": "USD", "eur": "EUR", "gbp": "GBP", "cad": "CAD", "chf": "CHF"}
_NUMBER_K = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(k\b)?", re.IGNORECASE)


def parse_salary(raw, default_currency: str = "USD") -> SalaryRange | None:
    """Free-text salary string → SalaryRange, or None when it can't be parsed
    honestly. Handles "$120k - $150k", "€60,000–€80,000 / year",
    "Up to $95k", "150K - 175K", "45000-60000 EUR annually".
    Never invents a number the listing didn't state."""
    if not raw or not isinstance(raw, str) or not raw.strip():
        return None
    s = raw.lower()
    currency = default_currency
    for sym, code in _CURRENCY_SYMBOLS.items():
        if sym in s:
            currency = code
            break
    for word, code in _CURRENCY_WORDS.items():
        if re.search(rf"\b{word}\b", s):
            currency = code
            break
    period = "year"
    if re.search(r"\b(per |a |annually|annual|yearly|year\b|\/\s*year|p\.a\.)", s):
        period = "year"
    if re.search(r"\b(month|monthly|monat)\b", s):
        period = "month"
    if re.search(r"\b(hour|hourly|std\.?)\b", s):
        period = "hour"

    pairs = _NUMBER_K.findall(s)
    values: list[float] = []
    for num, k in pairs:
        v = float(num.replace(",", ""))
        if k:
            v *= 1000
        values.append(v)
    # "120 - 150k": the k suffix applies to the whole range
    if values and any(k for _, k in pairs):
        values = [v * 1000 if v < 1000 else v for v in values]
    values = [v for v in values if 1000 <= v <= 5_000_000]
    if not values:
        return None
    if len(values) == 1:
        if re.search(r"up to|up to\b|max(imum)?|unter", s):
            lo, hi = None, values[0]
        else:
            lo, hi = values[0], values[0]
    else:
        lo, hi = min(values[:2]), max(values[:2])
    if lo is not None and hi is not None and hi > lo * 10:  # garbage range
        return None
    return SalaryRange(currency=currency, min=lo, max=hi, period=period, raw=raw.strip())


def _skills_from(title: str, text: str, extra_tags=(), limit: int = 10) -> list[str]:
    """Canonical skills from source tags (when the source provides them) plus
    ESCO-lexicon tagging over the posting text."""
    out: list[str] = []
    for t in extra_tags or []:
        c = canonical_skill(str(t))
        if c and c not in out:
            out.append(c)
    for s in tag_skills(f"{title} {text}", limit=limit + len(out)):
        if s not in out:
            out.append(s)
    return out[:limit]


def _hash(job_id: str) -> str:
    return hashlib.sha1(job_id.encode()).hexdigest()[:12]


# --------------------------------------------------------------------------
# per-source normalizers (payload shapes recorded from the real APIs)
# --------------------------------------------------------------------------

def normalize_greenhouse(raw: dict, board: str) -> JobRecord:
    """Greenhouse `?content=true` payload: id, title, company_name, absolute_url,
    location{name}, content (HTML), departments[{name}], first_published,
    application_deadline."""
    title = raw.get("title") or "Untitled"
    loc = (raw.get("location") or {}).get("name") or ""
    content = _html_to_text(raw.get("content"))
    departments = [d.get("name") for d in (raw.get("departments") or []) if d.get("name")]
    return JobRecord(
        job_id=f"gh-{board}-{raw.get('id')}",
        title=title,
        company=raw.get("company_name") or board,
        location=loc,
        description=content,
        skills=_skills_from(title, content),
        seniority=_infer_seniority(title),
        remote="remote" in loc.lower(),
        source="greenhouse",
        origin_url=raw.get("absolute_url") or "",
        ingested_at=utcnow(),
        department=departments[0] if departments else "",
        posted_at=_parse_dt(raw.get("first_published")),
        application_deadline=_parse_dt(raw.get("application_deadline")),
    )


def normalize_remotive(raw: dict) -> JobRecord:
    """Remotive payload: id, url, title, company_name, category, job_type
    ("full_time"), candidate_required_locations (nullable), description (HTML),
    publication_date, salary (free text, often empty), tags [...]."""
    title = raw.get("title") or "Untitled"
    loc = raw.get("candidate_required_locations") or "Anywhere"
    desc = _html_to_text(raw.get("description"))
    return JobRecord(
        job_id=f"rem-{raw.get('id')}",
        title=title,
        company=raw.get("company_name") or "",
        location=loc,
        description=desc,
        skills=_skills_from(title, desc, extra_tags=raw.get("tags") or []),
        seniority=_infer_seniority(title),
        remote=True,  # Remotive is remote-only by definition
        source="remotive",
        origin_url=raw.get("url") or "",
        ingested_at=utcnow(),
        employment_type=normalize_employment_type(raw.get("job_type")),
        industry=raw.get("category") or "",
        salary=parse_salary(raw.get("salary")),
        posted_at=_parse_dt(raw.get("publication_date")),
    )


def normalize_arbeitnow(raw: dict) -> JobRecord:
    """Arbeitnow payload: slug, company_name, title, description (HTML, often
    entity-escaped), job_types[], location, remote (bool), tags[], url,
    created_at (epoch or ISO), salary (annual EUR, mostly null)."""
    title = raw.get("title") or "Untitled"
    desc = _html_to_text(raw.get("description"))
    job_types = raw.get("job_types") or []
    salary = None
    if isinstance(raw.get("salary"), (int, float)) and raw["salary"] > 0:
        salary = SalaryRange(currency="EUR", min=float(raw["salary"]), max=None, period="year")
    else:
        salary = parse_salary(raw.get("salary"), default_currency="EUR")
    return JobRecord(
        job_id=f"arb-{raw.get('slug') or _hash(str(raw.get('url') or title))}",
        title=title,
        company=raw.get("company_name") or "",
        location=raw.get("location") or "",
        description=desc,
        skills=_skills_from(title, desc, extra_tags=raw.get("tags") or []),
        seniority=_infer_seniority(title),
        remote=bool(raw.get("remote")),
        source="arbeitnow",
        origin_url=raw.get("url") or "",
        ingested_at=utcnow(),
        employment_type=normalize_employment_type(job_types[0] if job_types else ""),
        posted_at=_parse_dt(raw.get("created_at")),
        salary=salary,
    )


def normalize_jobicy(raw: dict) -> JobRecord:
    """Jobicy payload: id, url, jobTitle, companyName, jobDescription (HTML),
    jobExcerpt, jobIndustry[], jobType[] ("Full-Time"), jobLevel ("Any"|
    "Junior"|"Mid"|"Senior"|"Executive"), jobGeo, pubDate, expiryDate, salary
    (free text like "$95,000 - $115,000 annually")."""
    title = raw.get("jobTitle") or "Untitled"
    desc = _html_to_text(raw.get("jobDescription"))
    industries = raw.get("jobIndustry") or []
    job_types = raw.get("jobType") or []
    return JobRecord(
        job_id=f"jobicy-{raw.get('id')}",
        title=title,
        company=raw.get("companyName") or "",
        location=raw.get("jobGeo") or "Remote",
        description=desc,
        skills=_skills_from(title, f"{raw.get('jobExcerpt') or ''} {desc}"),
        seniority=_infer_seniority(title, level=raw.get("jobLevel")),
        remote=True,  # Jobicy is a remote-jobs board
        source="jobicy",
        origin_url=raw.get("url") or "",
        ingested_at=utcnow(),
        employment_type=normalize_employment_type(job_types[0] if job_types else ""),
        industry=industries[0] if industries else "",
        salary=parse_salary(raw.get("salary"), default_currency="USD"),
        posted_at=_parse_dt(raw.get("pubDate")),
        application_deadline=_parse_dt(raw.get("expiryDate")),
    )


# --------------------------------------------------------------------------
# dedup / merge
# --------------------------------------------------------------------------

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
            old.salary = r.salary or old.salary
            updated += 1
    return list(by_id.values()), added, updated
