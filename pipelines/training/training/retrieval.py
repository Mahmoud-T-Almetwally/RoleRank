"""Phase 3: dual-encoder (two-tower) retrieval model.

Design (docs/DECISIONS.md #12):
- Explicit vocabulary: every (field, value) feature from
  rolerank_core.features becomes a vocab term at fit() time (the corpus
  vocabulary is ~700 terms — the hashing trick solved a problem this data
  doesn't have, and its collisions only added noise).
- IDF weighting: terms downweighted by corpus frequency (computed on the
  job side at fit time, exported with the artifact) — the signal BM25 gets
  for free; raw counts let ubiquitous terms (git, english) drown the
  discriminative ones.
- JL init: both towers start from the SAME random N(0, 1/√k) projection.
  A shared JL matrix approximately preserves dot products, so at epoch 0
  the model scores pairs by IDF-weighted feature-overlap cosine — a
  BM25-strength starting point — and gradient descent refines the metric
  from there instead of from noise.
- Masked full-corpus softmax: at fixture scale (200 jobs) the exact
  softmax over the whole corpus is cheaper than sampling noise. A
  candidate's OTHER positives are masked out of the denominator — they
  are alternative correct answers, not negatives (unmasked, the objective
  actively pushes relevant pairs apart).
- Pure numpy: trains in seconds on CPU, zero downloads — the zero-config
  rule (docs/PLAN.md non-negotiable #2) survives Phase 3.
- Export: vocab + idf + both (V×k) weight matrices serialize to plain
  JSON (~2–3 MB) so apps/api serves the model WITHOUT numpy/lightgbm —
  one artifact, two runtimes (parity asserted by
  pipelines/training/tests/test_retrieval_ltr.py).
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

from rolerank_core.features import (
    candidate_embedding_fields,
    field_counter,
    job_embedding_fields,
)
from rolerank_core.schemas import CandidateProfile, JobRecord

ARCH = {
    "embed_dim": 192,       # shared latent space (JL-preserving at this vocab size)
    "epochs": 20,
    "batch_size": 16,
    "pos_per_cand": 2,      # sampled positives per candidate per batch
    "lr": 0.01,
    "lr_decay": 0.95,
    "temp": 0.1,            # temperature on the cosine logits
    "val_frac": 0.15,       # slice of TRAIN candidates held out for early stopping
    "train_towers": True,   # False = freeze at the IDF-overlap init (ablation switch)
    "seed": 42,
}


class DualEncoder:
    """Two-tower retriever: query = candidate resume, doc = job posting."""

    name = "dual-encoder"

    def __init__(self, **overrides):
        self.cfg = {**ARCH, **overrides}
        self.vocab: list[str] = []
        self.vocab_idx: dict[str, int] = {}
        self.idf: dict[str, float] = {}
        self.idf_default = 1.0
        rng = random.Random(self.cfg["seed"])
        v0, k = 1, self.cfg["embed_dim"]  # vocab grows at fit(); init shape (1, k)
        self.W_q = [[rng.gauss(0, 1 / math.sqrt(k)) for _ in range(k)] for _ in range(v0)]
        self.W_j = [[rng.gauss(0, 1 / math.sqrt(k)) for _ in range(k)] for _ in range(v0)]
        self._job_vec_cache: dict[str, list[float]] = {}
        self.trained = False

    # -- vocabulary ----------------------------------------------------------
    def fit_vocab(self, jobs: list[JobRecord], candidates: list[CandidateProfile]) -> list[str]:
        """Corpus vocabulary over (field:value) terms, sorted for determinism."""
        terms: set[str] = set()
        for j in jobs:
            terms.update(f"{f}:{v}" for f, v in job_embedding_fields(j))
        for c in candidates:
            terms.update(f"{f}:{v}" for f, v in candidate_embedding_fields(c))
        self.vocab = sorted(terms)
        self.vocab_idx = {t: i for i, t in enumerate(self.vocab)}
        return self.vocab

    def fit_idf(self, jobs: list[JobRecord]) -> dict[str, float]:
        """Smoothed IDF over the value of each term, counted on the job side.
        Downweights values that appear everywhere (english, git)."""
        from collections import Counter

        df: Counter[str] = Counter()
        for j in jobs:
            for _f, v in job_embedding_fields(j):
                df[v] += 1
        n = max(len(jobs), 1)
        idf_by_value = {v: math.log((n + 1) / (c + 1)) + 1.0 for v, c in df.items()}
        self.idf = {term: idf_by_value.get(term.split(":", 1)[1],
                                           math.log(n + 1) + 1.0)
                    for term in self.vocab}
        self.idf_default = math.log(n + 1) + 1.0  # unseen = maximally rare
        return self.idf

    # -- dense encoding ---------------------------------------------------------
    def _dense(self, counter: dict[str, int]) -> list[float]:
        """Term counter → dense vocab-length vector: count × IDF, L2-normalized.
        Terms outside the fitted vocabulary are dropped (no signal was trained
        for them — the honest behavior for live-snapshot rows at serve time)."""
        v = [0.0] * len(self.vocab)
        for term, w in counter.items():
            i = self.vocab_idx.get(term)
            if i is not None:
                v[i] = w * self.idf.get(term, self.idf_default)
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def encode_candidate(self, candidate: CandidateProfile) -> list[float]:
        return self._dense(field_counter(candidate_embedding_fields(candidate)))

    def encode_job(self, job: JobRecord) -> list[float]:
        return self._dense(field_counter(job_embedding_fields(job)))

    # -- towers ---------------------------------------------------------------
    def _tower(self, x: list[float], W: list[list[float]]) -> list[float]:
        """Dense vocab vector × (V×k) matrix → K-dim embedding, L2-normalized.
        Pure Python — the serving path and the numpy-free JSON runtime use this
        exact code, so train and serve cannot drift apart."""
        k = self.cfg["embed_dim"]
        # W is (V, k); a pre-fit call (V=1) with a longer dense vector means
        # fit_vocab was skipped — encode as zeros rather than crash.
        out = [0.0] * k
        for i, val in enumerate(x):
            if val and i < len(W):
                row = W[i]
                for j in range(k):
                    out[j] += val * row[j]
        norm = math.sqrt(sum(t * t for t in out)) or 1.0
        return [t / norm for t in out]

    def embed_candidate(self, candidate: CandidateProfile) -> list[float]:
        return self._tower(self.encode_candidate(candidate), self.W_q)

    def embed_job(self, job: JobRecord) -> list[float]:
        key = job.job_id
        if key not in self._job_vec_cache:
            self._job_vec_cache[key] = self._tower(self.encode_job(job), self.W_j)
        return self._job_vec_cache[key]

    # -- scoring / ranking ------------------------------------------------------
    def score(self, candidate: CandidateProfile, job: JobRecord) -> float:
        q = self.embed_candidate(candidate)
        j = self.embed_job(job)
        return sum(a * b for a, b in zip(q, j, strict=True))

    def rank(self, jobs: list[JobRecord], candidate: CandidateProfile, top_k: int = 10) -> list[str]:
        # candidate-first arg order matches the Phase-2 model interface
        scored = [(self.score(candidate, job), job.job_id) for job in jobs]
        scored.sort(key=lambda t: (-t[0], t[1]))
        return [jid for _s, jid in scored[:top_k]]

    def retrieve(self, candidate: CandidateProfile, jobs: list[JobRecord],
                 top_n: int = 150) -> list[tuple[str, float]]:
        """Stage-1 API for two-stage serving: [(job_id, cosine)] desc.
        Default depth 150 = ~0.96 retrieval recall (measured, seed 42); past
        this the two-stage pipeline's nDCG saturates (150→200 is flat)."""
        q = self.embed_candidate(candidate)
        out = []
        for job in jobs:
            j = self.embed_job(job)
            out.append((job.job_id, sum(a * b for a, b in zip(q, j, strict=True))))
        out.sort(key=lambda t: (-t[1], t[0]))
        return out[:top_n]

    # -- training ----------------------------------------------------------------
    def fit(self, jobs: list[JobRecord], candidates: list[CandidateProfile],
            labels: list[tuple[str, str, int]], verbose: bool = False) -> dict:
        """Masked full-corpus contrastive training (see module docstring)."""
        import numpy as np

        self.fit_vocab(jobs, candidates)
        self.fit_idf(jobs)
        self._job_vec_cache.clear()

        rel_jobs: dict[str, set[str]] = {}
        for cid, jid, lab in labels:
            if lab >= 1:
                rel_jobs.setdefault(cid, set()).add(jid)
        cand_by_id = {c.candidate_id: c for c in candidates}
        job_by_id = {j.job_id: j for j in jobs}
        all_labeled = [cid for cid in cand_by_id if rel_jobs.get(cid)]
        if not all_labeled:
            raise ValueError("no labeled candidates — cannot train dual-encoder")
        # early-stopping split carved OUT OF TRAINING DATA (never the eval
        # split the offline metrics read — that one stays untouched)
        rng_split = random.Random(self.cfg["seed"] + 2)
        shuffled = sorted(all_labeled)
        rng_split.shuffle(shuffled)
        n_val = max(1, int(len(shuffled) * self.cfg["val_frac"]))
        val_ids = set(shuffled[:n_val])
        cids = [cid for cid in shuffled if cid not in val_ids]

        # JL init: SAME random projection for both towers → epoch-0 cosine ≈
        # IDF-weighted feature overlap (a BM25-strength start).
        rng = random.Random(self.cfg["seed"])
        v, k = len(self.vocab), self.cfg["embed_dim"]
        W = np.array([[rng.gauss(0, 1 / math.sqrt(k)) for _ in range(k)] for _ in range(v)])
        Wq = W.copy()
        Wj = W.copy()
        W_init_q, W_init_j = Wq.copy(), Wj.copy()

        # pre-encode inputs once (they never change during training)
        cand_rows = {cid: np.array(self.encode_candidate(c)) for cid, c in cand_by_id.items()}
        J_all = np.stack([np.array(self.encode_job(j)) for j in jobs])     # (N, V)
        job_ids = list(job_by_id)
        job_pos = {jid: i for i, jid in enumerate(job_ids)}
        rel_mask = np.zeros((len(cids), len(job_ids)), dtype=bool)
        for r, cid in enumerate(cids):
            for jid in rel_jobs[cid]:
                if jid in job_pos:
                    rel_mask[r, job_pos[jid]] = True

        rng = random.Random(self.cfg["seed"] + 1)
        lr = self.cfg["lr"]
        history = []
        best_val = -1.0
        best_Wq, best_Wj = Wq.copy(), Wj.copy()
        best_epoch = 0
        val_cands = [cand_by_id[cid] for cid in sorted(val_ids)]
        val_rel = {cid: rel_jobs[cid] for cid in val_ids}

        def _val_ndcg() -> float:
            """nDCG@10 on the validation slice — early-stop signal only."""
            from rolerank_core.metrics import evaluate

            rankings = {c.candidate_id: self.rank(jobs, c, top_k=10) for c in val_cands}
            return evaluate(rankings, val_rel, k=10)["ndcg@10"]

        n_epochs = self.cfg["epochs"] if self.cfg["train_towers"] else 0
        for epoch in range(n_epochs):
            rng.shuffle(cids)
            losses = []
            for start in range(0, len(cids), self.cfg["batch_size"]):
                batch = cids[start:start + self.cfg["batch_size"]]
                if not batch:
                    continue
                rows: list[tuple[str, str]] = []
                for cid in batch:
                    for jid in rng.sample(sorted(rel_jobs[cid]),
                                           min(self.cfg["pos_per_cand"], len(rel_jobs[cid]))):
                        rows.append((cid, jid))
                if not rows:
                    continue

                Q = np.stack([cand_rows[cid] @ Wq for cid, _ in rows])     # (P, k)
                J = J_all @ Wj                                             # (N, k)
                Q = Q / (np.linalg.norm(Q, axis=1, keepdims=True) + 1e-9)
                J = J / (np.linalg.norm(J, axis=1, keepdims=True) + 1e-9)
                logits = Q @ J.T / self.cfg["temp"]                        # (P, N)
                target = np.array([job_pos[jid] for _cid, jid in rows])

                # mask each row's other positives out of the denominator,
                # keeping the target's true logit
                neg_inf = -1e9
                cid_to_r = {cid: r for r, cid in enumerate(cids)}
                tgt_logits = logits[np.arange(len(target)), target].copy()
                for p, (cid, _jid) in enumerate(rows):
                    logits[p, rel_mask[cid_to_r[cid]]] = neg_inf
                logits[np.arange(len(target)), target] = tgt_logits

                # softmax + NLL
                logits = logits - logits.max(axis=1, keepdims=True)
                exp = np.exp(logits)
                softmax = exp / exp.sum(axis=1, keepdims=True)
                nll = -np.log(softmax[np.arange(len(target)), target] + 1e-12)
                losses.append(float(nll.mean()))

                # grads
                softmax[np.arange(len(target)), target] -= 1.0
                dlogits = softmax / len(rows)                              # (P, N)
                dQ = (dlogits @ J) / self.cfg["temp"]                      # (P, k)
                dJ = (dlogits.T @ Q) / self.cfg["temp"]                    # (N, k)
                for r, (cid, _jid) in enumerate(rows):
                    x = cand_rows[cid]
                    nz = np.nonzero(x)[0]
                    Wq[nz] -= lr * np.outer(x[nz], dQ[r])
                nz_jobs = np.nonzero(dJ.any(axis=1))[0]
                for n_idx in nz_jobs:
                    x = J_all[n_idx]
                    nz = np.nonzero(x)[0]
                    Wj[nz] -= lr * np.outer(x[nz], dJ[n_idx])
            lr *= self.cfg["lr_decay"]
            self.W_q = Wq.tolist()
            self.W_j = Wj.tolist()
            epoch_loss = sum(losses) / max(len(losses), 1)
            if verbose:
                print(f"epoch {epoch + 1}/{self.cfg['epochs']} loss {epoch_loss:.4f}")
            history.append(epoch_loss)
            # early stopping: keep the epoch with the best validation nDCG@10
            self._job_vec_cache.clear()
            v = _val_ndcg()
            if v > best_val:
                best_val, best_epoch = v, epoch + 1
                best_Wq, best_Wj = Wq.copy(), Wj.copy()
        if not self.cfg["train_towers"]:
            # ablation switch: stay at the JL/IDF-overlap init exactly
            best_Wq, best_Wj = W_init_q, W_init_j
            best_epoch = 0
        best_val = _val_ndcg()
        self.W_q = best_Wq.tolist()
        self.W_j = best_Wj.tolist()
        self.trained = True
        self._job_vec_cache.clear()
        return {"epochs": n_epochs, "best_epoch": best_epoch,
                "val_ndcg@10": round(best_val, 4),
                "final_loss": history[-1] if history else None,
                "vocab": len(self.vocab)}

    # -- persistence -------------------------------------------------------------
    def to_json(self) -> dict:
        """Plain-JSON artifact: config + vocab + idf + both weight matrices.
        Servable by apps/api with ZERO ml deps (loads as nested lists;
        scoring is the pure-Python _tower path)."""

        def _round(m: list[list[float]]) -> list[list[float]]:
            return [[round(x, 5) for x in row] for row in m]

        return {
            "model": self.name,
            "arch": self.cfg,
            "vocab": self.vocab,
            "idf": {t: round(w, 5) for t, w in self.idf.items()},
            "idf_default": round(self.idf_default, 5),
            "W_q": _round(self.W_q),
            "W_j": _round(self.W_j),
            "feature_version": 1,
        }

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_json()), encoding="utf-8")
        return path

    @classmethod
    def from_json(cls, data: dict) -> DualEncoder:
        m = cls(**data["arch"])
        m.vocab = data["vocab"]
        m.vocab_idx = {t: i for i, t in enumerate(m.vocab)}
        m.idf = data.get("idf", {})
        m.idf_default = data.get("idf_default", 1.0)
        m.W_q = data["W_q"]
        m.W_j = data["W_j"]
        m.trained = True
        return m

    @classmethod
    def load(cls, path: Path) -> DualEncoder:
        return cls.from_json(json.loads(Path(path).read_text(encoding="utf-8")))
