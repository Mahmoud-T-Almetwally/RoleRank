"""Training CLI: `python -m training.cli train [--data-dir D] [--gate] [--rollback]`."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser(prog="rolerank-training")
    sub = ap.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("train", help="Run experiment + (optionally) promotion gate")
    t.add_argument("--data-dir", default="data/fixtures", type=Path)
    t.add_argument("--reports-dir", default="reports", type=Path)
    t.add_argument("--registry", default="models/registry.json", type=Path)
    t.add_argument("--models-dir", default="models", type=Path,
                   help="where exported JSON serving artifacts are written")
    t.add_argument("--gate", action="store_true", help="apply promotion gate (register best model)")
    t.add_argument("--seed", type=int, default=42)
    t.add_argument("--fast", action="store_true",
                   help="baselines only (skip Phase-3/4 ML training) — CI smoke path")

    d = sub.add_parser("drift", help="PSI drift check fixture vs live jobs")
    d.add_argument("--baseline", default="data/fixtures/jobs.jsonl", type=Path)
    d.add_argument("--current", default="data/live/live_jobs.jsonl", type=Path,
                   help="live corpus; default = committed snapshot (data/live/SNAPSHOT.md)")

    rb = sub.add_parser("rollback", help="Re-point champion to the previous model")
    rb.add_argument("--registry", default="models/registry.json", type=Path)

    args = ap.parse_args()
    if args.cmd == "train":
        from .experiments import run_experiment
        from .promotion import promote_candidate
        from .registry import Registry

        run = run_experiment(args.data_dir, args.reports_dir / "runs", seed=args.seed,
                             models_dir=args.models_dir, train_ml=not args.fast)
        print(json.dumps(run["results"], indent=2))
        # reports/metrics.json: what `make report` and the README table read —
        # metrics from code, not prose (docs/DECISIONS.md #5)
        args.reports_dir.mkdir(parents=True, exist_ok=True)
        (args.reports_dir / "metrics.json").write_text(
            json.dumps({"run_id": run["run_id"], "seed": args.seed,
                        "data": run["data"], "results": run["results"],
                        "training_info": run.get("training_info", {}),
                        "artifacts": run.get("artifacts", {})}, indent=2),
            encoding="utf-8")
        if args.gate:
            reg = Registry(args.registry)
            fingerprint = run["data"]

            # Phase 3 gate: the dual-encoder must beat BM25 (its direct
            # predecessor as a retriever) to register at stage=staging —
            # docs/PLAN.md exit criterion. Judged on the SAME run's split.
            if "dual-encoder" in run["results"]:
                de_m = run["results"]["dual-encoder"]
                bm25_m = run["results"]["bm25"]
                passed = de_m["ndcg@10"] > bm25_m["ndcg@10"]
                version = 1 + max(
                    (m["version"] for m in reg.versions() if m["name"] == "dual-encoder-fixture"),
                    default=0)
                entry = reg.register(
                    "dual-encoder-fixture", version, de_m,
                    params={"seed": args.seed, **run.get("training_info", {}).get("dual-encoder", {})},
                    data_fingerprint=fingerprint,
                    stage="staging" if passed else "retired",
                    notes=(f"Phase-3 retriever vs BM25 on the same split: "
                           f"{de_m['ndcg@10']:.4f} vs {bm25_m['ndcg@10']:.4f} → "
                           f"{'PASS (staging)' if passed else 'FAIL (retired)'}"),
                )
                entry["gate"] = {
                    "decision": "promote-to-staging" if passed else "reject",
                    "metric": "ndcg@10", "baseline": "bm25",
                    "baseline_value": bm25_m["ndcg@10"], "delta": round(de_m["ndcg@10"] - bm25_m["ndcg@10"], 4),
                    "promoted": passed,
                }
                print(json.dumps({"phase3_gate": entry["gate"]}, indent=2))

            # Phase 4 gate: the two-stage pipeline (retrieval → LTR) vs the
            # overall champion on nDCG@10, MIN_DELTA rule — the classic gate.
            if "two-stage" in run["results"]:
                best_name = "two-stage"
                version = 1 + max(
                    (m["version"] for m in reg.versions() if m["name"] == "two-stage-fixture"),
                    default=0)
                out = promote_candidate(
                    reg, name=f"{best_name}-fixture", version=version,
                    metrics=run["results"][best_name],
                    params={"seed": args.seed,
                            **{k: v for k, v in run.get("training_info", {}).get("ltr", {}).items()
                               if isinstance(v, (int, float, str))},
                            "retrieval": "dual-encoder", "ranker": "lightgbm-lambdarank"},
                    data_fingerprint=fingerprint,
                    notes=f"Phase-4 two-stage (dual-encoder top-50 → LightGBM LTR); "
                          f"corpus: {fingerprint['jobs']} jobs / {fingerprint['candidates']} candidates",
                )
                reg.save()
                print(json.dumps({"phase4_gate": {f"two-stage-fixture v{version}": out["decision"]}},
                                 indent=2))
    elif args.cmd == "drift":
        from rolerank_core.schemas import JobRecord

        from .drift import check_drift

        def read_jobs(p: Path) -> list[JobRecord]:
            if not p.exists():
                print(json.dumps({"error": f"missing {p}", "hint": "run ingestion first"}))
                raise SystemExit(1)
            with open(p, encoding="utf-8") as f:
                return [JobRecord(**json.loads(line)) for line in f if line.strip()]

        print(json.dumps(check_drift(read_jobs(args.baseline), read_jobs(args.current)), indent=2))
    elif args.cmd == "rollback":
        from .registry import Registry

        reg = Registry(args.registry)
        target = reg.rollback_champion()
        reg.save()
        print(json.dumps({"rolled_back_to": target or "nothing to roll back to"}))


if __name__ == "__main__":
    main()
