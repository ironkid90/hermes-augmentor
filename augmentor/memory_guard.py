"""Option-A memory boundary enforcement and redacted durable writes."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .evidence import redact
from .resilience import atomic_write, normalize_path


class MemoryBoundaryError(PermissionError):
    pass


PROFILE_POLICIES = {
    "dot-staging": {"provider": "local", "allow_external": False, "roots": ("memories", "plugin-data", "kanban")},
    "default": {"provider": "hindsight", "allow_external": True, "roots": ("memories", "plugin-data")},
    "hermes": {"provider": "hindsight", "allow_external": True, "roots": ("memories", "plugin-data")},
    "agent2": {"provider": "hindsight", "allow_external": True, "roots": ("memories", "plugin-data")},
}


def profile_name(profile_dir: str | os.PathLike) -> str:
    path = normalize_path(profile_dir)
    return "default" if path.name.lower() == "hermes" else path.name


class MemoryGuard:
    def __init__(self, profile_dir: str | os.PathLike, *, owner: str | None = None, ledger_path: str | os.PathLike | None = None):
        self.profile = normalize_path(profile_dir).resolve()
        self.ledger = normalize_path(ledger_path).resolve() if ledger_path else None
        # In multiplexed Hermes hosts the plugin process may receive a generic
        # home. The profile-scoped ledger is authoritative for memory ownership.
        if owner is None and self.ledger:
            parts = list(self.ledger.parts)
            try:
                idx = next(i for i, part in enumerate(parts) if part.casefold() == "profiles")
                if idx + 1 < len(parts):
                    scoped = Path(*parts[:idx + 2])
                    if scoped.exists():
                        self.profile = scoped.resolve()
            except (StopIteration, OSError, ValueError):
                pass
        self.owner = owner or profile_name(self.profile)
        self.policy = PROFILE_POLICIES.get(self.owner, PROFILE_POLICIES["default"])

    def allowed(self, target: str | os.PathLike) -> bool:
        path = normalize_path(target).resolve()
        if self.ledger and (path == self.ledger or self.ledger in path.parents):
            return True
        if self.profile not in path.parents and path != self.profile:
            return False
        rel = path.relative_to(self.profile)
        if not rel.parts:
            return False
        return rel.parts[0].lower() in {str(r).lower() for r in self.policy["roots"]}

    def assert_write(self, target: str | os.PathLike) -> Path:
        path = normalize_path(target).resolve()
        if not self.allowed(path):
            raise MemoryBoundaryError(f"cross-profile or unowned memory write blocked: {path}")
        return path

    def sanitize(self, value: Any) -> Any:
        if isinstance(value, str):
            return redact(value)
        if isinstance(value, list):
            return [self.sanitize(v) for v in value]
        if isinstance(value, dict):
            return {str(k): self.sanitize(v) for k, v in value.items()}
        return value

    def write_text(self, target: str | os.PathLike, text: str) -> Path:
        path = self.assert_write(target)
        atomic_write(path, self.sanitize(str(text)) + "\n")
        return path

    def write_json(self, target: str | os.PathLike, value: Any) -> Path:
        path = self.assert_write(target)
        atomic_write(path, json.dumps(self.sanitize(value), ensure_ascii=False, indent=2) + "\n")
        return path

    def status(self) -> dict:
        return {"owner": self.owner, "profile": str(self.profile), "provider": self.policy["provider"],
                "allow_external": bool(self.policy["allow_external"]), "ledger": str(self.ledger) if self.ledger else None}
