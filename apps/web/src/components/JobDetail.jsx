import React from "react";
import { Icon, salaryLabel, sourceBadge } from "../lib/ui.jsx";

/** Full posting view for one search hit (lazy-fetched on expand). */
export default function JobDetail({ j, detail, onToggle }) {
  const src = sourceBadge(j.source || detail?.source);
  const money = salaryLabel(detail?.salary) || (typeof j.salary === "string" ? salaryLabel(j.salary) : "");
  const open = Boolean(detail);
  return (
    <li className={`job-item${open ? " open" : ""}`}>
      <div
        className="job-item-head"
        role="button"
        tabIndex={0}
        aria-expanded={open}
        onClick={onToggle}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onToggle(); } }}
      >
        <div className="leaf-dot"><Icon name="briefcase" size={16} /></div>
        <div className="job-item-main">
          <div className="job-item-title">{j.title}</div>
          <div className="job-item-meta">
            <span><b style={{ color: "var(--text)", fontWeight: 600 }}>{j.company}</b></span>
            <span className="dot">·</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
              <Icon name="pin" size={12} style={{ opacity: 0.6 }} />{j.location}
            </span>
            {j.remote && <span className="badge remote">remote</span>}
            {j.seniority && <span className="badge seniority">{j.seniority}</span>}
            {j.employment_type && <><span className="dot">·</span><span>{j.employment_type}</span></>}
            {money && <><span className="dot">·</span><span className="salary">{money}</span></>}
            {src && <span className="badge live">{src}</span>}
          </div>
          {(j.skills || []).length > 0 && (
            <div className="chips" style={{ marginTop: "0.45rem" }}>
              {j.skills.slice(0, 10).map((s) => <span key={s} className="chip">{s}</span>)}
            </div>
          )}
        </div>
        <div className="job-item-side">
          <Icon name="chev" size={15} className="chev" />
        </div>
      </div>

      {open && detail && !detail.error && (
        <div className="job-item-body">
          <div>
            {detail.description && <p>{detail.description.slice(0, 700)}{detail.description.length > 700 ? "…" : ""}</p>}
            {detail.responsibilities?.length > 0 && (
              <>
                <h4>Responsibilities</h4>
                <ul>{detail.responsibilities.map((r) => <li key={r}>{r}</li>)}</ul>
              </>
            )}
            {detail.requirements?.length > 0 && (
              <>
                <h4>Requirements</h4>
                <ul>{detail.requirements.map((r) => <li key={r}>{r}</li>)}</ul>
              </>
            )}
            {detail.nice_to_have?.length > 0 && (
              <>
                <h4>Nice to have</h4>
                <ul>{detail.nice_to_have.map((r) => <li key={r}>{r}</li>)}</ul>
              </>
            )}
          </div>
          <div>
            {detail.benefits?.length > 0 && (
              <>
                <h4>Benefits</h4>
                <ul>{detail.benefits.map((r) => <li key={r}>{r}</li>)}</ul>
              </>
            )}
            <h4>Posting</h4>
            <div className="detail-grid">
              {detail.department && <div><div className="k">Department</div><div className="v">{detail.department}</div></div>}
              {detail.industry && <div><div className="k">Industry</div><div className="v">{detail.industry}</div></div>}
              {detail.company_size && <div><div className="k">Company size</div><div className="v">{detail.company_size}</div></div>}
              {detail.required_experience_years != null && (
                <div><div className="k">Experience</div><div className="v">{detail.required_experience_years}+ yrs</div></div>
              )}
              {detail.posted_at && <div><div className="k">Posted</div><div className="v">{detail.posted_at.slice(0, 10)}</div></div>}
              {detail.application_deadline && (
                <div><div className="k">Deadline</div><div className="v">{detail.application_deadline.slice(0, 10)}</div></div>
              )}
            </div>
            {detail.origin_url && (
              <a href={detail.origin_url} target="_blank" rel="noreferrer" style={{ display: "inline-flex", alignItems: "center", gap: 5, marginTop: "0.8rem", fontSize: "0.85rem" }}>
                <Icon name="external" size={13} />view original posting
              </a>
            )}
          </div>
        </div>
      )}
      {open && detail?.error && (
        <div className="job-item-body"><p className="muted">{detail.error}</p></div>
      )}
    </li>
  );
}
