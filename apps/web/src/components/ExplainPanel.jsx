import React from "react";

const FEATURES = [
  ["skill_overlap_ratio", "Skills"],
  ["title_match", "Role title"],
  ["seniority_fit", "Seniority"],
  ["remote_fit", "Remote fit"],
];
const WEIGHTS = { skill_overlap_ratio: 0.55, title_match: 0.25, seniority_fit: 0.1, remote_fit: 0.1 };

export default function ExplainPanel({ data, onClose }) {
  const total = data.total ?? 0;
  return (
    <div className="explain" role="dialog" aria-label="match explanation">
      <div className="explain-head">
        <h3>Why {data.job_title || data.job_id}?</h3>
        <button onClick={onClose} aria-label="close">✕</button>
      </div>
      <ul className="features">
        {FEATURES.map(([key, label]) => (
          <li key={key}>
            <span>{label}</span>
            <span className="bar">
              <span className="fill" style={{ width: `${(data[key] * 100).toFixed(1)}%` }} />
            </span>
            <span className="val">{data[key].toFixed(3)}</span>
            <span className="muted w">×{WEIGHTS[key]}</span>
          </li>
        ))}
      </ul>
      <div className="total">
        <span>total</span><b>{total.toFixed(3)}</b>
      </div>
      <div className="skills-list">
        <div><b>Matched:</b> {(data.matched_skills || []).map((s) => <span key={s} className="chip ok">{s}</span>)}</div>
        <div><b>Missing:</b> {(data.missing_skills || []).map((s) => <span key={s} className="chip miss">{s}</span>)}</div>
      </div>
      <p className="muted note">
        Deterministic v0 ranker: weighted feature sum. A trained model replaces the score
        source, not this contract (docs/ARCHITECTURE.md).
      </p>
    </div>
  );
}
