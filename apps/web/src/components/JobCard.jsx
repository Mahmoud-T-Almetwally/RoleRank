import React from "react";
import { Icon, salaryLabel, sourceBadge } from "../lib/ui.jsx";

/** One ranked job: rank badge, title/company, salary, skills, match meter,
 *  and the explain trigger. Score is normalized to 0–1 for the meter. */
export default function JobCard({ rank, job, onExplain, expanded }) {
  const money = salaryLabel(job.salary);
  const src = sourceBadge(job.source);
  const score = typeof job.score === "number" ? job.score : 0;
  const meterPct = Math.max(2, Math.min(100, Math.round(score * 100)));
  return (
    <div className="job-card">
      <div className="rank-badge" title={`rank ${rank}`}>{rank}</div>
      <div className="job-card-body">
        <div className="job-card-top">
          <div style={{ minWidth: 0 }}>
            <div className="job-card-title">{job.title}</div>
            <div className="job-card-company">{job.company}</div>
          </div>
          <span className="score-chip" title="relevance score">{score.toFixed(3)}</span>
        </div>
        <div className="job-card-meta">
          {job.remote && <span className="badge remote">remote</span>}
          {job.seniority && job.seniority !== "mid" && <span className="badge seniority">{job.seniority}</span>}
          <span className="muted" style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
            <Icon name="pin" size={13} style={{ opacity: 0.7 }} />{job.location}
          </span>
          {money && (
            <span style={{ display: "inline-flex", alignItems: "center", gap: 4, color: "var(--accent)" }}>
              <Icon name="banknote" size={13} />{money}
            </span>
          )}
          {job.employment_type && <span className="chip">{job.employment_type}</span>}
          {src && <span className="badge live">{src}</span>}
        </div>
        {(job.skills || []).length > 0 && (
          <div className="chips" style={{ marginTop: "0.45rem" }}>
            {job.skills.slice(0, 8).map((s) => <span key={s} className="chip">{s}</span>)}
          </div>
        )}
        <div className="match-meter" title={`match ${Math.round(score * 100)}%`}>
          <i style={{ width: `${meterPct}%` }} />
        </div>
        <div className="job-card-foot">
          <button className="btn small ghost" onClick={onExplain}>
            <Icon name="spark" size={13} />
            {expanded ? "hide explanation" : "why this job?"}
          </button>
        </div>
      </div>
    </div>
  );
}
