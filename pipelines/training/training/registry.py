"""Model registry: models/registry.json is the single source of truth.

Append-only by policy (docs/MLOPS.md §4): promoting v(n+1) never deletes v(n);
`champion` is a pointer that rollback re-points. The file is committed, so
`git log models/registry.json` is the promotion history.
"""

from __future__ import annotations

import json
from pathlib import Path

from rolerank_core.schemas import utcnow

STAGES = ("staging", "champion", "retired")


class Registry:
    def __init__(self, path: Path):
        self.path = Path(path)
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.data = {"models": [], "champion": None}

    # -- read --
    def get(self, name: str) -> dict | None:
        return next((m for m in self.data["models"] if m["name"] == name), None)

    @property
    def champion(self) -> dict | None:
        return self.get(self.data["champion"]) if self.data.get("champion") else None

    def versions(self) -> list[dict]:
        return list(self.data["models"])

    # -- write --
    def register(self, name: str, version: int, metrics: dict, params: dict,
                 data_fingerprint: dict, stage: str = "staging", notes: str = "") -> dict:
        if stage not in STAGES:
            raise ValueError(f"stage must be one of {STAGES}")
        if self.get(name) and any(m["version"] == version for m in self.data["models"]):
            raise ValueError(f"{name} v{version} already registered")
        entry = {
            "name": name,
            "version": version,
            "stage": stage,
            "metrics": metrics,
            "params": params,
            "data_fingerprint": data_fingerprint,
            "registered_at": utcnow().isoformat(),
            "notes": notes,
        }
        self.data["models"].append(entry)
        return entry

    def promote(self, name: str, to_stage: str) -> dict:
        m = self.get(name)
        if m is None:
            raise KeyError(f"unknown model {name}")
        if to_stage not in STAGES:
            raise ValueError(f"stage must be one of {STAGES}")
        _old, m["stage"] = m["stage"], to_stage
        if to_stage == "champion":
            previous = self.champion if self.data["champion"] != name else None
            if previous and previous["name"] != name:
                previous["stage"] = "retired"
            self.data["champion"] = name
        return m

    def rollback_champion(self) -> str | None:
        """Point champion back to the most recent retired model. Returns its name."""
        retired = sorted(
            (m for m in self.data["models"] if m["stage"] == "retired"),
            key=lambda m: m["registered_at"],
        )
        if not retired:
            return None
        target = retired[-1]
        cur = self.champion
        if cur:
            cur["stage"] = "retired"
        target["stage"] = "champion"
        self.data["champion"] = target["name"]
        return target["name"]

    def save(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, default=str), encoding="utf-8")
        return self.path
