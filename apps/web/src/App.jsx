import React, { useEffect, useState } from "react";
import { fetchHealth, fetchJobs, fetchRecommend, fetchExplain, fetchJobDetail } from "./lib/api.js";
import { Icon } from "./lib/ui.jsx";
import JobCard from "./components/JobCard.jsx";
import JobDetail from "./components/JobDetail.jsx";
import ExplainPanel from "./components/ExplainPanel.jsx";
import CandidateStudio, { ResumeView } from "./components/CandidateStudio.jsx";

/* ------------------------------------------------------------- constants */

const REMOTE_SOURCES = ["", "fixture", "greenhouse", "remotive", "arbeitnow", "jobicy"];

const FIELDS = [
  "python", "sql", "docker", "kubernetes", "react", "typescript", "aws", "pytorch",
  "airflow", "spark", "go", "rust", "figma", "product management", "excel", "tableau",
];

function datalist() {
  return (
    <datalist id="skill-options">
      {FIELDS.map((f) => <option key={f} value={f} />)}
    </datalist>
  );
}

/* -------------------------------------------------------------- app state */

export default function App() {
  const [health, setHealth] = useState(null);
  const [tab, setTab] = useState("search"); // search | studio

  // shared recommendation state (both tabs trigger ranking)
  const [recs, setRecs] = useState(null);
  const [explain, setExplain] = useState(null);
  const [explainingFor, setExplainingFor] = useState("");
  const [lastProfile, setLastProfile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => setHealth(null));
  }, []);

  async function runRecommend(body) {
    setLoading(true);
    setError(null);
    setExplain(null);
    try {
      const out = await fetchRecommend(body);
      setRecs(out);
      return out;
    } catch (err) {
      setError(`Recommendation failed: ${err.message}`);
      return null;
    } finally {
      setLoading(false);
    }
  }

  /** Studio flow: profile may be a stored candidate (id only) or a full
   *  inline profile (customized / created from scratch). */
  async function useProfile(profile, inline = false) {
    setLastProfile(inline ? profile : null);
    setRecs(null);
    if (inline) {
      await runRecommend({ profile, top_k: 10 });
    } else {
      await runRecommend({ candidate_id: profile.candidate_id, top_k: 10 });
    }
    setTab("search");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function explainPair(jobId) {
    if (!recs) return;
    if (explain && explainingFor === jobId) { setExplain(null); return; }
    setLoading(true);
    try {
      const body = lastProfile
        ? { profile: lastProfile, job_id: jobId }
        : { candidate_id: recs.candidate_id, job_id: jobId };
      const out = await fetchExplain(body);
      setExplain(out);
      setExplainingFor(jobId);
    } catch (err) {
      setError(`Explain failed: ${err.message}`);
    } finally {
      setLoading(false);
    }
  }

  const liveCount = health?.counts?.live_jobs ?? 0;
  const modelVersion = health?.model_version ?? "unknown";

  return (
    <div className="app-shell">
      {datalist()}
      <nav className="topnav">
        <div className="topnav-inner">
          <div className="brand">
            <div className="brand-mark">RR</div>
            <div className="brand-text">
              <b>RoleRank</b>
              <span>job search · recommendations · explanations</span>
            </div>
          </div>
          <div className="nav-tabs" role="tablist">
            <button className="tab" role="tab" aria-current={tab === "search" ? "page" : undefined} onClick={() => setTab("search")}>
              <Icon name="search" size={13} />Jobs
            </button>
            <button className="tab" role="tab" aria-current={tab === "studio" ? "page" : undefined} onClick={() => setTab("studio")}>
              <Icon name="users" size={13} />Candidates
              <span className="count">{health?.counts?.candidates ?? ""}</span>
            </button>
          </div>
          <span className={`health-pill${health ? "" : " off"}`}>
            <span className="health-dot" />
            {health ? (
              <>
                <b>{health.counts.jobs}</b> jobs
                {liveCount ? <span className="live-tag">+{liveCount} live</span> : null}
                · <b>{modelVersion}</b>
              </>
            ) : (
              <span>API offline — run <code>make api</code></span>
            )}
          </span>
        </div>
      </nav>

      <main className="main">
        {error && (
          <div className="error" role="alert">
            <Icon name="close" size={14} />
            <span>{error}</span>
            <button className="icon-btn" onClick={() => setError(null)} aria-label="dismiss">✕</button>
          </div>
        )}

        {tab === "search" ? (
          <SearchTab
            health={health}
            loading={loading}
            recs={recs}
            explain={explain}
            explainingFor={explainingFor}
            onExplain={explainPair}
            onGoStudio={() => setTab("studio")}
            lastProfile={lastProfile}
            onUseProfile={useProfile}
          />
        ) : (
          <CandidateStudio onUse={useProfile} activeId={recs?.candidate_id} />
        )}
      </main>

      <footer className="footer">
        <div>
          Demo data: fixture corpus (seed 42){liveCount ? " + real listings from free APIs (Greenhouse/Remotive/Arbeitnow/Jobicy — see data/live/SNAPSHOT.md)" : " (see data/live/SNAPSHOT.md for the real-listings snapshot)"} · feedback simulated, labeled as such.
        </div>
      </footer>
    </div>
  );
}

