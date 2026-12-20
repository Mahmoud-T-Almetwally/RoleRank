import React from "react";

export default function JobCard({ rank, job, onExplain }) {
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
