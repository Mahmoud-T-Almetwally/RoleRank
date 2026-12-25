import React, { useEffect, useState } from "react";
import { fetchHealth, fetchJobs, fetchRecommend, fetchExplain, fetchJobDetail, fetchCandidate } from "./lib/api.js";
import JobCard from "./components/JobCard.jsx";
import ExplainPanel from "./components/ExplainPanel.jsx";

const API = {
  health: fetchHealth,
  jobs: fetchJobs,
  jobDetail: fetchJobDetail,
  candidate: fetchCandidate,
  recommend: fetchRecommend,
  explain: fetchExplain,
};

/** Salary can arrive as a pre-formatted string (list endpoint) or as the
 *  {currency, min, max, period} object (detail endpoint) — render both. */
function salaryLabel(s) {
  if (!s) return "";
  if (typeof s === "string") return s;
  const sym = { USD: "$", EUR: "€", GBP: "£" }[s.currency] || `${s.currency} `;
  const fmt = (v) => (v == null ? "" : `${sym}${Math.round(v / 1000)}k`);
  const lo = fmt(s.min);
  const hi = fmt(s.max);
  if (!lo && !hi) return "";
  return lo && lo === hi ? `${lo} / ${s.period}` : `${lo}–${hi} / ${s.period}`;
}

/** One search hit: summary line + expandable full posting (fetched lazily). */
function JobRow({ j }) {
  const [detail, setDetail] = useState(null);

  // clicking the <summary> is what toggles a <details>; fetch once on first open
  async function onSummaryClick() {
    if (!detail) {
      try {
        setDetail(await API.jobDetail(j.job_id));
      } catch {
        setDetail({ error: "could not load posting details" });
      }
    }
  }

  const meta = [j.employment_type, j.salary, j.source && j.source !== "fixture" ? `via ${j.source}` : ""]
    .filter(Boolean).join(" · ");
  return (
    <li key={j.job_id} className="job-row">
      <details>
        <summary onClick={onSummaryClick}>
          <b>{j.title}</b>
          <span className="muted"> — {j.company} · {j.location}{j.remote ? " · remote" : ""}{meta ? ` · ${meta}` : ""}</span>
        </summary>
        <div className="job-detail">
          {detail == null && <p className="muted">loading posting…</p>}
          {detail?.error && <p className="muted">{detail.error}</p>}
          {detail && !detail.error && (
            <>
              {salaryLabel(detail.salary) && <p className="muted">{salaryLabel(detail.salary)}</p>}
              <p>{detail.description?.slice(0, 600)}{detail.description?.length > 600 ? "…" : ""}</p>
              {detail.responsibilities?.length > 0 && (
                <>
                  <b>Responsibilities</b>
                  <ul>{detail.responsibilities.map((r) => <li key={r}>{r}</li>)}</ul>
                </>
              )}
              {detail.requirements?.length > 0 && (
                <>
                  <b>Requirements</b>
                  <ul>{detail.requirements.map((r) => <li key={r}>{r}</li>)}</ul>
                </>
              )}
              {detail.origin_url && (
                <p><a href={detail.origin_url} target="_blank" rel="noreferrer">view original posting ↗</a></p>
              )}
            </>
          )}
        </div>
      </details>
    </li>
  );
}

/** Full candidate profile preview — shows the resume data the ranker sees. */
function CandidatePreview({ profile }) {
  const latest = profile.work_history?.[0];
  return (
    <div className="profile-card" data-testid="candidate-profile">
      <b>{profile.name || profile.candidate_id}</b>
      <span className="muted"> — {profile.title} · {profile.experience_years} yrs · {profile.location}</span>
      {profile.summary && <p>{profile.summary}</p>}
      {latest && (
        <p className="muted">
          Now: {latest.title} @ {latest.company} ({latest.start} → {latest.end}, {latest.duration})
        </p>
      )}
      {profile.work_history?.length > 1 && (
        <details>
          <summary className="muted">previous roles ({profile.work_history.length - 1})</summary>
          <ul>
            {profile.work_history.slice(1).map((w) => (
              <li key={`${w.company}-${w.start}`}>
                {w.start} → {w.end}: {w.title} @ {w.company} ({w.duration})
              </li>
            ))}
          </ul>
        </details>
      )}
      {profile.projects?.length > 0 && (
        <details>
          <summary className="muted">projects ({profile.projects.length})</summary>
          <ul>
            {profile.projects.map((p) => (
              <li key={p.name}><b>{p.name}</b> [{p.role}] — {p.tech_stack?.join(", ")}</li>
            ))}
          </ul>
        </details>
      )}
      {profile.education?.length > 0 && (
        <p className="muted">
          {profile.education.map((e) => `${e.degree} ${e.field}, ${e.institution} (${e.graduation_year})`).join("; ")}
        </p>
      )}
    </div>
  );
}

