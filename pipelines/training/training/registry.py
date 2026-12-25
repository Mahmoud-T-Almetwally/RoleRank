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
    def get(self, name: str, version: int | None = None) -> dict | None:
        for m in self.data["models"]:
            if m["name"] == name and (version is None or m["version"] == version):
                return m
        return None

    @property
    def champion(self) -> dict | None:
        name = self.data.get("champion")
        if not name:
            return None
        # among same-name versions, the champion is the entry holding the stage
        return next(
            (m for m in self.data["models"] if m["name"] == name and m["stage"] == "champion"),
            None,
        )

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

    def promote(self, name: str, to_stage: str, version: int | None = None) -> dict:
        """Promote one entry (by name, and version when several share a name).
        Promoting to champion retires EVERY other champion entry — same-name
        re-baselines (v1 → v2 on new data) must not leave two champions."""
        if to_stage not in STAGES:
            raise ValueError(f"stage must be one of {STAGES}")
        matches = [m for m in self.data["models"] if m["name"] == name]
        if version is not None:
            matches = [m for m in matches if m["version"] == version]
        if not matches:
            raise KeyError(f"unknown model {name} v{version}")
        m = matches[0]
        _old, m["stage"] = m["stage"], to_stage
        if to_stage == "champion":
            for other in self.data["models"]:
                if other is not m and other["stage"] == "champion":
                    other["stage"] = "retired"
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
