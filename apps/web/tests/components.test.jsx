import { render, screen, fireEvent } from "@testing-library/react";
import JobCard from "../src/components/JobCard.jsx";
import ExplainPanel from "../src/components/ExplainPanel.jsx";
import { describe, it, expect, vi } from "vitest";

const JOB = { job_id: "job-0001", title: "Backend Engineer", company: "Acme", location: "Remote", skills: ["python", "sql", "docker"], remote: true, score: 0.87 };

describe("JobCard", () => {
  it("renders rank, title, score, skill chips and why button", () => {
    const onExplain = vi.fn();
    render(<JobCard rank={3} job={JOB} onExplain={onExplain} />);
    expect(screen.getByText("3")).toBeTruthy(); // rank badge
    expect(screen.getByText("Backend Engineer")).toBeTruthy();
    expect(screen.getByText("0.870")).toBeTruthy(); // score chip
    expect(screen.getByText("python")).toBeTruthy();
    expect(screen.getByText("remote")).toBeTruthy(); // remote badge
    fireEvent.click(screen.getByRole("button", { name: /why this job\?/ }));
    expect(onExplain).toHaveBeenCalledTimes(1);
  });

  it("renders salary, employment type, and live-source badge when present", () => {
    const live = {
      ...JOB,
      seniority: "senior",
      employment_type: "full-time",
      salary: "$95k–$110k / year",
      source: "remotive",
    };
    render(<JobCard rank={1} job={live} onExplain={vi.fn()} />);
    expect(screen.getByText(/\$95k–\$110k \/ year/)).toBeTruthy();
    expect(screen.getByText("full-time")).toBeTruthy();
    expect(screen.getByText("Remotive")).toBeTruthy();
    expect(screen.getByText("senior")).toBeTruthy();
  });

  it("hides salary line when not disclosed and omits fixture source badge", () => {
    const plain = { ...JOB, employment_type: "", salary: "Salary not disclosed", source: "fixture" };
    render(<JobCard rank={2} job={plain} onExplain={vi.fn()} />);
    expect(screen.queryByText(/via fixture/)).toBeNull();
    expect(screen.queryByText(/not disclosed/)).toBeNull();
    expect(screen.getByText("Acme")).toBeTruthy(); // company still visible
  });

  it("draws a match meter sized from the score", () => {
    const { container } = render(<JobCard rank={1} job={JOB} onExplain={vi.fn()} />);
    const meter = container.querySelector(".match-meter i");
    expect(meter).toBeTruthy();
    expect(meter.style.width).toBe("87%");
  });
});

const EXPLAIN = {
  job_id: "job-0001", job_title: "Backend Engineer",
  skill_overlap_ratio: 0.6667, title_match: 1, seniority_fit: 1, remote_fit: 1, total: 0.9167,
  matched_skills: ["python", "sql"], missing_skills: ["docker"],
};

describe("ExplainPanel (v0 fallback contract)", () => {
  it("renders four feature rows, weights, total, chips, and close button", () => {
    const onClose = vi.fn();
    render(<ExplainPanel data={EXPLAIN} onClose={onClose} />);
    for (const label of ["Skills", "Role title", "Seniority", "Remote fit"]) {
      expect(screen.getByText(label)).toBeTruthy();
    }
    expect(screen.getByText("×0.55")).toBeTruthy();
    expect(screen.getByText("×0.25")).toBeTruthy();
    expect(screen.getByText(/0\.917/)).toBeTruthy();
    expect(screen.getByText("docker")).toBeTruthy();
    expect(screen.getByText(/Why Backend Engineer/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "close" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

const EXPLAIN_TWO_STAGE = {
  pipeline: "two-stage",
  job_id: "job-0001", job_title: "Backend Engineer",
  retrieval_score: 0.312, ltr_score: 1.9824, total: 1.9824,
  skill_overlap: 3, skill_overlap_ratio: 0.5, title_match: 1, seniority_fit: 1, remote_fit: 1,
  attributions: { skill_overlap_ratio: 0.31, title_match_recent_role: 0.22, remote_fit: -0.07 },
  matched_skills: ["python", "sql"], missing_skills: ["docker"],
};

describe("ExplainPanel (two-stage contract)", () => {
  it("renders stage chips, drivers, and the LTR total", () => {
    render(<ExplainPanel data={EXPLAIN_TWO_STAGE} onClose={vi.fn()} />);
    expect(screen.getAllByText(/retrieval/i).length).toBeGreaterThan(0); // stage chip + note
    expect(screen.getByText(/What moved the score/)).toBeTruthy();
    expect(screen.getAllByText(/Skill ratio|Recent role title|Remote fit/).length).toBeGreaterThan(0);
    expect(screen.getByText(/1\.982/)).toBeTruthy();
    expect(screen.getByText("docker")).toBeTruthy();
  });
});