export default function App() {
  const [health, setHealth] = useState(null);
  const [query, setQuery] = useState("");
  const [remoteOnly, setRemoteOnly] = useState(false);
  const [jobs, setJobs] = useState([]);
  const [recs, setRecs] = useState(null);
  const [explain, setExplain] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [selectedCand, setSelectedCand] = useState("");
  const [profile, setProfile] = useState(null);

  useEffect(() => {
    API.health().then(setHealth).catch(() => setHealth(null));
  }, []);

  async function search(e) {
    e?.preventDefault();
    setLoading(true);
    setError(null);
    setRecs(null);
    setExplain(null);
    try {
      const out = await API.jobs(query, remoteOnly);
      setJobs(out.jobs ?? []);
    } catch (err) {
      setError(`Search failed: ${err.message}`);
    } finally {
      setLoading(false);
    }
  }

  async function recommend(cid) {
    setLoading(true);
    setError(null);
    setExplain(null);
    setLastProfile(null);
    setProfile(null);
    try {
      const out = await API.recommend({ candidate_id: cid, top_k: 10 });
      setRecs(out);
      const full = await API.candidate(cid).catch(() => null); // preview is decorative
      setProfile(full);
    } catch (err) {
      setError(`Recommendation failed: ${err.message}`);
    } finally {
      setLoading(false);
    }
  }

  async function explainPair(jobId) {
    if (!recs) return;
    setLoading(true);
    try {
      const body = lastProfile
        ? { profile: lastProfile, job_id: jobId }
        : { candidate_id: recs.candidate_id, job_id: jobId };
      const out = await API.explain(body);
      setExplain(out);
    } catch (err) {
      setError(`Explain failed: ${err.message}`);
    } finally {
      setLoading(false);
    }
  }

  // The demo flow: type skills → instant inline profile recommendation.
  const [profileSkills, setProfileSkills] = useState("python, sql, docker");
  const [lastProfile, setLastProfile] = useState(null);

  async function recommendInline(e) {
    e?.preventDefault();
    setLoading(true);
    setError(null);
    setExplain(null);
    try {
      const skills = profileSkills.split(",").map((s) => s.trim()).filter(Boolean);
      const profile = { skills, experience_years: 3, title: "Engineer" };
      const out = await API.recommend({ profile, top_k: 10 });
      setLastProfile(profile);
      setRecs(out);
    } catch (err) {
      setError(`Recommendation failed: ${err.message}`);
    } finally {
      setLoading(false);
    }
  }

  const liveCount = health?.counts?.live_jobs ?? 0;

  return (
    <div className="app">
      <header>
        <h1>RoleRank</h1>
        <p className="tagline">
          ML/MLOps demo · {health ? `${health.counts.jobs} jobs${liveCount ? ` (+${liveCount} live)` : ""} · model ${health.model_version}` : "API offline (run `make api`)"}
        </p>
      </header>

      {error && <div className="error" role="alert">{error}</div>}

      <section className="panel">
        <h2>Find jobs</h2>
        <form onSubmit={search} className="row">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="e.g. python, cairo, ml engineer"
            aria-label="search query"
          />
          <label className="chk">
            <input type="checkbox" checked={remoteOnly} onChange={(e) => setRemoteOnly(e.target.checked)} />
            remote only
          </label>
          <button type="submit" disabled={loading}>Search</button>
        </form>
        {jobs.length > 0 && (
          <ul className="jobs">
            {jobs.map((j) => <JobRow key={j.job_id} j={j} />)}
          </ul>
        )}
      </section>

      <section className="panel">
        <h2>Get recommendations</h2>
        <form onSubmit={recommendInline} className="row">
          <input
            value={profileSkills}
            onChange={(e) => setProfileSkills(e.target.value)}
            placeholder="your skills, comma separated"
            aria-label="your skills"
          />
          <button type="submit" disabled={loading}>Recommend</button>
        </form>
        <form onSubmit={(e) => { e.preventDefault(); if (selectedCand) recommend(selectedCand); }} className="row">
          <select value={selectedCand} onChange={(e) => setSelectedCand(e.target.value)} aria-label="demo candidate">
            <option value="">— or pick a demo candidate —</option>
            {["cand-000", "cand-001", "cand-002", "cand-010", "cand-042"].map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
          <button type="submit" disabled={loading || !selectedCand}>Use candidate</button>
        </form>

        {profile && <CandidatePreview profile={profile} />}

        {recs && (
          <div>
            <h3>
              Top {recs.ranked.length} for {recs.candidate_id}
              <span className="muted"> · model {recs.model_version}</span>
            </h3>
            <div className="recs">
              {recs.ranked.map((r, i) => (
                <JobCard key={r.job_id} rank={i + 1} job={r} onExplain={() => explainPair(r.job_id)} />
              ))}
            </div>
          </div>
        )}
        {explain && <ExplainPanel data={explain} onClose={() => setExplain(null)} />}
      </section>

      <footer>
        <span className="muted">
          Demo data: fixture corpus (seed 42) + real listings from free APIs
          (Greenhouse/Remotive/Arbeitnow/Jobicy, see data/live/SNAPSHOT.md) ·
          feedback simulated, labeled as such.
        </span>
      </footer>
    </div>
  );
}
