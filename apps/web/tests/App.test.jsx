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
    { job_id: "job-0001", title: "Backend Engineer", company: "Acme", location: "Remote", skills: ["python", "sql"], remote: true, employment_type: "full-time", salary: "$95k–$110k / year", source: "fixture" },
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
    // order matters: "/api/jobs/<id>" must be matched before "/api/jobs"
    if (/\/api\/jobs\/[^/]+$/.test(url)) return Promise.resolve({ ok: true, json: () => Promise.resolve(JOB_DETAIL) });
    if (/\/api\/candidates\/[^/]+$/.test(url)) return Promise.resolve({ ok: true, json: () => Promise.resolve(CANDIDATE) });
    if (url.includes("/api/health")) return Promise.resolve({ ok: true, json: () => Promise.resolve(HEALTH) });
    if (url.includes("/api/jobs")) return Promise.resolve({ ok: true, json: () => Promise.resolve(JOBS) });
    if (url.includes("/api/recommend")) {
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
  await screen.findByText(/200 jobs · model fixture-baseline-v0/);
  return utils;
}

describe("App", () => {
  it("renders health stats in the header", async () => {
    await renderApp();
    expect(screen.getByRole("heading", { name: "Find jobs" })).toBeTruthy();
  });

  it("searches and lists jobs", async () => {
    await renderApp();
    const input = screen.getByLabelText("search query");
    fireEvent.change(input, { target: { value: "python" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    // results land inside the "Find jobs" panel's ul.jobs
    const list = await waitFor(() => {
      const ul = document.querySelector("ul.jobs");
      if (!ul) throw new Error("no jobs list yet");
      return ul;
    });
    expect(within(list).getByText("Backend Engineer")).toBeTruthy();
    expect(within(list).getByText(/Acme · Remote/)).toBeTruthy();
    expect(within(list).getByText(/\$95k–\$110k \/ year/)).toBeTruthy(); // salary visible
  });

  it("expands a search hit into the full posting", async () => {
    await renderApp();
    fireEvent.change(screen.getByLabelText("search query"), { target: { value: "python" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    const list = await waitFor(() => {
      const ul = document.querySelector("ul.jobs");
      if (!ul) throw new Error("no jobs list yet");
      return ul;
    });
    const summary = within(list).getAllByText("Backend Engineer")[0].closest("summary");
    fireEvent.click(summary);
    await waitFor(() => {
      expect(within(list).getByText(/Design and ship REST APIs/)).toBeTruthy();
    });
    expect(within(list).getByText(/3\+ years of experience as a Backend Engineer/)).toBeTruthy();
  });

  it("gets recommendations for an inline skills profile", async () => {
    await renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Recommend" }));
    // ranked cards render inside div.recs
    const recs = await waitFor(() => {
      const d = document.querySelector("div.recs");
      if (!d) throw new Error("no recs yet");
      return d;
    });
    expect(within(recs).getAllByText("Backend Engineer")).not.toHaveLength(0);
    expect(within(recs).getByText("0.912")).toBeTruthy();
    const h3 = document.querySelector("h3");
    expect(within(h3).getByText(/model fixture-baseline-v0/)).toBeTruthy();
  });

  it("shows the match explainer with feature rows and chips", async () => {
    await renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Recommend" }));
    await waitFor(() => document.querySelector("div.recs"));
    fireEvent.click(screen.getAllByRole("button", { name: "why this job?" })[0]);
    const dialog = await waitFor(() => {
      const d = document.querySelector('[role="dialog"]');
      if (!d) throw new Error("no dialog yet");
      return d;
    });
    expect(within(dialog).getByText(/Why Backend Engineer/)).toBeTruthy();
    expect(within(dialog).getByText("×0.55")).toBeTruthy();
    expect(within(dialog).getAllByText(/python/)).not.toHaveLength(0);
    expect(within(dialog).getByText("docker")).toBeTruthy();
    expect(within(dialog).getByText(/0.917/)).toBeTruthy();
  });

  it("renders candidate picker, uses it, and previews the candidate resume", async () => {
    await renderApp();
    const select = screen.getByLabelText("demo candidate");
    fireEvent.change(select, { target: { value: "cand-042" } });
    fireEvent.click(screen.getByRole("button", { name: "Use candidate" }));
    await waitFor(() => document.querySelector("div.recs"));
    expect(screen.getByText(/Top 2 for/)).toBeTruthy();
    // profile preview: summary + current stint + project from the expanded candidate API
    const preview = screen.getByTestId("candidate-profile");
    expect(within(preview).getByText(/ML engineer focused on the last mile/)).toBeTruthy();
    expect(within(preview).getByText(/Pyramid Labs/)).toBeTruthy();
    expect(within(preview).getByText(/Realtime Anomaly Detection Service/)).toBeTruthy();
  });
});
