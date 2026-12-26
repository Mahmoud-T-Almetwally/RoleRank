import { render, screen, fireEvent, within, waitFor } from "@testing-library/react";
import App from "../src/App.jsx";
import { describe, it, expect, vi, beforeEach } from "vitest";

const HEALTH = {
  status: "ok",
  env: "fixture-mode",
  counts: { jobs: 200, candidates: 100, relevance_pairs: 4353, live_jobs: 0 },
  model_version: "fixture-baseline-v0",
};
const JOBS = {
  count: 2,
  jobs: [
    { job_id: "job-0001", title: "Backend Engineer", company: "Acme", location: "Remote", skills: ["python", "sql"], remote: true, seniority: "mid", employment_type: "full-time", salary: "$95k–$110k / year", source: "fixture" },
    { job_id: "job-0002", title: "Data Scientist", company: "Nile", location: "Cairo", skills: ["ml"], remote: false, employment_type: "full-time", salary: "", source: "fixture" },
  ],
};
const JOB_DETAIL = {
  job_id: "job-0001", title: "Backend Engineer", company: "Acme", location: "Remote",
  description: "Acme builds back-office software. You will ship Python services.",
  skills: ["python", "sql"], seniority: "mid", remote: true, source: "fixture",
  employment_type: "full-time", department: "Engineering", industry: "Enterprise Software",
  salary: { currency: "USD", min: 95000, max: 110000, period: "year", raw: "" },
  responsibilities: ["Design and ship REST APIs", "Own services end-to-end"],
  requirements: ["3+ years of experience as a Backend Engineer", "Strong python"],
  nice_to_have: ["Kubernetes in production"], benefits: ["Remote-first culture"],
  required_experience_years: 3, posted_at: "2026-11-20T00:00:00+00:00", origin_url: "",
};
const RECS = {
  candidate_id: "adhoc-000",
  model_version: "fixture-baseline-v0",
  ranked: [
    { job_id: "job-0001", score: 0.9123, title: "Backend Engineer", company: "Acme", location: "Remote", skills: ["python", "sql"], remote: true, employment_type: "full-time", salary: "$95k–$110k / year", source: "fixture" },
    { job_id: "job-0002", score: 0.41, title: "Data Scientist", company: "Nile", location: "Cairo", skills: ["ml"], remote: false, employment_type: "full-time", salary: "", source: "fixture" },
  ],
};
const CAND_LIST = {
  count: 2,
  candidates: [
    { candidate_id: "cand-042", name: "N. Adel", title: "ML Engineer", skills: ["python", "pytorch"], experience_years: 6.2, location: "Berlin, Germany", remote_only: false, desired_roles: ["ML Engineer"], summary: "ML engineer focused on the last mile." },
    { candidate_id: "cand-043", name: "S. Refaat", title: "Data Engineer", skills: ["sql", "airflow"], experience_years: 4, location: "Cairo, Egypt", remote_only: true, desired_roles: ["Data Engineer"], summary: "Pipelines person." },
  ],
};
const CANDIDATE = {
  candidate_id: "cand-042", name: "N. Adel", title: "ML Engineer",
  skills: ["python", "pytorch"], experience_years: 6.2, remote_only: false,
  summary: "ML engineer focused on the last mile.",
  location: "Berlin, Germany", desired_roles: ["ML Engineer"],
  languages: ["English", "German"], employment_type_preference: "full-time",
  work_history: [
    { company: "Pyramid Labs", title: "ML Engineer", location: "Berlin, Germany",
      start: "2023-06", end: "Present", duration: "3 yrs 6 mos",
      responsibilities: ["Train and deploy PyTorch models"], skills_used: ["pytorch"] },
    { company: "Delta Data", title: "Data Scientist", location: "Amsterdam, NL",
      start: "2019-09", end: "2023-05", duration: "3 yrs 8 mos",
      responsibilities: ["Design A/B tests"], skills_used: ["statistics"] },
  ],
  projects: [{ name: "Realtime Anomaly Detection Service", description: "Side project.",
               tech_stack: ["python", "docker"], role: "solo build", link: "" }],
  education: [{ degree: "MSc", field: "Computer Science", institution: "TU Munich", graduation_year: 2018 }],
};
const EXPLAIN = {
  job_id: "job-0001", candidate_id: "adhoc-000", job_title: "Backend Engineer",
  skill_overlap: 2, skill_overlap_ratio: 0.6667, title_match: 1.0, seniority_fit: 1.0,
  remote_fit: 1.0, total: 0.9167, matched_skills: ["python", "sql"], missing_skills: ["docker"],
  weights: { skill: 0.55, title: 0.25, seniority: 0.1, remote: 0.1 },
};

