import React from "react";
import { Icon } from "../lib/ui.jsx";

/** v0 fallback: the four weighted features (rule-based ranker). */
const FEATURES = [
  ["skill_overlap_ratio", "Skills"],
  ["title_match", "Role title"],
  ["seniority_fit", "Seniority"],
  ["remote_fit", "Remote fit"],
];
const WEIGHTS = { skill_overlap_ratio: 0.55, title_match: 0.25, seniority_fit: 0.1, remote_fit: 0.1 };

const FEATURE_LABELS = {
  skill_overlap: "Skill overlap",
  skill_overlap_ratio: "Skill ratio",
  skill_coverage_of_candidate: "Resume coverage",
  title_match: "Title match",
  title_match_history: "Title history",
  title_match_recent_role: "Recent role title",
  resp_overlap: "Resp. overlap",
  resp_overlap_ratio: "Resp. ratio",
  seniority_fit: "Seniority fit",
  seniority_in_band: "Seniority in band",
  experience_gap_years: "Experience gap",
  experience_over_required: "Exp. over required",
  remote_fit: "Remote fit",
  location_fit: "Location fit",
  same_metro: "Same metro",
  employment_type_fit: "Employment type",
  project_stack_overlap: "Project stack",
  has_projects: "Has projects",
  recent_skill_use: "Recent skill use",
  retrieval_score: "Retrieval cosine",
};

function fmt(v) {
  if (typeof v !== "number" || !isFinite(v)) return "—";
  return Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(2);
}

/** Feature-level score breakdown. Renders the rich two-stage breakdown when
 *  `pipeline === "two-stage"` (LTR attributions) and the v0 four-feature
 *  weighted view otherwise — one contract, both server modes. */
export default function ExplainPanel({ data, onClose }) {
  const total = data.total ?? 0;
  const twoStage = data.pipeline === "two-stage" && data.attributions;
  const attribs = twoStage
    ? Object.entries(data.attributions)
        .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
        .slice(0, 6)
    : [];
  const maxAbs = Math.max(1e-6, ...attribs.map(([, a]) => Math.abs(a)));

  return (
    <div className="explain" role="dialog" aria-label="match explanation">
      <div className="explain-head">
        <Icon name="spark" size={17} style={{ color: "var(--accent)" }} />
        <h3>Why {data.job_title || data.job_id}?</h3>
        <span className="spacer" />
        <button className="icon-btn" onClick={onClose} aria-label="close" title="close">
          <Icon name="close" size={13} />
        </button>
      </div>

      {twoStage && (
        <div className="stage-chips">
          <span className="stage-chip"><small>retrieval</small><b>{fmt(data.retrieval_score)}</b></span>
          <span className="stage-chip"><small>ltr</small><b>{fmt(data.ltr_score)}</b></span>
        </div>
      )}

      {twoStage ? (
        <ul className="features">
          <li key="skill_overlap_ratio">
            <span className="label">Skills</span>
            <span className="bar"><span className="fill" style={{ width: `${(data.skill_overlap_ratio * 100).toFixed(1)}%` }} /></span>
            <span className="val">{fmt(data.skill_overlap_ratio)}</span>
            <span className="w">{data.skill_overlap} of</span>
          </li>
          <li key="title_match_recent_role">
            <span className="label">Recent role title</span>
            <span className="bar"><span className="fill" style={{ width: `${(data.title_match * 100).toFixed(1)}%` }} /></span>
            <span className="val">{fmt(data.title_match)}</span>
            <span className="w">&nbsp;</span>
          </li>
          <li key="seniority_fit">
            <span className="label">Seniority</span>
            <span className="bar"><span className="fill" style={{ width: `${(data.seniority_fit * 100).toFixed(1)}%` }} /></span>
            <span className="val">{fmt(data.seniority_fit)}</span>
            <span className="w">&nbsp;</span>
          </li>
          <li key="remote_fit">
            <span className="label">Remote fit</span>
            <span className="bar"><span className="fill" style={{ width: `${(data.remote_fit * 100).toFixed(1)}%` }} /></span>
            <span className="val">{fmt(data.remote_fit)}</span>
            <span className="w">&nbsp;</span>
          </li>
        </ul>
      ) : (
        <ul className="features">
          {FEATURES.map(([key, label]) => (
            <li key={key}>
              <span className="label">{label}</span>
              <span className="bar"><span className="fill" style={{ width: `${(data[key] * 100).toFixed(1)}%` }} /></span>
              <span className="val">{fmt(data[key])}</span>
              <span className="w">×{WEIGHTS[key]}</span>
            </li>
          ))}
        </ul>
      )}

      {twoStage && (
        <div className="drivers">
          <h4>What moved the score (leave-one-out)</h4>
          {attribs.map(([name, a]) => {
            const pct = (Math.abs(a) / maxAbs) * 50;
            return (
              <div key={name} className="driver-row">
                <span className="name" title={name}>{FEATURE_LABELS[name] || name}</span>
                <span className="driver-bar">
                  <span className="half" />
                  <span
                    className={`seg ${a >= 0 ? "pos" : "neg"}`}
                    style={a >= 0 ? { left: "50%", width: `${pct}%` } : { right: "50%", width: `${pct}%` }}
                  />
                </span>
                <span className={`driver-val ${a >= 0 ? "pos" : "neg"}`}>{a >= 0 ? "+" : ""}{a.toFixed(3)}</span>
              </div>
            );
          })}
        </div>
      )}

      <div className="total-row">
        <span>total</span>
        <b>{total.toFixed(3)}</b>
      </div>

      <div className="skills-rows">
        <div>
          <span className="cap">Matched</span>
          <span className="chips">
            {(data.matched_skills || []).map((s) => <span key={s} className="chip ok">{s}</span>)}
          </span>
        </div>
        <div>
          <span className="cap">Missing</span>
          <span className="chips">
            {(data.missing_skills || []).map((s) => <span key={s} className="chip miss">{s}</span>)}
          </span>
        </div>
      </div>

      <p className="note">
        {twoStage
          ? "Two-stage pipeline: dual-encoder retrieval cosine feeds a LightGBM re-ranker over 20 pair features; bars above are leave-one-out attributions (which feature moved the final score)."
          : "Deterministic v0 ranker: weighted feature sum. A trained model replaces the score source, not this contract (docs/ARCHITECTURE.md)."}
      </p>
    </div>
  );
}
