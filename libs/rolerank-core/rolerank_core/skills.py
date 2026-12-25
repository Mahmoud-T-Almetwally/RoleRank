"""ESCO-anchored skill tagging: free text → canonical skill labels.

One vocabulary shared by the fixture generator and the live-ingestion
normalizers, so a "pytorch" seen in a Remotive description and a "PyTorch"
in a fixture resume normalize to the same token before they ever reach a
model (train/serve consistency, docs/ARCHITECTURE.md "Data flow contract").

- `tag_skills(text)` scans aliases (incl. multi-word phrases like
  "machine learning") longest-first with word boundaries, and returns
  canonical labels in first-seen order.
- ESCO anchors: `scripts/pull_esco.py` queries the ESCO API for every label
  and writes two artifacts — `data/reference/esco_skills.jsonl` (the
  provenance record, committed) and `rolerank_core/_esco_anchors.py`
  (a generated dict, imported here so anchoring stays pure/no-I/O at
  runtime). ESCO is the EU taxonomy of ~13K skills; our lexicon anchors
  the subset the project actually uses.
- Pure module: no I/O, deterministic, unit-testable.
"""

from __future__ import annotations

import re
from typing import NamedTuple


class SkillEntry(NamedTuple):
    aliases: tuple[str, ...]
    category: str


# Canonical label → entry. Aliases are lowercase; the canonical label is
# itself an alias. Keep both sides of the lexicon in sync with the fixture
# generator's ROLE_FAMILIES vocabulary.
SKILL_LEXICON: dict[str, SkillEntry] = {
    # -- programming languages & core engineering --
    "python": SkillEntry(("python3", "python 3"), "engineering"),
    "java": SkillEntry((), "engineering"),
    "go": SkillEntry(("golang",), "engineering"),
    "rust": SkillEntry((), "engineering"),
    "c++": SkillEntry(("c++ development",), "engineering"),
    "sql": SkillEntry(("structured query language",), "data"),
    "typescript": SkillEntry(("ts",), "engineering"),
    "javascript": SkillEntry(("js", "es6"), "engineering"),
    "html": SkillEntry(("html5",), "engineering"),
    "css": SkillEntry(("css3", "scss", "sass"), "engineering"),
    "graphql": SkillEntry((), "engineering"),
    "rest": SkillEntry(("rest api", "restful", "restful api", "rest apis"), "engineering"),
    "microservices": SkillEntry(("microservices architecture", "micro-services"), "engineering"),
    "api": SkillEntry(("api design", "api development", "apis"), "engineering"),
    # -- frameworks / tooling --
    "react": SkillEntry(("react.js", "reactjs", "react js"), "engineering"),
    "vue": SkillEntry(("vue.js", "vuejs"), "engineering"),
    "angular": SkillEntry((), "engineering"),
    "next.js": SkillEntry(("nextjs", "next js"), "engineering"),
    "tailwind": SkillEntry(("tailwindcss", "tailwind css"), "engineering"),
    "vite": SkillEntry((), "engineering"),
    "webpack": SkillEntry((), "engineering"),
    "node.js": SkillEntry(("nodejs", "node js", "node"), "engineering"),
    "django": SkillEntry((), "engineering"),
    "fastapi": SkillEntry((), "engineering"),
    "spring": SkillEntry(("spring boot", "springboot"), "engineering"),
    "flask": SkillEntry((), "engineering"),
    # -- data stores --
    "postgres": SkillEntry(("postgresql", "psql"), "data"),
    "mysql": SkillEntry((), "data"),
    "mongodb": SkillEntry(("mongo",), "data"),
    "redis": SkillEntry((), "data"),
    "kafka": SkillEntry(("apache kafka",), "data"),
    "snowflake": SkillEntry((), "data"),
    "dbt": SkillEntry(("data build tool",), "data"),
    # -- data / ml --
    "ml": SkillEntry(("machine learning", "machine-learning", "machine-learning models"), "data"),
    "statistics": SkillEntry(("statistical analysis", "statistical modeling"), "data"),
    "pandas": SkillEntry((), "data"),
    "numpy": SkillEntry((), "data"),
    "sklearn": SkillEntry(("scikit-learn", "scikit learn"), "data"),
    "pytorch": SkillEntry(("py torch", "torch"), "data"),
    "tensorflow": SkillEntry((), "data"),
    "keras": SkillEntry((), "data"),
    "xgboost": SkillEntry((), "data"),
    "nlp": SkillEntry(("natural language processing",), "data"),
    "llm": SkillEntry(("large language models", "large language model", "llms"), "data"),
    "computer-vision": SkillEntry(("cv",), "data"),
    "forecasting": SkillEntry(("time series forecasting", "time-series forecasting"), "data"),
    "ab-testing": SkillEntry(("a/b testing", "a-b testing", "ab tests"), "data"),
    "tableau": SkillEntry((), "data"),
    "powerbi": SkillEntry(("power bi",), "data"),
    "r": SkillEntry((), "data"),
    "etl": SkillEntry(("elt",), "data"),
    "spark": SkillEntry(("apache spark", "pyspark"), "data"),
    "airflow": SkillEntry(("apache airflow",), "data"),
    "hadoop": SkillEntry((), "data"),
    "databricks": SkillEntry((), "data"),
    "warehouse": SkillEntry(("data warehouse", "data warehousing"), "data"),
    # -- ops / infra --
    "docker": SkillEntry(("docker compose", "containerization", "containers"), "ops"),
    "kubernetes": SkillEntry(("k8s", "eks"), "ops"),
    "terraform": SkillEntry(("iac", "infrastructure as code"), "ops"),
    "ansible": SkillEntry((), "ops"),
    "aws": SkillEntry(("amazon web services", "ec2", "s3", "lambda"), "ops"),
    "gcp": SkillEntry(("google cloud", "google cloud platform"), "ops"),
    "azure": SkillEntry(("microsoft azure",), "ops"),
    "linux": SkillEntry(("unix",), "ops"),
    "bash": SkillEntry(("shell scripting", "shell", "zsh"), "ops"),
    "git": SkillEntry(("github", "gitlab", "version control"), "engineering"),
    "ci": SkillEntry(("continuous integration", "ci pipelines"), "ops"),
    "cd": SkillEntry(("continuous delivery", "continuous deployment", "ci/cd", "cicd"), "ops"),
    "jenkins": SkillEntry((), "ops"),
    "gitlab-ci": SkillEntry(("gitlab pipelines",), "ops"),
    "prometheus": SkillEntry((), "ops"),
    "grafana": SkillEntry((), "ops"),
    "observability": SkillEntry(("monitoring", "telemetry", "opentelemetry"), "ops"),
    "sre": SkillEntry(("site reliability engineering", "site reliability"), "ops"),
    "mlops": SkillEntry((), "data"),
    # -- product / process / soft --
    "roadmap": SkillEntry(("roadmapping", "product roadmap"), "product"),
    "agile": SkillEntry(("scrum", "kanban"), "product"),
    "stakeholders": SkillEntry(("stakeholder management", "stakeholder communication"), "soft"),
    "analytics": SkillEntry(("product analytics", "data analysis"), "data"),
    "jira": SkillEntry((), "product"),
    "okrs": SkillEntry(("okr", "okr framework"), "product"),
    "project-management": SkillEntry(("project management", "program management"), "product"),
    "pytest": SkillEntry(("py test",), "engineering"),
    "selenium": SkillEntry((), "engineering"),
    "cypress": SkillEntry((), "engineering"),
    "playwright": SkillEntry((), "engineering"),
    "api-testing": SkillEntry(("api test automation", "api tests"), "engineering"),
    "test-automation": SkillEntry(("test automation framework",), "engineering"),
    "load-testing": SkillEntry(("performance testing",), "engineering"),
    "accessibility": SkillEntry(("a11y", "wcag"), "engineering"),
    "figma": SkillEntry((), "design"),
    "english": SkillEntry((), "soft"),
    "communication": SkillEntry(("communication skills",), "soft"),
    "code-review": SkillEntry(("code reviews", "peer review"), "soft"),
    "mentoring": SkillEntry(("mentorship", "coaching"), "soft"),
    "problem-solving": SkillEntry(("problem solving",), "soft"),
    "sales": SkillEntry(("business development", "b2b sales"), "business"),
    "marketing": SkillEntry(("digital marketing", "growth marketing"), "business"),
    "seo": SkillEntry(("search engine optimization",), "business"),
    "crm": SkillEntry(("salesforce", "hubspot"), "business"),
    "excel": SkillEntry(("microsoft excel", "spreadsheets"), "business"),
}

