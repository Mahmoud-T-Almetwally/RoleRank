import React, { useEffect, useState } from "react";
import { fetchHealth, fetchJobs, fetchRecommend, fetchExplain } from "./lib/api.js";
import JobCard from "./components/JobCard.jsx";
import ExplainPanel from "./components/ExplainPanel.jsx";

const API = {
  health: fetchHealth,
  jobs: fetchJobs,
  recommend: fetchRecommend,
  explain: fetchExplain,
};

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
    try {
      const out = await API.recommend({ candidate_id: cid, top_k: 10 });
      setRecs(out);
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

  return (
    <div className="app">
      <header>
        <h1>RoleRank</h1>
        <p className="tagline">
          ML/MLOps demo · {health ? `${health.counts.jobs} jobs · model ${health.model_version}` : "API offline (run `make api`)"}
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
            {jobs.map((j) => (
              <li key={j.job_id} className="job-row">
                <b>{j.title}</b>
                <span className="muted"> — {j.company} · {j.location}{j.remote ? " · remote" : ""}</span>
              </li>
            ))}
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
          Demo data: fixture corpus (seed 42) · feedback simulated, labeled as such ·
          live-source attribution appears here when live mode is on.
        </span>
      </footer>
    </div>
  );
}
