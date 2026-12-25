import { render, screen, fireEvent } from "@testing-library/react";
import JobCard from "../src/components/JobCard.jsx";
import ExplainPanel from "../src/components/ExplainPanel.jsx";
import { describe, it, expect, vi } from "vitest";

const JOB = { job_id: "job-0001", title: "Backend Engineer", company: "Acme", location: "Remote", skills: ["python", "sql", "docker"], remote: true, score: 0.87 };

describe("JobCard", () => {
  it("renders rank, title, score, skill chips and why button", () => {
    const onExplain = vi.fn();
    render(<JobCard rank={3} job={JOB} onExplain={onExplain} />);
    expect(screen.getByText("#3")).toBeTruthy();
    expect(screen.getByText("Backend Engineer")).toBeTruthy();
    expect(screen.getByText("0.870")).toBeTruthy();
    expect(screen.getByText("python")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "why this job?" }));
    expect(onExplain).toHaveBeenCalledTimes(1);
  });

  it("renders salary, employment type, and live-source badge when present", () => {
    const live = {
      ...JOB,
      employment_type: "full-time",
      salary: "$95k–$110k / year",
      source: "remotive",
    };
    render(<JobCard rank={1} job={live} onExplain={vi.fn()} />);
    expect(screen.getByText(/Acme · Remote · remote · full-time/)).toBeTruthy();
    expect(screen.getByText(/\$95k–\$110k \/ year/)).toBeTruthy();
    expect(screen.getByText(/via remotive/)).toBeTruthy();
  });

  it("hides salary line when not disclosed and omits fixture source badge", () => {
    const plain = { ...JOB, employment_type: "", salary: "Salary not disclosed", source: "fixture" };
    render(<JobCard rank={2} job={plain} onExplain={vi.fn()} />);
    expect(screen.getByText(/Acme · Remote · remote$/)).toBeTruthy();
    expect(screen.queryByText(/via fixture/)).toBeNull();
  });
});

const EXPLAIN = {
  job_id: "job-0001", job_title: "Backend Engineer",
  skill_overlap_ratio: 0.6667, title_match: 1, seniority_fit: 1, remote_fit: 1, total: 0.9167,
  matched_skills: ["python", "sql"], missing_skills: ["docker"],
};

describe("ExplainPanel", () => {
  it("renders four feature rows, weights, total, chips, and close button", () => {
    const onClose = vi.fn();
    render(<ExplainPanel data={EXPLAIN} onClose={onClose} />);
    for (const label of ["Skills", "Role title", "Seniority", "Remote fit"]) {
      expect(screen.getByText(label)).toBeTruthy();
    }
    expect(screen.getByText("×0.55")).toBeTruthy();
    expect(screen.getByText("×0.25")).toBeTruthy();
    expect(screen.getByText(/0.917/)).toBeTruthy();
    expect(screen.getByText("docker")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "close" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
