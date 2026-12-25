"""Phase 1 schema + skill-tagging tests: rich records, durations, salary,
ESCO-anchored lexicon."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from rolerank_core.schemas import (
    CandidateProfile,
    Education,
    JobRecord,
    Project,
    SalaryRange,
    WorkExperience,
    months_between,
)
from rolerank_core.skills import (
    SKILL_LEXICON,
    canonical_skill,
    esco_anchors,
    tag_skills,
)

REPO = Path(__file__).resolve().parents[3]


# ---------- schemas ----------

def test_work_experience_duration():
    w = WorkExperience(company="Acme", title="Engineer", start="2023-06", end=None)
    assert w.duration_months == months_between("2023-06", None, ref="2026-12") == 42
    assert w.display_duration() == "3 yrs 6 mos"
    assert months_between("2020-01", "2023-06") == 41
    assert months_between("2023-06", "2023-06") == 0


def test_salary_range_display():
    s = SalaryRange(currency="USD", min=95_000, max=110_000, period="year")
    assert s.display() == "$95k–$110k / year"
    assert SalaryRange().display() == "Salary not disclosed"
    assert SalaryRange(currency="EUR", min=60_000, max=60_000).display() == "€60k / year"


def test_job_text_blob_includes_rich_fields():
    j = JobRecord(job_id="j", title="Backend", company="Acme", description="api work",
                  skills=["python"], responsibilities=["Own services end-to-end"],
                  requirements=["Strong python"], nice_to_have=["Kubernetes"],
                  department="Engineering", industry="Fintech")
    blob = j.text_blob()
    assert "own services end-to-end" in blob
    assert "strong python" in blob
    assert "kubernetes" in blob
    assert "engineering" in blob and "fintech" in blob


def test_candidate_text_blob_includes_resume():
    c = CandidateProfile(
        candidate_id="c", title="ML Engineer", skills=["pytorch"], summary="I ship models.",
        work_history=[WorkExperience(company="Acme", title="ML Engineer", start="2024-01",
                                      end=None, responsibilities=["Deploy pytorch models"])],
        projects=[Project(name="Fraud Service", description="realtime", tech_stack=["kafka"])],
        education=[Education(degree="MSc", field="Computer Science")],
    )
    blob = c.text_blob()
    assert "i ship models." in blob
    assert "acme" in blob and "deploy pytorch models" in blob
    assert "fraud service" in blob and "kafka" in blob
    assert "msc computer science" in blob


def test_old_records_still_parse():
    """Backward compat: a Phase-0-shaped record loads with defaults."""
    j = JobRecord(job_id="job-0000", title="Backend", company="Acme", skills=["python"], remote=True)
    assert j.responsibilities == [] and j.salary is None and j.employment_type == ""


# ---------- skill tagging ----------

def test_tag_skills_multiword_and_boundaries():
    text = "Senior ML engineer: PyTorch, Kubernetes, strong communication, CI/CD pipelines"
    assert "ml" in tag_skills(text)          # "ML" via canonical label
    assert "pytorch" in tag_skills(text)
    assert "kubernetes" in tag_skills(text)
    assert "cd" in tag_skills(text)          # via CI/CD alias
    assert "ci" in tag_skills(text)
    tagged = tag_skills("Natural language processing with large language models")
    assert "nlp" in tagged and "llm" in tagged


def test_tag_skills_no_substring_false_positives():
    assert "ci" not in tag_skills("Cairo city has great weather")       # 'ci' in city
    assert "java" not in tag_skills("We use JavaScript everywhere")     # java in javascript
    assert "java" in tag_skills("We use Java and JavaScript")            # real mention ok
    assert "react" not in tag_skills("A reactive personality helps")     # react-ive blocked
    assert "rest" not in tag_skills("The restaurant rests on a hill")   # rest/restaurant


def test_canonical_skill():
    assert canonical_skill("PostgreSQL") == "postgres"
    assert canonical_skill("K8s") == "kubernetes"
    assert canonical_skill("nope") is None


def test_lexicon_alias_integrity():
    for label, entry in SKILL_LEXICON.items():
        assert label and isinstance(label, str)
        # aliases never include the canonical label itself (implicit) and
        # are all non-empty strings
        assert label not in entry.aliases
        assert all(isinstance(a, str) and a for a in entry.aliases)


def test_esco_anchors_reference_consistency():
    """Every anchor in the generated module must appear in the committed
    provenance file (data/reference/esco_skills.jsonl) — the paper trail."""
    ref = REPO / "data" / "reference" / "esco_skills.jsonl"
    if not ref.exists():  # zero-config: reference file is committed, but don't
        pytest.skip("esco reference file not present")  # hard-fail CI if absent
    rows = {}
    for line in ref.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["term"]] = row
    for term, uri in esco_anchors().items():
        assert term in rows, f"anchor {term} missing from reference file"
        assert rows[term]["matched"] and rows[term]["esco_uri"] == uri
    assert len(esco_anchors()) > 15  # a meaningful subset is anchored
