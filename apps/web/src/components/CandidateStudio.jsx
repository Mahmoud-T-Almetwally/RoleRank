import React, { useEffect, useState } from "react";
import { Icon, Avatar, ChipsInput } from "../lib/ui.jsx";
import { fetchCandidates, fetchCandidate } from "../lib/api.js";

const EMPTY_PROFILE = {
  candidate_id: "", name: "", title: "", skills: [], experience_years: 3,
  desired_roles: [], remote_only: false, summary: "", location: "",
  preferred_locations: [], languages: [], employment_type_preference: "full-time",
  work_history: [], projects: [], education: [],
};

const EMPTY_STINT = { company: "", title: "", location: "", start: "", end: "", responsibilities: [], skills_used: [] };
const EMPTY_PROJECT = { name: "", description: "", tech_stack: [], role: "", link: "" };
const EMPTY_EDU = { degree: "", field: "", institution: "", graduation_year: "" };

function yearsLabel(y) {
  return `${y} yrs experience`;
}

/* ------------------------------------------------- resume (read-only view) */

export function ResumeView({ profile, onCustomize, onUse }) {
  return (
    <div className="panel" data-testid="candidate-profile">
      <div className="resume-head">
        <Avatar name={profile.name || profile.candidate_id} id={profile.candidate_id} big />
        <div className="resume-head-main">
          <div className="resume-name">{profile.name || profile.candidate_id}</div>
          <div className="resume-title">{profile.title}</div>
          <div className="resume-meta">
            {profile.location && (
              <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                <Icon name="pin" size={13} style={{ opacity: 0.6 }} />{profile.location}
              </span>
            )}
            {profile.experience_years ? <><span className="dot">·</span><span>{yearsLabel(profile.experience_years)}</span></> : null}
            {profile.remote_only && <span className="badge remote">remote only</span>}
            {profile.employment_type_preference && <><span className="dot">·</span><span>{profile.employment_type_preference}</span></>}
          </div>
        </div>
        <div className="resume-actions">
          {onCustomize && (
            <button className="btn small" onClick={onCustomize}>
              <Icon name="edit" size={13} />customize
            </button>
          )}
          {onUse && (
            <button className="btn small primary" onClick={onUse}>
              <Icon name="spark" size={13} />rank jobs for this profile
            </button>
          )}
        </div>
      </div>

      {profile.summary && <p className="resume-summary">{profile.summary}</p>}

      {(profile.skills || []).length > 0 && (
        <>
          <div className="section-label"><Icon name="layers" size={13} />Skills</div>
          <div className="chips">
            {profile.skills.map((s) => <span key={s} className="chip grad">{s}</span>)}
          </div>
        </>
      )}

      {(profile.work_history || []).length > 0 && (
        <>
          <div className="section-label"><Icon name="briefcase" size={13} />Experience</div>
          <ul className="timeline">
            {profile.work_history.map((w, i) => (
              <li key={`${w.company}-${w.start}-${i}`}>
                <div className="timeline-head">
                  <b>{w.title}</b>
                  <span className="dates">{w.start} → {w.end || "Present"}{w.duration ? ` · ${w.duration}` : ""}</span>
                </div>
                <div className="at">
                  <span>{w.company}</span>
                  {w.location && <><span className="dot">·</span><span>{w.location}</span></>}
                </div>
                {w.responsibilities?.length > 0 && (
                  <ul className="resps">{w.responsibilities.map((r) => <li key={r}>{r}</li>)}</ul>
                )}
                {w.skills_used?.length > 0 && (
                  <div className="chips" style={{ marginTop: "0.4rem" }}>
                    {w.skills_used.map((s) => <span key={s} className="chip">{s}</span>)}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </>
      )}

      {(profile.projects || []).length > 0 && (
        <>
          <div className="section-label"><Icon name="code" size={13} />Projects</div>
          <div className="project-grid">
            {profile.projects.map((p, i) => (
              <div key={`${p.name}-${i}`} className="project-card">
                <b>{p.name}</b>
                {p.role && <span className="role">· {p.role}</span>}
                {p.description && <p>{p.description}</p>}
                {p.tech_stack?.length > 0 && (
                  <div className="chips">{p.tech_stack.map((s) => <span key={s} className="chip">{s}</span>)}</div>
                )}
                {p.link && <a href={p.link} target="_blank" rel="noreferrer">view project ↗</a>}
              </div>
            ))}
          </div>
        </>
      )}

      {(profile.education || []).length > 0 && (
        <>
          <div className="section-label"><Icon name="gradcap" size={13} />Education</div>
          {profile.education.map((e, i) => (
            <div key={`${e.institution}-${i}`} className="edu-row">
              <span className="deg">{e.degree}</span>
              <span>{e.field}</span>
              <span className="inst">{e.institution}</span>
              {e.graduation_year ? <span className="yr">{e.graduation_year}</span> : null}
            </div>
          ))}
        </>
      )}

      {(profile.languages || []).length > 0 && (
        <>
          <div className="section-label"><Icon name="chat" size={13} />Languages</div>
          <div className="chips">{profile.languages.map((l) => <span key={l} className="chip">{l}</span>)}</div>
        </>
      )}
    </div>
  );
}

/* ------------------------------------------------------------ editor form */

function Field({ label, optional, children, span2 }) {
  return (
    <div className={`field${span2 ? " span2" : ""}`}>
      <span className="label">{label} {optional && <span className="opt">(optional)</span>}</span>
      {children}
    </div>
  );
}

function StintEditor({ stint, idx, onChange, onRemove }) {
  const set = (k, v) => onChange({ ...stint, [k]: v });
  return (
    <div className="repeatable">
      <div className="repeatable-head">
        <b>Role {idx + 1}</b><span className="idx">{stint.start} → {stint.end || "now"}</span>
        <span className="spacer" />
        <button className="icon-btn" onClick={onRemove} aria-label={`remove role ${idx + 1}`} title="remove">
          <Icon name="trash" size={13} />
        </button>
      </div>
      <div className="form-grid">
        <Field label="Company"><input value={stint.company} onChange={(e) => set("company", e.target.value)} aria-label={`company ${idx + 1}`} /></Field>
        <Field label="Title"><input value={stint.title} onChange={(e) => set("title", e.target.value)} aria-label={`job title ${idx + 1}`} /></Field>
        <Field label="Start (YYYY-MM)"><input placeholder="2021-06" value={stint.start} onChange={(e) => set("start", e.target.value)} aria-label={`start ${idx + 1}`} /></Field>
        <Field label="End" optional="true"><input placeholder="2023-08, empty = present" value={stint.end} onChange={(e) => set("end", e.target.value)} aria-label={`end ${idx + 1}`} /></Field>
        <Field label="Responsibilities" span2>
          <ChipsInput value={stint.responsibilities} onChange={(v) => set("responsibilities", v)} placeholder="type a responsibility, Enter to add" aria-label={`responsibilities ${idx + 1}`} />
        </Field>
        <Field label="Skills used" span2>
          <ChipsInput value={stint.skills_used} onChange={(v) => set("skills_used", v)} placeholder="e.g. python" aria-label={`skills used ${idx + 1}`} />
        </Field>
      </div>
    </div>
  );
}

function ProjectEditor({ proj, idx, onChange, onRemove }) {
  const set = (k, v) => onChange({ ...proj, [k]: v });
  return (
    <div className="repeatable">
      <div className="repeatable-head">
        <b>Project {idx + 1}</b>
        <span className="spacer" />
        <button className="icon-btn" onClick={onRemove} aria-label={`remove project ${idx + 1}`} title="remove">
          <Icon name="trash" size={13} />
        </button>
      </div>
      <div className="form-grid">
        <Field label="Name"><input value={proj.name} onChange={(e) => set("name", e.target.value)} aria-label={`project name ${idx + 1}`} /></Field>
        <Field label="Role" optional="true"><input placeholder="solo build / tech lead" value={proj.role} onChange={(e) => set("role", e.target.value)} aria-label={`project role ${idx + 1}`} /></Field>
        <Field label="Description" span2 optional="true">
          <textarea rows={2} value={proj.description} onChange={(e) => set("description", e.target.value)} aria-label={`project description ${idx + 1}`} />
        </Field>
        <Field label="Tech stack" span2>
          <ChipsInput value={proj.tech_stack} onChange={(v) => set("tech_stack", v)} placeholder="e.g. react, docker" aria-label={`project stack ${idx + 1}`} />
        </Field>
        <Field label="Link" optional="true" span2><input placeholder="https://…" value={proj.link} onChange={(e) => set("link", e.target.value)} aria-label={`project link ${idx + 1}`} /></Field>
      </div>
    </div>
  );
}

function EducationEditor({ edu, idx, onChange, onRemove }) {
  const set = (k, v) => onChange({ ...edu, [k]: v });
  return (
    <div className="repeatable">
      <div className="repeatable-head">
        <b>Education {idx + 1}</b>
        <span className="spacer" />
        <button className="icon-btn" onClick={onRemove} aria-label={`remove education ${idx + 1}`} title="remove">
          <Icon name="trash" size={13} />
        </button>
      </div>
      <div className="form-grid">
        <Field label="Degree"><input placeholder="BSc / MSc / PhD" value={edu.degree} onChange={(e) => set("degree", e.target.value)} aria-label={`degree ${idx + 1}`} /></Field>
        <Field label="Field"><input placeholder="Computer Science" value={edu.field} onChange={(e) => set("field", e.target.value)} aria-label={`field of study ${idx + 1}`} /></Field>
        <Field label="Institution"><input value={edu.institution} onChange={(e) => set("institution", e.target.value)} aria-label={`institution ${idx + 1}`} /></Field>
        <Field label="Graduation year" optional="true"><input placeholder="2020" value={edu.graduation_year} onChange={(e) => set("graduation_year", e.target.value)} aria-label={`graduation year ${idx + 1}`} /></Field>
      </div>
    </div>
  );
}

/** The full resume editor: shared by "customize a stored candidate" and
 *  "create from scratch". Returns the full CandidateProfile contract the API
 *  accepts inline — rich fields included. */
export function ProfileForm({ initial, onCancel, onSubmit, submitLabel, headline }) {
  const [p, setP] = useState(() => ({
    ...EMPTY_PROFILE,
    ...initial,
    skills: [...(initial?.skills ?? [])],
    desired_roles: [...(initial?.desired_roles ?? [])],
    preferred_locations: [...(initial?.preferred_locations ?? [])],
    languages: [...(initial?.languages ?? [])],
    work_history: (initial?.work_history ?? []).map((w) => ({ ...w, responsibilities: [...(w.responsibilities ?? [])], skills_used: [...(w.skills_used ?? [])] })),
    projects: (initial?.projects ?? []).map((x) => ({ ...x, tech_stack: [...(x.tech_stack ?? [])] })),
    education: [...(initial?.education ?? [])],
  }));
  const set = (k, v) => setP((prev) => ({ ...prev, [k]: v }));

  const setStint = (i, v) => setP((prev) => ({ ...prev, work_history: prev.work_history.map((w, j) => (j === i ? v : w)) }));
  const removeStint = (i) => setP((prev) => ({ ...prev, work_history: prev.work_history.filter((_, j) => j !== i) }));
  const addStint = () => setP((prev) => ({ ...prev, work_history: [...prev.work_history, { ...EMPTY_STINT }] }));

  const setProj = (i, v) => setP((prev) => ({ ...prev, projects: prev.projects.map((w, j) => (j === i ? v : w)) }));
  const removeProj = (i) => setP((prev) => ({ ...prev, projects: prev.projects.filter((_, j) => j !== i) }));
  const addProj = () => setP((prev) => ({ ...prev, projects: [...prev.projects, { ...EMPTY_PROJECT }] }));

  const setEdu = (i, v) => setP((prev) => ({ ...prev, education: prev.education.map((w, j) => (j === i ? v : w)) }));
  const removeEdu = (i) => setP((prev) => ({ ...prev, education: prev.education.filter((_, j) => j !== i) }));
  const addEdu = () => setP((prev) => ({ ...prev, education: [...prev.education, { ...EMPTY_EDU }] }));

  function submit(e) {
    e.preventDefault();
    onSubmit({
      ...p,
      candidate_id: p.candidate_id || `studio-${Date.now().toString(36)}`,
      experience_years: Number(p.experience_years) || 0,
      work_history: p.work_history.filter((w) => w.company || w.title),
      projects: p.projects.filter((x) => x.name),
      education: p.education.filter((x) => x.degree),
    });
  }

  return (
    <form className="panel" onSubmit={submit} data-testid="profile-form">
      <div className="panel-head">
        <h2>{headline}</h2>
        <span className="sub">the full resume contract — same fields the ranker sees</span>
      </div>

      <div className="form-grid">
        <Field label="Name"><input value={p.name} onChange={(e) => set("name", e.target.value)} aria-label="name" /></Field>
        <Field label="Current title"><input placeholder="e.g. ML Engineer" value={p.title} onChange={(e) => set("title", e.target.value)} aria-label="current title" /></Field>
        <Field label="Years of experience">
          <input
            type="number" min="0" max="45" step="any" value={p.experience_years}
            onChange={(e) => set("experience_years", e.target.value)}
            aria-label="years of experience"
          />
        </Field>
        <Field label="Location" optional="true"><input placeholder="Cairo, Egypt" value={p.location} onChange={(e) => set("location", e.target.value)} aria-label="location" /></Field>
        <Field label="About / summary" span2 optional="true">
          <textarea rows={2} placeholder="one or two lines about you" value={p.summary} onChange={(e) => set("summary", e.target.value)} aria-label="summary" />
        </Field>
        <Field label="Skills" span2>
          <ChipsInput value={p.skills} onChange={(v) => set("skills", v)} placeholder="type a skill, Enter to add" aria-label="skills" />
        </Field>
        <Field label="Desired roles" optional="true" span2>
          <ChipsInput value={p.desired_roles} onChange={(v) => set("desired_roles", v)} placeholder="e.g. ML Engineer" aria-label="desired roles" />
        </Field>
        <Field label="Languages" optional="true"><input placeholder="English, German" value={p.languages.join(", ")} onChange={(e) => set("languages", e.target.value.split(",").map((s) => s.trim()).filter(Boolean))} aria-label="languages" /></Field>
        <Field label="Employment type" optional="true">
          <select value={p.employment_type_preference} onChange={(e) => set("employment_type_preference", e.target.value)} aria-label="employment type preference">
            <option value="">—</option>
            <option value="full-time">full-time</option>
            <option value="part-time">part-time</option>
            <option value="contract">contract</option>
            <option value="internship">internship</option>
          </select>
        </Field>
        <label className="chk" style={{ gridColumn: "1 / -1", justifySelf: "start" }}>
          <input type="checkbox" checked={p.remote_only} onChange={(e) => set("remote_only", e.target.checked)} />
          remote only
        </label>
      </div>

      <div className="section-label"><Icon name="briefcase" size={13} />Work history
        <span className="spacer" />
        <button type="button" className="btn small ghost" onClick={addStint}><Icon name="plus" size={12} />add role</button>
      </div>
      {p.work_history.length === 0 && <p className="muted" style={{ fontSize: "0.84rem" }}>No roles yet — every stint's titles, responsibilities and skills feed the ranker's pair features.</p>}
      {p.work_history.map((w, i) => (
        <StintEditor key={i} stint={w} idx={i} onChange={(v) => setStint(i, v)} onRemove={() => removeStint(i)} />
      ))}

      <div className="section-label"><Icon name="code" size={13} />Projects
        <span className="spacer" />
        <button type="button" className="btn small ghost" onClick={addProj}><Icon name="plus" size={12} />add project</button>
      </div>
      {p.projects.map((x, i) => (
        <ProjectEditor key={i} proj={x} idx={i} onChange={(v) => setProj(i, v)} onRemove={() => removeProj(i)} />
      ))}

      <div className="section-label"><Icon name="gradcap" size={13} />Education
        <span className="spacer" />
        <button type="button" className="btn small ghost" onClick={addEdu}><Icon name="plus" size={12} />add education</button>
      </div>
      {p.education.map((x, i) => (
        <EducationEditor key={i} edu={x} idx={i} onChange={(v) => setEdu(i, v)} onRemove={() => removeEdu(i)} />
      ))}

      <div className="form-actions">
        <button type="submit" className="btn primary"><Icon name="spark" size={14} />{submitLabel}</button>
        {onCancel && <button type="button" className="btn ghost" onClick={onCancel}>cancel</button>}
        <span className="hint">ranked with the same two-stage pipeline as stored candidates</span>
      </div>
    </form>
  );
}

/* ------------------------------------------------------- studio container */

/** Mode router inside the studio tab: browse → view → customize / create. */
export default function CandidateStudio({ onUse, activeId }) {
  const [mode, setMode] = useState("browse"); // browse | view | customize | create
  const [query, setQuery] = useState("");
  const [list, setList] = useState([]);
  const [selected, setSelected] = useState(null);  // full profile (fetched)
  const [selectedId, setSelectedId] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    fetchCandidates(query)
      .then((out) => { if (alive) setList(out.candidates ?? []); })
      .catch(() => { if (alive) setList([]); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [query]);

  async function pick(id) {
    setSelectedId(id);
    setMode("view");
    try {
      setSelected(await fetchCandidate(id));
    } catch {
      setSelected(null);
    }
  }

  if (mode === "customize" && selected) {
    return (
      <ProfileForm
        headline={`Customize ${selected.name || selected.candidate_id}`}
        initial={{
          ...selected,
          work_history: (selected.work_history || []).map((w) => ({
            company: w.company, title: w.title, location: w.location,
            start: w.start, end: w.end === "Present" ? "" : w.end,
            responsibilities: w.responsibilities, skills_used: w.skills_used,
          })),
        }}
        onCancel={() => setMode("view")}
        submitLabel="rank customized profile"
        onSubmit={(profile) => onUse(profile, true)}
      />
    );
  }

  if (mode === "create") {
    return (
      <ProfileForm
        headline="Create a candidate from scratch"
        initial={EMPTY_PROFILE}
        onCancel={() => setMode("browse")}
        submitLabel="rank this profile"
        onSubmit={(profile) => onUse(profile, true)}
      />
    );
  }

  if (mode === "view" && selected) {
    return (
      <div>
        <div style={{ marginBottom: "0.9rem" }}>
          <button className="btn ghost small" onClick={() => setMode("browse")} data-testid="back-to-list">
            <Icon name="chev" size={12} style={{ transform: "rotate(90deg)" }} />
            back to all candidates
          </button>
        </div>
        <ResumeView
          profile={selected}
          onCustomize={() => setMode("customize")}
          onUse={() => onUse(selected)}
        />
      </div>
    );
  }

  // browse mode
  return (
    <>
      <div className="panel">
        <div className="panel-head">
          <h2>Candidate studio</h2>
          <span className="sub">browse {list.length} full resumes — customize one, or build one from scratch</span>
          <span className="spacer" />
          <button className="btn primary" onClick={() => { setMode("create"); setSelected(null); }}>
            <Icon name="plus" size={14} />create from scratch
          </button>
        </div>
        <div className="search-row">
          <div className="search-input-wrap">
            <Icon name="search" size={15} />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="filter by name, title, or skill…"
              aria-label="filter candidates"
            />
          </div>
        </div>
      </div>

      {loading && <div className="loading-line"><span className="spinner" /> loading candidates…</div>}

      <div className="studio-layout">
        <div className="cand-list" role="list">
          {list.map((c) => (
            <button
              key={c.candidate_id}
              role="listitem"
              className={`cand-card${c.candidate_id === selectedId ? " active" : ""}`}
              onClick={() => pick(c.candidate_id)}
            >
              <Avatar name={c.name || c.candidate_id} id={c.candidate_id} />
              <div className="cand-card-body">
                <div className="cand-card-name">{c.name || c.candidate_id}</div>
                <div className="cand-card-title">{c.title}{c.location ? ` · ${c.location}` : ""}</div>
                <div className="cand-card-meta">
                  <span>{yearsLabel(c.experience_years)}</span>
                  <span>·</span>
                  <span className="chips" style={{ display: "contents" }}>
                    {(c.skills || []).slice(0, 4).map((s) => <span key={s} className="chip">{s}</span>)}
                  </span>
                </div>
              </div>
            </button>
          ))}
          {!loading && list.length === 0 && (
            <div className="empty-state">
              <Icon name="users" size={26} />
              <b>No candidates match</b>
              <span className="hint">try a different name or skill</span>
            </div>
          )}
        </div>
        <div>
          {selectedId ? (
            selected ? (
              <ResumeView
                profile={selected}
                onCustomize={() => setMode("customize")}
                onUse={() => onUse(selected)}
              />
            ) : (
              <div className="loading-line"><span className="spinner" /> loading resume…</div>
            )
          ) : (
            <div className="empty-state">
              <Icon name="users" size={30} />
              <b>Pick a candidate</b>
              <span className="hint">select a resume on the left to preview it — then customize it or rank jobs for it</span>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