# Reverse index: alias (incl. canonical label) → canonical label, built once.
_ALIAS_TO_CANON: dict[str, str] = {}
_ALIAS_RE: dict[str, re.Pattern[str]] = {}
for _canon, _entry in SKILL_LEXICON.items():
    for _alias in {_canon, *_entry.aliases}:
        _ALIAS_TO_CANON[_alias] = _canon
        # word boundaries around [a-z0-9+#.-] aliases; lookarounds keep
        # "ci" out of "city" and "java" out of "javascript"
        _ALIAS_RE[_alias] = re.compile(rf"(?<![a-z0-9]){re.escape(_alias)}(?![a-z0-9])")
# longest aliases first so "machine learning" wins over "machine"-style overlaps
_ALIAS_ORDER = sorted(_ALIAS_TO_CANON, key=len, reverse=True)


def tag_skills(text: str, limit: int = 12) -> list[str]:
    """Free text → canonical skill labels, first-seen order, capped at `limit`.

    >>> tag_skills("Senior ML engineer: PyTorch, Kubernetes, strong communication")
    ['ml', 'pytorch', 'kubernetes', 'communication']
    """
    if not text:
        return []
    lowered = text.lower()
    seen: set[str] = set()
    out: list[str] = []
    for alias in _ALIAS_ORDER:
        if _ALIAS_RE[alias].search(lowered) and (canon := _ALIAS_TO_CANON[alias]) not in seen:
            seen.add(canon)
            out.append(canon)
            if len(out) >= limit:
                break
    return out


def canonical_skill(term: str) -> str | None:
    """One term → canonical label (or None if unknown)."""
    return _ALIAS_TO_CANON.get(term.strip().lower())


def esco_anchors() -> dict[str, str]:
    """Canonical label → ESCO skill URI, for the entries that have one.

    Anchors come from the generated `_esco_anchors.py` (see
    `scripts/pull_esco.py`); absent module → empty dict, never a crash —
    anchoring is a provenance nicety, not a runtime dependency.
    """
    try:
        from . import _esco_anchors
    except ImportError:
        return {}
    return {k: v for k, v in _esco_anchors.ANCHORS.items() if k in SKILL_LEXICON}