function mockFetch() {
  return vi.fn((url, opts) => {
    // order matters: "/api/jobs/<id>" and "/api/candidates/<id>" before list endpoints
    if (/\/api\/jobs\/[^/?]+$/.test(url)) return Promise.resolve({ ok: true, json: () => Promise.resolve(JOB_DETAIL) });
    if (/\/api\/candidates\/[^/?]+$/.test(url)) return Promise.resolve({ ok: true, json: () => Promise.resolve(CANDIDATE) });
    if (url.includes("/api/health")) return Promise.resolve({ ok: true, json: () => Promise.resolve(HEALTH) });
    if (url.includes("/api/candidates")) return Promise.resolve({ ok: true, json: () => Promise.resolve(CAND_LIST) });
    if (url.includes("/api/jobs")) return Promise.resolve({ ok: true, json: () => Promise.resolve(JOBS) });
    if (url.includes("/api/recommend")) {
      const body = JSON.parse(opts.body);
      if (body.profile?.work_history) return Promise.resolve({ ok: true, json: () => Promise.resolve({ ...RECS, candidate_id: body.profile.candidate_id }) });
      return Promise.resolve({ ok: true, json: () => Promise.resolve(RECS) });
    }
    if (url.includes("/api/explain")) return Promise.resolve({ ok: true, json: () => Promise.resolve(EXPLAIN) });
    return Promise.reject(new Error("unexpected url " + url));
  });
}

beforeEach(() => {
  global.fetch = mockFetch();
});

async function renderApp() {
  const utils = render(<App />);
  // model version lands in the health pill once /api/health resolves
  await screen.findByText("fixture-baseline-v0");
  return utils;
}

async function waitRecs() {
  return waitFor(() => {
    const d = document.querySelector("div.recs");
    if (!d) throw new Error("no recs yet");
    return d;
  });
}

