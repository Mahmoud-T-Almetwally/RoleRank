import { render, screen, fireEvent, within, waitFor } from "@testing-library/react";
import App from "../src/App.jsx";
import { describe, it, expect, vi, beforeEach } from "vitest";

const HEALTH = {
  status: "ok",
  env: "fixture-mode",
  counts: { jobs: 200, candidates: 100, relevance_pairs: 3613 },
  model_version: "fixture-baseline-v0",
};
const JOBS = {
  count: 2,
  jobs: [
    { job_id: "job-0001", title: "Backend Engineer", company: "Acme", location: "Remote", skills: ["python", "sql"], remote: true },
    { job_id: "job-0002", title: "Data Scientist", company: "Nile", location: "Cairo", skills: ["ml"], remote: false },
  ],
};
const RECS = {
  candidate_id: "adhoc-000",
  model_version: "fixture-baseline-v0",
  ranked: [
    { job_id: "job-0001", score: 0.9123, title: "Backend Engineer", company: "Acme", location: "Remote", skills: ["python", "sql"], remote: true },
    { job_id: "job-0002", score: 0.41, title: "Data Scientist", company: "Nile", location: "Cairo", skills: ["ml"], remote: false },
  ],
};
const EXPLAIN = {
  job_id: "job-0001", candidate_id: "adhoc-000", job_title: "Backend Engineer",
  skill_overlap: 2, skill_overlap_ratio: 0.6667, title_match: 1.0, seniority_fit: 1.0,
  remote_fit: 1.0, total: 0.9167, matched_skills: ["python", "sql"], missing_skills: ["docker"],
  weights: { skill: 0.55, title: 0.25, seniority: 0.1, remote: 0.1 },
};

function mockFetch() {
  return vi.fn((url, opts) => {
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

  it("renders candidate picker and uses it", async () => {
    await renderApp();
    const select = screen.getByLabelText("demo candidate");
    fireEvent.change(select, { target: { value: "cand-042" } });
    fireEvent.click(screen.getByRole("button", { name: "Use candidate" }));
    await waitFor(() => document.querySelector("div.recs"));
    expect(screen.getByText(/Top 2 for/)).toBeTruthy();
  });
});
