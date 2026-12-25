import React from "react";

export default function JobCard({ rank, job, onExplain }) {
  const money = job.salary && !job.salary.includes("not disclosed") ? job.salary : "";
  const meta = [
    job.employment_type,
    money,
    job.source && job.source !== "fixture" ? `via ${job.source}` : "",
  ].filter(Boolean).join(" · ");
  return (
    <div className="job-card">
      <div className="rank">#{rank}</div>
      <div className="body">
        <div className="title-line">
          <b>{job.title}</b>
          <span className="score" title="relevance score">{job.score.toFixed(3)}</span>
        </div>
        <div className="muted">
          {job.company} · {job.location}{job.remote ? " · remote" : ""}
          {meta ? ` · ${meta}` : ""}
        </div>
        <div className="skills">
          {(job.skills || []).slice(0, 8).map((s) => (
            <span key={s} className="chip">{s}</span>
          ))}
        </div>
      </div>
      <button className="why" onClick={onExplain}>why this job?</button>
    </div>
  );
}
