"""Deterministic fixture generator v2: the repo's default zero-config dataset.

Design goals (see docs/PLAN.md "Data policy"):
- Reproducible: single seed (42) → identical files on every machine. All
  career dates and posting dates are anchored to a FIXED reference month
  (REFERENCE_DATE), so regeneration is byte-stable except `ingested_at`.
- Realistic: job postings carry responsibilities / requirements / nice-to-haves
  / benefits / salary bands / employment types; candidates carry a personal
  summary, a consistent work history (company, title, location, dates,
  responsibilities per stint), side projects, education, and languages.
  All content is clearly synthetic and labeled as fixture — realistic shape,
  no real persons or employers.
- Honest: careers/skills correlate with the relevance labels, nothing else;
  candidate names are drawn independently of skill sets (no demographic signal).
- Useful: enough signal that baselines beat random, but hard enough that a
  learned model can still improve nDCG@10.

Outputs to data/fixtures/: jobs.jsonl, candidates.jsonl, relevance.jsonl
Relevance labels are derived from skill-set overlap, NOT from the hand-crafted
ranker, so they are an independent ground truth for evaluation.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from rolerank_core.schemas import (
    CandidateProfile,
    Education,
    JobRecord,
    Project,
    SalaryRange,
    WorkExperience,
    utcnow,
)

SEED = 42
N_JOBS = 200
N_CANDS = 100
# Careers and postings are anchored to a fixed month → byte-stable regeneration.
REFERENCE_DATE = date(2026, 12, 1)

# --------------------------------------------------------------------------
# Content pools — the realism lives here. Everything is synthetic but shaped
# like real postings/resumes: consistent dates, plausible money, role-
# appropriate language.
# --------------------------------------------------------------------------

ROLE_FAMILIES: dict[str, dict] = {
    "Backend Engineer": {
        "core": ["python", "sql", "docker", "rest", "postgres"],
        "department": "Engineering",
        "titles": ["Backend Engineer", "Platform Engineer", "API Engineer"],
        "salary_base": 85_000,
        "mission": [
            "the APIs that every product surface builds on",
            "the core services behind our checkout and billing flows",
            "the service layer that keeps customer data consistent",
        ],
        "responsibilities": [
            "Design, build, and operate REST APIs consumed by product and partner teams",
            "Own services end-to-end: design doc, implementation, tests, rollout, on-call",
            "Optimize slow queries and evolve PostgreSQL schemas as traffic grows",
            "Improve reliability: SLOs, alerting, and blameless postmortems",
            "Review code and unblock teammates; raise the bar on test coverage",
            "Instrument services with structured logs, metrics, and traces",
            "Harden CI/CD so deploys are boring and reversible",
            "Write RFCs and design docs before large changes",
            "Partner with product to scope, estimate, and slice features",
            "Debug production issues across service boundaries",
            "Manage database migrations with zero-downtime tooling",
            "Mentor junior engineers through pairing and code review",
            "Keep dependencies patched and CVEs triaged",
            "Run load tests before every major launch",
        ],
        "nice_to_have": [
            "Kubernetes in production",
            "GraphQL schema design",
            "Event-driven architecture (Kafka or RabbitMQ)",
            "German or Arabic language skills",
            "Open-source contributions",
        ],
        "career_ladder": ["Junior Backend Engineer", "Backend Engineer", "Senior Backend Engineer"],
    },
    "Frontend Engineer": {
        "core": ["typescript", "react", "css", "html", "vite"],
        "department": "Engineering",
        "titles": ["Frontend Engineer", "UI Engineer", "Web Engineer"],
        "salary_base": 80_000,
        "mission": [
            "the product surfaces customers touch every day",
            "the design system and the pages built on it",
            "a fast, accessible web experience on every device",
        ],
        "responsibilities": [
            "Build and ship features in a React + TypeScript codebase",
            "Keep pages fast: bundle budgets, code-splitting, and Core Web Vitals",
            "Turn Figma designs into accessible, responsive components",
            "Maintain and grow the shared component library",
            "Write component and end-to-end tests that catch real regressions",
            "Pair with designers to nail edge cases before they ship",
            "Improve developer experience: tooling, linters, faster builds",
            "Handle browser quirks so users never have to",
            "Review PRs with an eye for accessibility and performance",
            "Own the error budget of the checkout funnel",
            "Instrument UX with analytics events product can trust",
            "Prototype ideas quickly, then productionize what works",
        ],
        "nice_to_have": [
            "Next.js and server-side rendering",
            "Tailwind at scale",
            "Design systems experience",
            "WebGL or canvas visualization",
            "Previous design background",
        ],
        "career_ladder": ["Junior Frontend Engineer", "Frontend Engineer", "Senior Frontend Engineer"],
    },
    "Data Scientist": {
        "core": ["python", "statistics", "ml", "sql", "pandas"],
        "department": "Data",
        "titles": ["Data Scientist", "Product Analyst", "Applied Scientist"],
        "salary_base": 95_000,
        "mission": [
            "the experimentation and forecasting culture of the company",
            "models that directly move revenue and retention metrics",
            "analytics that product teams actually act on",
        ],
        "responsibilities": [
            "Design and analyze A/B tests; guard against peeking and novelty effects",
            "Build forecasting models for demand, churn, and LTV",
            "Write SQL that stakeholders can reuse in their own dashboards",
            "Turn vague questions into well-formed analyses with clear caveats",
            "Build and maintain pandas-based analysis pipelines",
            "Communicate findings to non-technical partners with honest effect sizes",
            "Own metric definitions and keep dashboards from lying",
            "Prototype ML features; hand off the winners to the ML team",
            "Automate recurring reports before anyone asks twice",
            "Champion data quality: instrumentation, nulls, and lineage",
            "Mentor analysts on statistical rigor",
            "Run cohort and funnel analyses that shape roadmap decisions",
        ],
        "nice_to_have": [
            "Causal inference experience",
            "dbt and modern analytics stacks",
            "Bayesian methods",
            "Tableau or Power BI",
            "Experience with marketplace dynamics",
        ],
        "career_ladder": ["Data Analyst", "Data Scientist", "Senior Data Scientist"],
    },
    "ML Engineer": {
        "core": ["python", "pytorch", "docker", "mlops", "aws"],
        "department": "Data",
        "titles": ["ML Engineer", "Machine Learning Engineer", "Applied ML Engineer"],
        "salary_base": 120_000,
        "mission": [
            "models in production, from notebook to deployed endpoint",
            "the training and evaluation infrastructure behind our models",
            "the ML platform other teams build on",
        ],
        "responsibilities": [
            "Train, evaluate, and deploy PyTorch models behind production APIs",
            "Build the pipelines that move data from warehouse to features to model",
            "Own model monitoring: drift, latency, and fallback behavior",
            "Keep inference costs down without wrecking quality",
            "Version datasets and models so results are reproducible",
            "Write the tests that make model changes reviewable",
            "Run offline/backtest evaluation before any online experiment",
            "Partner with data scientists to productionize prototypes",
            "Automate retraining triggers and rollback paths",
            "Document model behavior for the team and for reviewers",
            "Track experiments so no result is a one-off",
            "On-call for the inference stack you build",
        ],
        "nice_to_have": [
            "Kubernetes and GPU scheduling",
            "LLM fine-tuning or serving experience",
            "Feature store experience",
            "Rust or Go for latency-critical paths",
            "Published research or OSS ML tooling",
        ],
        "career_ladder": ["Junior ML Engineer", "ML Engineer", "Senior ML Engineer"],
    },
    "DevOps Engineer": {
        "core": ["terraform", "docker", "kubernetes", "aws", "linux"],
        "department": "Infrastructure",
        "titles": ["DevOps Engineer", "Site Reliability Engineer", "Infrastructure Engineer"],
        "salary_base": 100_000,
        "mission": [
            "the platform every team deploys on",
            "infrastructure as code, from laptop to production",
            "an observable, boring, self-healing production estate",
        ],
        "responsibilities": [
            "Manage cloud infrastructure with Terraform; no console clicking",
            "Run and evolve Kubernetes clusters, including upgrades without downtime",
            "Build CI/CD pipelines that make deploys a non-event",
            "Own observability: metrics, dashboards, and actionable alerts",
            "Harden systems: patching, least-privilege IAM, network policy",
            "Be part of an on-call rotation and fix what pages you",
            "Capacity-plan and right-size spend; kill zombie resources",
            "Automate away the last manual runbook",
            "Chase down latency and error budgets with service owners",
            "Run game days and write the incident reviews after them",
            "Support developers with local-parity environments",
            "Keep secrets rotation and access reviews audit-clean",
        ],
        "nice_to_have": [
            "Multi-cloud experience (GCP/Azure)",
            "GitOps tooling (ArgoCD, Flux)",
            "Prometheus and Grafana at scale",
            "Compliance backgrounds (SOC2, ISO 27001)",
            "Rust or Go for tooling",
        ],
        "career_ladder": ["Junior DevOps Engineer", "DevOps Engineer", "Senior DevOps Engineer"],
    },
    "Data Engineer": {
        "core": ["python", "sql", "spark", "airflow", "kafka"],
        "department": "Data",
        "titles": ["Data Engineer", "Analytics Engineer", "Data Platform Engineer"],
        "salary_base": 100_000,
        "mission": [
            "the pipelines that move terabytes into the warehouse nightly",
            "the data platform behind every dashboard and model",
            "streaming and batch infrastructure teams can depend on",
        ],
        "responsibilities": [
            "Build and schedule batch pipelines in Airflow with sane retries",
            "Develop Spark jobs that finish before the SLA, not after",
            "Own Kafka topics: schemas, retention, and consumer health",
            "Model warehouse tables that analysts can actually join",
            "Make data quality failures loud: contracts, tests, and alerts",
            "Optimize pipelines that got slow and expensive",
            "Backfill carefully; never corrupt prod tables doing it",
            "Partner with analytics to deprecate zombie tables",
            "Keep lineage documented from source to dashboard",
            "Instrument pipelines with cost and duration dashboards",
            "Write the operational docs for what you build",
            "Evaluate build-vs-buy for every new data tool",
        ],
        "nice_to_have": [
            "dbt and modern ELT stacks",
            "Snowflake or BigQuery administration",
            "Streaming beyond Kafka (Pulsar, Kinesis)",
            "Data catalog tooling",
            "FinOps experience on data spend",
        ],
        "career_ladder": ["Junior Data Engineer", "Data Engineer", "Senior Data Engineer"],
    },
    "Product Manager": {
        "core": ["roadmap", "analytics", "stakeholders", "agile"],
        "department": "Product",
        "titles": ["Product Manager", "Technical Product Manager", "Product Owner"],
        "salary_base": 95_000,
        "mission": [
            "the product vision and the roadmap that delivers it",
            "the bridge between a cross-functional team and the market",
            "the prioritization that makes a small team feel big",
        ],
        "responsibilities": [
            "Own a product area end-to-end: discovery, delivery, iteration",
            "Talk to customers monthly; bring the team the receipts",
            "Write crisp specs that engineers don't need to translate",
            "Define and defend metrics; kill features that don't move them",
            "Run sprint ceremonies without becoming a ticket router",
            "Manage stakeholders upward: status, risks, and hard trade-offs",
            "Analyze usage data before proposing the next bet",
            "Coordinate launches with marketing and support",
            "Keep the roadmap honest: dates, dependencies, and cuts",
            "Say no to good ideas to protect the great ones",
            "Run retrospectives that actually change how the team works",
        ],
        "nice_to_have": [
            "Technical background (can read code, sketch APIs)",
            "SQL fluency",
            "Marketplace or fintech experience",
            "Prior founding or 0→1 experience",
            "Design sensibility",
        ],
        "career_ladder": ["Associate Product Manager", "Product Manager", "Senior Product Manager"],
    },
    "QA Engineer": {
        "core": ["pytest", "selenium", "ci", "api-testing"],
        "department": "Engineering",
        "titles": ["QA Engineer", "Test Automation Engineer", "SDT Engineer"],
        "salary_base": 70_000,
        "mission": [
            "the safety net that makes shipping fast possible",
            "test automation that catches bugs before customers do",
            "quality as a team habit, not a final gate",
        ],
        "responsibilities": [
            "Build and maintain automated test suites (API and UI)",
            "Write pytest suites that run in CI on every PR",
            "Own the regression checklist for every release",
            "Reproduce and triage bug reports; find the flaky ones early",
            "Champion quality in planning: testability is a requirement",
            "Run exploratory testing on features before they ship",
            "Track flaky tests to zero; quarantine with a reason",
            "Wire test results into deploy gates",
            "Pair with developers on test design, not just test count",
            "Keep the test data strategy sane and maintainable",
        ],
        "nice_to_have": [
            "Performance and load testing",
            "Playwright or Cypress",
            "Contract testing (Pact)",
            "Security testing basics",
            "Mobile testing",
        ],
        "career_ladder": ["Junior QA Engineer", "QA Engineer", "Senior QA Engineer"],
    },
}

# Cross-family skills make matching non-trivial (shared vs unique skills).
COMMON_SKILLS = ["git", "english", "communication", "code-review"]

COMPANIES: list[dict] = [
    {"name": "Nile Analytics", "industry": "Analytics & BI", "size": "51-200", "hq": "Cairo, Egypt",
     "blurb": "Turning messy bank data into decisions retail analysts actually use."},
    {"name": "Cairo Systems", "industry": "Enterprise Software", "size": "201-500", "hq": "Cairo, Egypt",
     "blurb": "Back-office software for telecom operators across MENA."},
    {"name": "Pyramid Labs", "industry": "Applied AI", "size": "11-50", "hq": "Berlin, Germany",
     "blurb": "A small lab shipping applied-ML products for industrial clients."},
    {"name": "Delta Data", "industry": "Data Infrastructure", "size": "201-500", "hq": "Amsterdam, NL",
     "blurb": "Pipelines and warehouses for data-heavy scale-ups."},
    {"name": "Oasis Cloud", "industry": "Cloud Services", "size": "501-1000", "hq": "Dubai, UAE",
     "blurb": "Managed cloud and DevOps services for the regional market."},
    {"name": "Sahara Tech", "industry": "Fintech", "size": "51-200", "hq": "London, UK",
     "blurb": "Payments infrastructure that clears in seconds, not days."},
    {"name": "Lotus AI", "industry": "Applied AI", "size": "11-50", "hq": "Remote",
     "blurb": "Research-flavored team productizing language models."},
    {"name": "Sphinx Soft", "industry": "IT Services", "size": "1000+", "hq": "Cairo, Egypt",
     "blurb": "Delivery partner for enterprise modernization programs."},
    {"name": "Amber Ops", "industry": "E-commerce", "size": "51-200", "hq": "Lisbon, Portugal",
     "blurb": "Operations software for online retailers that ship thousands of parcels a day."},
    {"name": "Delta Robotics", "industry": "Robotics", "size": "11-50", "hq": "Berlin, Germany",
     "blurb": "Autonomy stacks for warehouse robots."},
    {"name": "Meridian Health", "industry": "Health Tech", "size": "201-500", "hq": "Amsterdam, NL",
     "blurb": "Compliant patient-data platforms for European clinics."},
    {"name": "Blue Harbour Games", "industry": "Gaming", "size": "51-200", "hq": "Remote",
     "blurb": "A mid-size studio building multiplayer mobile games."},
    {"name": "Atlas Freight", "industry": "Logistics", "size": "501-1000", "hq": "Dubai, UAE",
     "blurb": "Tracking and pricing software for cross-border freight."},
    {"name": "Kite Financial", "industry": "Fintech", "size": "11-50", "hq": "Remote",
     "blurb": "A seed-stage team rebuilding personal-finance tooling."},
]

LOCATIONS = ["Cairo, Egypt", "Remote", "Remote", "Berlin, Germany", "London, UK",
             "Amsterdam, NL", "Dubai, UAE", "Remote", "Lisbon, Portugal", "Remote (Global)"]

CURRENCY_BY_LOCATION = {
    "Berlin, Germany": "EUR", "Amsterdam, NL": "EUR", "Lisbon, Portugal": "EUR",
    "London, UK": "GBP", "Cairo, Egypt": "USD", "Dubai, UAE": "USD",
    "Remote": "USD", "Remote (Global)": "USD",
}
CURRENCY_SYMBOL = {"USD": "$", "EUR": "€", "GBP": "£"}

SENIORITY = ["junior", "mid", "mid", "senior"]  # weighted
SENIORITY_BAND_YEARS = {"junior": (0.5, 2), "mid": (2, 5), "senior": (5, 8)}
SENIORITY_MULT = {"junior": 0.72, "mid": 1.0, "senior": 1.35}

EMPLOYMENT_TYPES: list[tuple[str, float]] = [
    ("full-time", 0.82), ("contract", 0.08), ("part-time", 0.05), ("internship", 0.05),
]

BENEFITS = [
    "Remote-first culture", "Annual learning budget", "Health insurance (family included)",
    "Stock options", "28 days paid vacation", "Home-office stipend", "4-day work week (trial)",
    "Mental health support", "Relocation support", "Paid conference travel",
    "Paid sabbatical after 4 years", "Team offsites twice a year",
]

REQ_TEMPLATES = [
    "Strong {skill} — you'll use it daily",
    "Production experience with {skill}",
    "You've shipped {skill} in a team setting before",
    "Deep {skill} knowledge — you'll be the go-to person",
    "Comfortable being hands-on with {skill}",
]
SOFT_REQUIREMENTS = [
    "Clear written communication — docs, RFCs, and reviews",
    "Comfortable with a strong code-review culture",
    "You explain your reasoning instead of your conclusions",
    "Pragmatic: ships the 80% solution with the right trade-offs",
    "Gives and takes feedback generously",
]

# -- candidate-side pools --
NAMES = [
    "A. Hassan", "M. Farouk", "N. Adel", "S. Kamel", "L. Ibrahim", "K. Mostafa",
    "H. Nosseir", "R. Selim", "T. Gouda", "Y. Zakaria", "D. Halim", "F. Ezzat",
    "O. Shenouda", "P. George", "J. Boulos", "M. Saad", "A. Lamei", "V. Riad",
    "S. Novak", "E. Wagner", "J. Okafor", "M. Chen", "R. Fernandes", "A. Kowalski",
    "T. Nakamura", "S. Devi", "K. O'Brien", "N. Yilmaz", "L. Petrova", "A. Haddad",
]
CITIES = ["Cairo, Egypt", "Berlin, Germany", "Amsterdam, NL", "London, UK", "Dubai, UAE",
          "Lisbon, Portugal", "Munich, Germany", "Paris, France", "Warsaw, Poland",
          "Istanbul, Türkiye", "Toronto, Canada", "Remote"]

INSTITUTIONS = [
    "Cairo University", "Ain Shams University", "German University in Cairo",
    "Alexandria University", "TU Munich", "TU Berlin", "University of Amsterdam",
    "University of Lisbon", "Université Paris-Saclay", "Warsaw University of Technology",
    "Boğaziçi University", "University of Toronto", "American University in Cairo",
    "Delft University of Technology",
]
FIELDS = {
    "Backend Engineer": "Computer Science", "Frontend Engineer": "Computer Science",
    "Data Scientist": "Statistics", "ML Engineer": "Computer Science",
    "DevOps Engineer": "Information Systems", "Data Engineer": "Information Systems",
    "Product Manager": "Business Informatics", "QA Engineer": "Computer Engineering",
}
LANGUAGES = ["Arabic", "German", "French", "Spanish", "Dutch", "Polish", "Turkish", "Portuguese"]

PROJECT_ADJ = ["Realtime", "Distributed", "Open-source", "Serverless", "Low-latency",
               "Privacy-first", "Autonomous", "Scalable", "Event-driven", "Incremental"]
PROJECT_DOMAIN = ["Fraud Detection", "Recommendation", "Log Aggregation", "E-commerce Search",
                  "Churn Prediction", "CI Pipeline", "Chatbot", "Invoice OCR", "Map Matching",
                  "Anomaly Detection", "Deployment Orchestration", "Resume Parsing",
                  "Price Monitoring", "A/B Testing Toolkit"]
PROJECT_TYPE = ["Pipeline", "Service", "Toolkit", "Dashboard", "Prototype", "CLI", "Library"]
PROJECT_OUTCOMES = [
    "cut processing time by {pct}%",
    "handles {n}k events per minute on a single node",
    "reduced manual review effort by {pct}%",
    "grew weekend hobby into {n}00 GitHub stars",
    "now processes {n}% of a real company's nightly volume",
    "p95 latency under {n}00 ms in practice",
]
PROJECT_ROLES = ["solo build", "tech lead", "core contributor", "maintainer", "co-author"]

SUMMARIES = {
    "Backend Engineer": [
        "Backend developer who likes boring, reliable systems. {years} years across fintech and e-commerce, happiest owning a service end-to-end and leaving the codebase cleaner than I found it.",
        "I build APIs and the pipelines behind them. {years} years in — mostly Python and Postgres — and I still write the design doc before the code.",
        "Platform-leaning backend engineer, {years} years in. I care about deploys being boring, alerts being actionable, and on-call being quiet.",
    ],
    "Frontend Engineer": [
        "Frontend engineer who sweats the details users feel: load time, a11y, and the empty states. {years} years shipping React apps used by non-technical people.",
        "I turn Figma files into fast, accessible interfaces. {years} years of TypeScript in production; I read the release notes of my dependencies.",
        "UI engineer, {years} years. Component libraries, design systems, and convincing stakeholders that accessibility is not a phase-two ticket.",
    ],
    "Data Scientist": [
        "Data scientist who believes most problems are measurement problems first. {years} years of experimentation, forecasting, and saying 'the effect is not significant' when it isn't.",
        "I translate messy product questions into analyses teams can act on. {years} years across analytics and light ML; strong SQL, honest caveats.",
        "Numbers person in a product world: {years} years of A/B testing, churn modeling, and dashboards product managers actually open.",
    ],
    "ML Engineer": [
        "ML engineer focused on the last mile: models in production with monitoring and rollback. {years} years taking PyTorch prototypes to endpoints that serve real traffic.",
        "I build the boring parts of ML — pipelines, evaluation, reproducibility — so the exciting parts work. {years} years, mostly on AWS.",
        "Applied ML engineer, {years} years. I read the data sheet before the model card, and I've rolled back more models than I've shipped.",
    ],
    "DevOps Engineer": [
        "Infrastructure engineer who automates the runbook out of existence. {years} years of Terraform, Kubernetes, and making on-call quieter every quarter.",
        "SRE-minded DevOps engineer, {years} years. If it happened twice, it's an alert; if it paged me, it gets a fix or a doc.",
        "I keep other people's deploys boring: {years} years running platforms for teams that ship daily.",
    ],
    "Data Engineer": [
        "Data engineer, {years} years. Airflow DAGs, Spark jobs, and the data-quality tests that catch the pipeline before the CEO catches the dashboard.",
        "I move data reliably and cheaply. {years} years building batch and streaming pipelines; I leave lineage documentation behind me.",
        "Analytics-platform engineer, {years} years: warehouses, models, contracts. My favorite metric is queries that don't time out.",
    ],
    "Product Manager": [
        "Product manager, {years} years. I write specs engineers don't have to translate and say no to good ideas so the great ones ship.",
        "PM who came up through analytics: {years} years, mostly 0→1 products. I bring receipts from customer calls, not opinions from conference talks.",
        "Technical product manager, {years} years. Comfortable reading code, sketching APIs, and defending a roadmap cut in front of stakeholders.",
    ],
    "QA Engineer": [
        "QA engineer who automates the checklist and keeps CI honest. {years} years; my flaky-test count is zero and I intend to keep it that way.",
        "I break software for a living so customers don't. {years} years across API and UI automation, plus the exploratory testing automation can't replace.",
        "Quality engineer, {years} years: pytest in CI, regression suites before releases, and quality pushed into planning, not after it.",
    ],
}


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _month_add(year: int, month: int, delta: int) -> tuple[int, int]:
    """Add (possibly negative) months to a (year, month) pair."""
    idx = year * 12 + (month - 1) + delta
    return idx // 12, idx % 12 + 1


def _to_ym(d: tuple[int, int]) -> str:
    return f"{d[0]:04d}-{d[1]:02d}"


def _pick_weighted(rng: random.Random, pairs: list[tuple[str, float]]) -> str:
    r = rng.random() * sum(w for _, w in pairs)
    upto = 0.0
    for val, w in pairs:
        upto += w
        if r <= upto:
            return val
    return pairs[-1][0]


def _gen_salary(rng: random.Random, family: dict, seniority: str, location: str,
                disclose: bool) -> SalaryRange | None:
    if not disclose:
        return None
    currency = CURRENCY_BY_LOCATION.get(location, "USD")
    # rough purchasing-power honesty: EUR/GBP nominal bands run lower than USD
    regional_mult = {"EUR": 0.82, "GBP": 0.88}.get(currency, 1.0)
    mid = family["salary_base"] * SENIORITY_MULT[seniority] * regional_mult
    mid *= rng.uniform(0.94, 1.06)
    mid = round(mid / 5000) * 5000
    lo = mid
    hi = round(mid * rng.uniform(1.12, 1.3) / 5000) * 5000
    return SalaryRange(currency=currency, min=lo, max=hi, period="year")


def _gen_job(rng: random.Random, i: int) -> JobRecord:
    role = rng.choice(list(ROLE_FAMILIES))
    fam = ROLE_FAMILIES[role]
    company = rng.choice(COMPANIES)
    core = fam["core"]
    n_core = rng.randint(2, len(core))
    skills = sorted(rng.sample(core, n_core) + rng.sample(COMMON_SKILLS, rng.randint(0, 2)))
    seniority = rng.choice(SENIORITY)
    location = rng.choice(LOCATIONS)
    remote = location.lower().startswith("remote") or rng.random() < 0.45
    title = rng.choice(fam["titles"])
    if rng.random() < 0.5:
        title = f"{seniority.capitalize()} {title}"

    employment_type = _pick_weighted(rng, EMPLOYMENT_TYPES)
    if employment_type == "internship" and seniority != "junior":
        employment_type = "full-time"  # internships only make sense for junior roles

    salary = _gen_salary(rng, fam, seniority, location, disclose=rng.random() < 0.8)

    # Template text only ever names *technical* skills — "comfortable being
    # hands-on with communication" reads wrong, so soft skills stay out of prose.
    tech_skills = [s for s in skills if s not in COMMON_SKILLS] or skills

    responsibilities = rng.sample(fam["responsibilities"], k=min(len(fam["responsibilities"]), rng.randint(4, 6)))
    nice_to_have = rng.sample(fam["nice_to_have"], k=min(len(fam["nice_to_have"]), rng.randint(1, 3)))
    benefits = rng.sample(BENEFITS, k=rng.randint(3, 5))

    lo, hi = SENIORITY_BAND_YEARS[seniority]
    band_years = round(rng.uniform(lo, hi))
    requirements = [f"{band_years}+ years of experience as a {role}"]
    for s in rng.sample(tech_skills, min(len(tech_skills), rng.randint(2, 4))):
        requirements.append(rng.choice(REQ_TEMPLATES).format(skill=s))
    requirements.append(rng.choice(SOFT_REQUIREMENTS))

    # Description: 3 paragraphs — company, team/mission, the role itself.
    mission = rng.choice(fam["mission"])
    description = (
        f"{company['blurb']} We're a {company['size']}-person team headquartered in "
        f"{company['hq']}, and we're growing the {fam['department'].lower()} team.\n\n"
        f"As {title} you'll join the group that owns {mission}. We work in short "
        f"cycles, review every change, and measure what we ship.\n\n"
        f"You'll work with {', '.join(tech_skills)} (and improve the parts you inherit). "
        f"Ownership, mentorship, and an on-call rotation are part of the deal."
    )

    posted = REFERENCE_DATE - timedelta(days=rng.randint(0, 45))
    deadline = posted + timedelta(days=30)

    return JobRecord(
        job_id=f"job-{i:04d}",
        title=title,
        company=company["name"],
        location=location,
        description=description,
        skills=skills,
        seniority=seniority,
        remote=remote,
        source="fixture",
        origin_url="",
        ingested_at=utcnow(),
        employment_type=employment_type,
        department=fam["department"],
        industry=company["industry"],
        company_size=company["size"],
        salary=salary,
        responsibilities=responsibilities,
        requirements=requirements,
        nice_to_have=nice_to_have,
        benefits=benefits,
        required_experience_years=float(band_years),
        posted_at=datetime(posted.year, posted.month, posted.day, tzinfo=UTC),
        application_deadline=datetime(deadline.year, deadline.month, deadline.day, tzinfo=UTC),
    )


def _gen_work_history(rng: random.Random, family: str, total_months: int) -> list[WorkExperience]:
    """Career stints walking back from REFERENCE_DATE; durations sum to
    `total_months`; titles progress along the family ladder."""
    fam = ROLE_FAMILIES[family]
    n_stints = max(1, min(4, round(total_months / 38) or 1))
    if rng.random() < 0.75:
        n_stints = max(1, n_stints + rng.choice([0, 0, 0, 1]))
    weights = [rng.uniform(0.7, 1.4) for _ in range(n_stints)]
    scale = total_months / sum(weights)
    durations = [max(4, round(w * scale)) for w in weights]
    # fix rounding drift on the oldest stint
    durations[-1] = max(4, durations[-1] + (total_months - sum(durations)))

    history: list[WorkExperience] = []
    cursor = (REFERENCE_DATE.year, REFERENCE_DATE.month)  # most recent end = present
    companies = rng.sample(COMPANIES, k=min(len(COMPANIES), n_stints + 2))
    for k in range(n_stints):
        dur = durations[k]
        end = None if k == 0 else _to_ym(cursor)  # first stint = current job
        if k > 0 and rng.random() < 0.3:  # realistic short gap between stints
            gap = rng.randint(1, 3)
            cursor = _month_add(*cursor, -gap)
        start = _month_add(*cursor, -dur)
        level = min(2, n_stints - 1 - k)  # most recent stint gets the highest title
        title = fam["career_ladder"][level] if rng.random() < 0.8 else rng.choice(fam["titles"])
        company = companies[k % len(companies)]["name"]
        city = rng.choice(CITIES)
        skills_used = rng.sample(fam["core"], min(len(fam["core"]), rng.randint(3, 5)))
        resp = rng.sample(fam["responsibilities"], k=min(len(fam["responsibilities"]), rng.randint(3, 4)))
        history.append(WorkExperience(
            company=company, title=title, location=city,
            start=_to_ym(start), end=end,
            responsibilities=resp, skills_used=skills_used,
        ))
        cursor = start
    return history


def _gen_projects(rng: random.Random, family: str, skills: list[str]) -> list[Project]:
    fam = ROLE_FAMILIES[family]
    n = rng.choices([0, 1, 2, 3], weights=[0.25, 0.4, 0.25, 0.1])[0]
    out: list[Project] = []
    for _ in range(n):
        name = f"{rng.choice(PROJECT_ADJ)} {rng.choice(PROJECT_DOMAIN)} {rng.choice(PROJECT_TYPE)}"
        pct = rng.choice([20, 30, 35, 40, 50, 60])
        scale = rng.choice([2, 3, 5, 8])
        outcome = rng.choice(PROJECT_OUTCOMES).format(pct=pct, n=scale)
        stack = rng.sample(fam["core"], min(len(fam["core"]), rng.randint(2, 4)))
        article = "an" if name[0].lower() in "aeiou" else "a"
        out.append(Project(
            name=name,
            description=(f"Side project: {article} {name.lower()} — {outcome}. "
                         f"Written to learn {', '.join(stack)} properly."),
            tech_stack=stack,
            role=rng.choice(PROJECT_ROLES),
            link=f"https://github.com/rolerank-demo/{name.lower().replace(' ', '-')}",
        ))
    return out


def _gen_education(rng: random.Random, family: str, total_years: float) -> list[Education]:
    deg = rng.choices(["BSc", "MSc", "PhD"], weights=[0.68, 0.27, 0.05])[0]
    extra = {"BSc": 4, "MSc": 6, "PhD": 9}[deg]
    grad = REFERENCE_DATE.year - round(total_years) - extra + rng.randint(-1, 1)
    return [Education(
        degree=deg,
        field=FIELDS[family],
        institution=rng.choice(INSTITUTIONS),
        graduation_year=max(1998, grad),
    )]


def _gen_candidate(rng: random.Random, i: int) -> CandidateProfile:
    # 60%: pick a home family (signal); 40%: mixed profile (harder matching).
    roles = list(ROLE_FAMILIES)
    if rng.random() < 0.6:
        role = rng.choice(roles)
        pool = ROLE_FAMILIES[role]["core"]
    else:
        role = rng.choice(roles)
        pool = [s for fam in ROLE_FAMILIES.values() for s in fam["core"]]
    core = sorted(rng.sample(pool, min(len(pool), rng.randint(3, 6))))

    experience_years = round(rng.uniform(0.4, 13.0), 1)
    total_months = round(experience_years * 12)
    work_history = _gen_work_history(rng, role, total_months)
    # keep the profile number consistent with the generated stints
    experience_years = round(sum(w.duration_months for w in work_history) / 12, 1)

    languages = ["English"] + rng.sample(LANGUAGES, rng.randint(0, 2))
    years_label = f"{experience_years:g}"
    summary = rng.choice(SUMMARIES[role]).format(years=years_label)

    return CandidateProfile(
        candidate_id=f"cand-{i:03d}",
        name=rng.choice(NAMES),
        title=work_history[0].title if work_history else role,  # current role
        skills=core + rng.sample(COMMON_SKILLS, rng.randint(0, 2)),
        experience_years=experience_years,
        preferred_locations=[rng.choice(LOCATIONS)],
        desired_roles=[role],
        remote_only=rng.random() < 0.2,
        summary=summary,
        location=work_history[0].location if work_history else rng.choice(CITIES),  # current city
        work_history=work_history,
        projects=_gen_projects(rng, role, core),
        education=_gen_education(rng, role, experience_years),
        languages=languages,
        employment_type_preference=_pick_weighted(rng, [("full-time", 0.85), ("contract", 0.15)]),
    )


def generate(out_dir: Path, seed: int = SEED, n_jobs: int = N_JOBS, n_cands: int = N_CANDS) -> dict:
    rng = random.Random(seed)

    jobs = [_gen_job(rng, i) for i in range(n_jobs)]
    cands = [_gen_candidate(rng, i) for i in range(n_cands)]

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
        "jobs_with_salary": sum(1 for j in jobs if j.salary),
        "avg_work_history_len": round(sum(len(c.work_history) for c in cands) / max(n_cands, 1), 2),
        "candidates_with_projects": sum(1 for c in cands if c.projects),
        "top_skills": skill_index.most_common(10),
    }
    print(json.dumps(stats, indent=2))
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/fixtures", type=Path)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    generate(args.out, seed=args.seed)