describe("App shell", () => {
  it("renders header brand, tabs, and health stats", async () => {
    await renderApp();
    expect(screen.getByText("RoleRank")).toBeTruthy();
    expect(screen.getByRole("tab", { name: /Jobs/ })).toBeTruthy();
    expect(screen.getByRole("tab", { name: /Candidates/ })).toBeTruthy();
    expect(screen.getByText("fixture-baseline-v0")).toBeTruthy(); // model version in health pill
    expect(screen.getByRole("heading", { name: /Find jobs/i })).toBeTruthy();
  });

  it("searches and lists jobs with salary visible", async () => {
    await renderApp();
    fireEvent.change(screen.getByLabelText("search query"), { target: { value: "python" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    const list = await waitFor(() => {
      const ul = document.querySelector("ul.jobs");
      if (!ul) throw new Error("no jobs list yet");
      return ul;
    });
    expect(within(list).getByText("Backend Engineer")).toBeTruthy();
    expect(within(list).getByText("Acme")).toBeTruthy();
    expect(within(list).getByText(/\$95k–\$110k \/ year/)).toBeTruthy(); // salary visible
    expect(within(list).getByText("remote")).toBeTruthy(); // remote badge
  });

  it("expands a search hit into the full posting", async () => {
    await renderApp();
    fireEvent.change(screen.getByLabelText("search query"), { target: { value: "python" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => {
      if (!document.querySelector("ul.jobs")) throw new Error("no jobs list yet");
    });
    const head = document.querySelector(".job-item-head");
    fireEvent.click(head);
    await waitFor(() => {
      expect(screen.getByText(/Design and ship REST APIs/)).toBeTruthy();
    });
    expect(screen.getByText(/3\+ years of experience as a Backend Engineer/)).toBeTruthy();
    expect(screen.getByText(/Remote-first culture/)).toBeTruthy(); // benefits shown
  });

  it("gets recommendations for the quick inline skills profile", async () => {
    await renderApp();
    fireEvent.change(screen.getByLabelText("your skills"), { target: { value: "python, sql, docker" } });
    fireEvent.click(screen.getByRole("button", { name: "Recommend" }));
    const recs = await waitRecs();
    expect(within(recs).getAllByText("Backend Engineer")).not.toHaveLength(0);
    expect(within(recs).getByText("0.912")).toBeTruthy();
    expect(screen.getByText(/Top 2 matches/)).toBeTruthy();
    expect(screen.getAllByText("fixture-baseline-v0").length).toBeGreaterThan(1); // health pill + model chip
  });

  it("shows the match explainer with feature rows and chips", async () => {
    await renderApp();
    fireEvent.change(screen.getByLabelText("your skills"), { target: { value: "python, sql, docker" } });
    fireEvent.click(screen.getByRole("button", { name: "Recommend" }));
    await waitRecs();
    fireEvent.click(screen.getAllByRole("button", { name: /why this job\?/ })[0]);
    const dialog = await waitFor(() => {
      const d = document.querySelector('[role="dialog"]');
      if (!d) throw new Error("no dialog yet");
      return d;
    });
    expect(within(dialog).getByText(/Why Backend Engineer/)).toBeTruthy();
    expect(within(dialog).getByText("×0.55")).toBeTruthy();
    expect(within(dialog).getAllByText(/python/)).not.toHaveLength(0);
    expect(within(dialog).getByText("docker")).toBeTruthy();
    expect(within(dialog).getByText(/0\.917/)).toBeTruthy();
  });
});

describe("Candidate Studio", () => {
  async function openStudio() {
    fireEvent.click(screen.getByRole("tab", { name: /Candidates/ }));
    return waitFor(() => {
      const cards = document.querySelectorAll(".cand-card");
      if (cards.length < 2) throw new Error("candidate cards not loaded yet");
      return cards;
    });
  }

  it("lists candidates, opens a resume, and ranks jobs for it", async () => {
    await renderApp();
    const cards = await openStudio();
    expect(screen.getByText("N. Adel")).toBeTruthy();
    fireEvent.click(cards[0]); // open the resume
    const preview = await waitFor(() => {
      const t = document.querySelector('[data-testid="candidate-profile"]');
      if (!t) throw new Error("no resume yet");
      return t;
    });
    expect(within(preview).getByText(/ML engineer focused on the last mile/)).toBeTruthy();
    expect(within(preview).getByText("Pyramid Labs")).toBeTruthy();       // work history timeline
    expect(within(preview).getByText("Realtime Anomaly Detection Service")).toBeTruthy(); // projects
    expect(within(preview).getByText(/TU Munich/)).toBeTruthy();          // education
    // rank jobs for this stored candidate
    fireEvent.click(within(preview).getByRole("button", { name: /rank jobs for this profile/ }));
    await waitRecs();
    expect(screen.getByText(/Top 2 matches/)).toBeTruthy();
  });

  it("customizes a stored candidate and ranks the edited profile inline", async () => {
    await renderApp();
    const cards = await openStudio();
    fireEvent.click(cards[0]);
    const preview = await waitFor(() => {
      const t = document.querySelector('[data-testid="candidate-profile"]');
      if (!t) throw new Error("no resume yet");
      return t;
    });
    fireEvent.click(within(preview).getByRole("button", { name: /customize/ }));
    const form = await waitFor(() => {
      const t = document.querySelector('[data-testid="profile-form"]');
      if (!t) throw new Error("no form yet");
      return t;
    });
    expect(within(form).getAllByText(/^Skills$/).length).toBeGreaterThan(0); // main Skills field
    // edit the name field, then submit the full inline profile
    fireEvent.change(within(form).getByLabelText(/^name$/i), { target: { value: "N. Adel (tuned)" } });
    fireEvent.click(within(form).getByRole("button", { name: /rank customized profile/ }));
    await waitRecs();
    expect(screen.getByText(/Top 2 matches/)).toBeTruthy();
    // the posted profile was the full inline contract (mock echoes candidate_id back)
    const calls = global.fetch.mock.calls.filter((c) => c[0].includes("/api/recommend"));
    const body = JSON.parse(calls[calls.length - 1][1].body);
    expect(body.profile).toBeTruthy();
    expect(body.profile.work_history.length).toBeGreaterThan(0);
    expect(body.profile.name).toBe("N. Adel (tuned)");
  });

  it("creates a candidate from scratch and ranks it", async () => {
    await renderApp();
    const cards = await openStudio();
    fireEvent.click(screen.getByRole("button", { name: /create from scratch/i }));
    const form = await waitFor(() => {
      const t = document.querySelector('[data-testid="profile-form"]');
      if (!t) throw new Error("no form yet");
      return t;
    });
    expect(within(form).getByText(/Create a candidate from scratch/)).toBeTruthy();
    // fill minimum fields
    fireEvent.change(within(form).getByLabelText(/^name$/i), { target: { value: "From Scratch" } });
    fireEvent.change(within(form).getByLabelText(/current title/i), { target: { value: "Platform Engineer" } });
    fireEvent.change(within(form).getByLabelText(/years of experience/i), { target: { value: "5" } });
    // add a skill via the chips input (the actual <input> inside the group)
    const skillsInput = form.querySelector(".field .chips-input input");
    fireEvent.change(skillsInput, { target: { value: "kubernetes" } });
    fireEvent.keyDown(skillsInput, { key: "Enter" });
    // submit
    fireEvent.click(within(form).getByRole("button", { name: /rank this profile/ }));
    await waitRecs();
    expect(screen.getByText(/Top 2 matches/)).toBeTruthy();
    const calls = global.fetch.mock.calls.filter((c) => c[0].includes("/api/recommend"));
    const body = JSON.parse(calls[calls.length - 1][1].body);
    expect(body.profile.skills).toEqual(["kubernetes"]);
    expect(body.profile.title).toBe("Platform Engineer");
  });
});
