"""Deterministic fixture generator: the repo's default zero-config dataset.

Design goals (see docs/PLAN.md "Data policy"):
- Reproducible: single seed (42) → identical files on every machine.
- Honest: careers/skills correlate with the relevance labels, nothing else;
  candidate names are drawn independently of skill sets (no demographic signal).
- Useful: enough signal that baselines beat random, but hard enough that a
  learned model can still improve nDCG@10.

Outputs to data/fixtures/: jobs.jsonl, candidates.jsonl, relevance.jsonl
Relevance labels are derived from skill-set overlap, NOT from the hand-crafted
ranker, so they are an independent ground truth for evaluation.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from pathlib import Path

from rolerank_core.schemas import CandidateProfile, JobRecord, utcnow

SEED = 42
N_JOBS = 200
N_CANDS = 100

ROLE_FAMILIES = {
    "Backend Engineer": ["python", "sql", "docker", "rest", "postgres"],
    "Frontend Engineer": ["typescript", "react", "css", "html", "vite"],
    "Data Scientist": ["python", "statistics", "ml", "sql", "pandas"],
    "ML Engineer": ["python", "pytorch", "docker", "mlops", "aws"],
    "DevOps Engineer": ["terraform", "docker", "kubernetes", "aws", "linux"],
    "Data Engineer": ["python", "sql", "spark", "airflow", "kafka"],
    "Product Manager": ["roadmap", "analytics", "stakeholders", "agile"],
    "QA Engineer": ["pytest", "selenium", "ci", "api-testing"],
}
# Cross-family skills make matching non-trivial (shared vs unique skills).
COMMON_SKILLS = ["git", "english", "communication", "code-review"]
COMPANIES = ["Nile Analytics", "Cairo Systems", "Pyramid Labs", "Delta Data", "Oasis Cloud",
             "Sahara Tech", "Lotus AI", "Sphinx Soft", "Amber Ops", "Delta Robotics"]
LOCATIONS = ["Cairo, Egypt", "Remote", "Remote", "Berlin, Germany", "London, UK",
             "Amsterdam, NL", "Dubai, UAE", "Remote"]
SENIORITY = ["junior", "mid", "mid", "senior"]  # weighted
NAMES = ["A. Hassan", "M. Farouk", "N. Adel", "S. Kamel", "L. Ibrahim", "K. Mostafa",
         "H. Nosseir", "R. Selim", "T. Gouda", "Y. Zakaria", "D. Halim", "F. Ezzat",
         "O. Shenouda", "P. George", "J. Boulos", "M. Saad", "A. Lamei", "V. Riad"]


def generate(out_dir: Path, seed: int = SEED, n_jobs: int = N_JOBS, n_cands: int = N_CANDS) -> dict:
    rng = random.Random(seed)
    now = utcnow()

    roles = list(ROLE_FAMILIES)
    jobs: list[JobRecord] = []
    for i in range(n_jobs):
        role = rng.choice(roles)
        core = ROLE_FAMILIES[role]
        n_core = rng.randint(2, len(core))
        skills = sorted(rng.sample(core, n_core) + rng.sample(COMMON_SKILLS, rng.randint(0, 2)))
        seniority = rng.choice(SENIORITY)
        jobs.append(JobRecord(
            job_id=f"job-{i:04d}",
            title=f"{seniority.capitalize()} {role}" if rng.random() < 0.5 else role,
            company=rng.choice(COMPANIES),
            location=rng.choice(LOCATIONS),
            description=f"{role} at a growing team. Stack: {', '.join(skills)}. "
                        f"Ownership, mentorship, and on-call rotation included.",
            skills=skills,
            seniority=seniority,
            remote=rng.random() < 0.45,
            source="fixture",
            origin_url="",
            ingested_at=now,
        ))

    cands: list[CandidateProfile] = []
    for i in range(n_cands):
        # 60%: pick a home family (signal); 40%: mixed profile (harder matching).
        if rng.random() < 0.6:
            role = rng.choice(roles)
            pool = ROLE_FAMILIES[role]
        else:
            role = rng.choice(roles)
            pool = [s for fam in ROLE_FAMILIES.values() for s in fam]
        core = sorted(rng.sample(pool, min(len(pool), rng.randint(3, 6))))
        cands.append(CandidateProfile(
            candidate_id=f"cand-{i:03d}",
            name=rng.choice(NAMES),
            title=rng.choice(roles),
            skills=core + rng.sample(COMMON_SKILLS, rng.randint(0, 2)),
            experience_years=round(rng.uniform(0, 12), 1),
            preferred_locations=[rng.choice(LOCATIONS)],
            desired_roles=[role],
            remote_only=rng.random() < 0.2,
        ))

    # Relevance: label = 1 when skill overlap ≥ 40% of job's core skills.
    labels: list[tuple[str, str, int]] = []
    skill_index: Counter = Counter()
    for j in jobs:
        for s in j.skills:
            skill_index[s] += 1
    for c in cands:
        cskills = {s.lower() for s in c.skills}
        for j in jobs:
            jcore = {s.lower() for s in j.skills}
            overlap = len(cskills & jcore) / max(len(jcore), 1)
            if overlap >= 0.4:
                labels.append((c.candidate_id, j.job_id, 1))
    # Guarantee every candidate has ≥3 relevant jobs (regenerate tail if thin).
    by_cand: dict[str, set[str]] = {}
    for cid, jid, lab in labels:
        by_cand.setdefault(cid, set()).add(jid)
    for c in cands:
        if len(by_cand.get(c.candidate_id, set())) < 3:
            # attach 3 most-overlapping jobs regardless of threshold
            best = sorted(
                jobs,
                key=lambda j: -len({s.lower() for s in c.skills} & {s.lower() for s in j.skills}),
            )[:3]
            for j in best:
                by_cand.setdefault(c.candidate_id, set()).add(j.job_id)
    labels = [(cid, jid, 1) for cid, rels in by_cand.items() for jid in rels]

    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "jobs.jsonl", "w", encoding="utf-8") as f:
        for j in jobs:
            f.write(json.dumps(j.model_dump(), default=str) + "\n")
    with open(out_dir / "candidates.jsonl", "w", encoding="utf-8") as f:
        for c in cands:
            f.write(json.dumps(c.model_dump(), default=str) + "\n")
    with open(out_dir / "relevance.jsonl", "w", encoding="utf-8") as f:
        for cid, jid, lab in sorted(labels):
            f.write(json.dumps({"candidate_id": cid, "job_id": jid, "label": lab}) + "\n")

    stats = {
        "seed": seed,
        "jobs": len(jobs),
        "candidates": len(cands),
        "relevance_pairs": len(labels),
        "avg_relevant_per_candidate": round(len(labels) / max(n_cands, 1), 2),
        "top_skills": skill_index.most_common(10),
    }
    print(json.dumps(stats, indent=2))
    return stats


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/fixtures", type=Path)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    generate(args.out, seed=args.seed)