/* ------------------------------------------------------------ search tab */

function SearchTab({ health, loading, recs, explain, explainingFor, onExplain, onGoStudio, lastProfile, onUseProfile }) {
  const [query, setQuery] = useState("");
  const [remoteOnly, setRemoteOnly] = useState(false);
  const [source, setSource] = useState("");
  const [jobs, setJobs] = useState([]);
  const [searched, setSearched] = useState(false);
  const [details, setDetails] = useState({}); // job_id → detail | {error}
  const [quickSkills, setQuickSkills] = useState("");
  const [err, setErr] = useState(null);

  async function search(e) {
    e?.preventDefault();
    try {
      const out = await fetchJobs(query, remoteOnly, 30, source);
      setJobs(out.jobs ?? []);
      setDetails({});
    } catch (qErr) {
      setErr(`Search failed: ${qErr.message}`);
    }
    setSearched(true);
  }

  async function toggleDetail(jobId) {
    if (details[jobId]) {
      setDetails((d) => {
        const nd = { ...d };
        delete nd[jobId];
        return nd;
      });
      return;
    }
    setDetails((d) => ({ ...d, [jobId]: { loading: true } }));
    try {
      const detail = await fetchJobDetail(jobId);
      setDetails((d) => ({ ...d, [jobId]: detail }));
    } catch {
      setDetails((d) => ({ ...d, [jobId]: { error: "could not load posting details" } }));
    }
  }

  async function quickRecommend(e) {
    e?.preventDefault();
    const skills = quickSkills.split(",").map((s) => s.trim()).filter(Boolean);
    if (!skills.length) return;
    onUseProfile({ skills, title: "Engineer", experience_years: 3, candidate_id: "quick-000" }, true);
  }

  const liveCount = health?.counts?.live_jobs ?? 0;

  return (
    <>
      <section className="hero">
        <h1>
          Every job recommendation, <span className="grad-text">with the receipts</span>.
        </h1>
        <p>
          Search a {health?.counts.jobs ?? "…"}-job corpus{liveCount ? ` plus ${liveCount} real listings from free remote APIs` : ""},
          rank jobs for any candidate profile, and inspect the feature-level
          explanation behind every score — no black-box ranking.
        </p>
        <div className="stats">
          <div className="stat"><b>{health?.counts.jobs ?? "—"}</b><span>jobs</span></div>
          <div className="stat"><b>{health?.counts.candidates ?? "—"}</b><span>candidates</span></div>
          <div className="stat"><b>{health?.counts.relevance_pairs ?? "—"}</b><span>relevance pairs</span></div>
          <div className="stat"><b>{liveCount}</b><span>live listings</span></div>
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Find jobs</h2>
          <span className="sub">every hit expands into the full posting</span>
        </div>
        <form onSubmit={search} className="search-row">
          <div className="search-input-wrap">
            <Icon name="search" size={15} />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. python, cairo, ml engineer…"
              aria-label="search query"
            />
          </div>
          <select value={source} onChange={(e) => setSource(e.target.value)} aria-label="source filter" style={{ flex: "0 0 auto", width: "auto" }}>
            {REMOTE_SOURCES.map((s) => (
              <option key={s || "all"} value={s}>{s ? (s === "fixture" ? "fixture only" : s) : "all sources"}</option>
            ))}
          </select>
          <label className="chk">
            <input type="checkbox" checked={remoteOnly} onChange={(e) => setRemoteOnly(e.target.checked)} />
            remote only
          </label>
          <button className="btn primary" type="submit" disabled={loading}>Search</button>
        </form>

        {jobs.length > 0 && (
          <ul className="jobs">
            {jobs.map((j) => (
              <JobDetail key={j.job_id} j={j} detail={details[j.job_id]} onToggle={() => toggleDetail(j.job_id)} />
            ))}
          </ul>
        )}
        {searched && jobs.length === 0 && (
          <div className="empty-state" style={{ marginTop: "0.9rem" }}>
            <Icon name="search" size={26} />
            <b>No jobs match</b>
            <span className="hint">try a broader query, or clear the source filter</span>
          </div>
        )}
        {err && <div className="error" role="alert">{err}</div>}
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Get recommendations</h2>
          <span className="sub">quick skills search, or open the candidate studio</span>
        </div>
        <form onSubmit={quickRecommend} className="search-row">
          <div className="search-input-wrap">
            <Icon name="spark" size={15} />
            <input
              value={quickSkills}
              onChange={(e) => setQuickSkills(e.target.value)}
              placeholder="your skills, comma separated — e.g. python, sql, docker"
              aria-label="your skills"
            />
          </div>
          <button className="btn primary" type="submit" disabled={loading}>Recommend</button>
        </form>
        <div style={{ marginTop: "0.6rem" }}>
          <button className="btn ghost" onClick={onGoStudio} style={{ whiteSpace: "normal", maxWidth: "100%" }}>
            <Icon name="users" size={14} /><span>open candidate studio — browse, customize, or create profiles</span>
          </button>
        </div>

        {lastProfile && !recs && (
          <div style={{ marginTop: "1rem" }}>
            <ResumeView profile={lastProfile} onUse={() => onUseProfile(lastProfile, true)} />
          </div>
        )}

        {recs && (
          <MatchesView recs={recs} explain={explain} explainingFor={explainingFor} onExplain={onExplain} lastProfile={lastProfile} />
        )}
      </section>
    </>
  );
}

/* -------------------------------------------------------------- matches */

function MatchesView({ recs, explain, explainingFor, onExplain, lastProfile }) {
  const count = recs.ranked.length;
  return (
    <div style={{ marginTop: "1.1rem" }}>
      <div className="matches-head">
        <div className="who">
          <div className="name">
            Top {count} matches
            {lastProfile?.name ? ` for ${lastProfile.name}` : lastProfile ? " for your profile" : ` for ${recs.candidate_id}`}
          </div>
          <div className="line">
            {lastProfile?.title || ""}
            {lastProfile?.skills?.length ? ` · ${lastProfile.skills.slice(0, 5).join(", ")}` : ""}
          </div>
        </div>
        <div className="meta">
          <span className="model-chip">{recs.model_version}</span>
        </div>
      </div>
      <div className="recs">
        {recs.ranked.map((r, i) => (
          <JobCard key={r.job_id} rank={i + 1} job={r} onExplain={() => onExplain(r.job_id)} expanded={explainingFor === r.job_id && !!explain} />
        ))}
        {explain && <ExplainPanel data={explain} onClose={() => onExplain(explain.job_id)} />}
      </div>
    </div>
  );
}
