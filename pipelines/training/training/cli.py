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
    t.add_argument("--gate", action="store_true", help="apply promotion gate (register best model)")
    t.add_argument("--seed", type=int, default=42)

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

        run = run_experiment(args.data_dir, args.reports_dir / "runs", seed=args.seed)
        print(json.dumps(run["results"], indent=2))
        # reports/metrics.json: what `make report` and the README table read —
        # metrics from code, not prose (docs/DECISIONS.md #5)
        args.reports_dir.mkdir(parents=True, exist_ok=True)
        (args.reports_dir / "metrics.json").write_text(
            json.dumps({"run_id": run["run_id"], "seed": args.seed,
                        "data": run["data"], "results": run["results"]}, indent=2),
            encoding="utf-8")
        if args.gate:
            best_name = max(run["results"], key=lambda m: run["results"][m]["ndcg@10"])
            reg = Registry(args.registry)
            model_name = f"{best_name}-fixture"
            # append-only: same-name re-registration bumps the version
            version = 1 + max(
                (m["version"] for m in reg.versions() if m["name"] == model_name), default=0)
            fingerprint = run["data"]
            out = promote_candidate(
                reg, name=model_name, version=version,
                metrics=run["results"][best_name], params={"seed": args.seed},
                data_fingerprint=fingerprint,
                notes=f"baseline on fixture corpus (see docs/PLAN.md); "
                      f"corpus: {fingerprint['jobs']} jobs / {fingerprint['candidates']} candidates",
            )
            reg.save()
            print(json.dumps({"gated_model": f"{model_name} v{version}", **out["decision"],
                              "registry": str(args.registry)}, indent=2))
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
