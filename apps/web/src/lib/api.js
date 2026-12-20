const BASE = import.meta.env.VITE_API_BASE ?? "";

async function req(path, opts) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    throw new Error(`${res.status} ${res.statusText}`);
  }
  return res.json();
}

export function fetchHealth() {
  return req("/api/health");
}

export function fetchJobs(q = "", remote = false, limit = 20) {
  const params = new URLSearchParams({ q, limit: String(limit) });
  if (remote) params.set("remote", "true");
  return req(`/api/jobs?${params}`);
}

export function fetchRecommend(body) {
  return req("/api/recommend", { method: "POST", body: JSON.stringify(body) });
}

export function fetchExplain(body) {
  return req("/api/explain", { method: "POST", body: JSON.stringify(body) });
}
