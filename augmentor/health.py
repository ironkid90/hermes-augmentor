"""Per-model health book and circuit breaker for Hermes Augmentor (stdlib only)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .resilience import atomic_write, load_json

FAIL_THRESHOLD = 3
COOLDOWN_SECONDS = 300.0


def classify(status: int, body: str = "") -> str:
    """Classify an HTTP outcome so local routing bugs never look like upstream outages."""
    s = int(status or 0)
    b = str(body or "").lower()
    if s == 200:
        return "ok"
    if s in (401, 403):
        return "credential"
    if s == 429:
        return "rate_limit"
    if s in (502, 503, 504):
        return "upstream_unavailable"
    if s == 404:
        if "/v1/v1" in b or "v1/v1" in b:
            return "local_routing_duplicate_v1"
        if "/chat/completions" in b and "/v1/" not in b:
            return "local_routing_missing_v1"
        return "route_not_found"
    if s == 400:
        return "bad_request"
    if s == 0:
        return "unreachable"
    return "http_error"


class HealthBook:
    """JSON-backed breaker state per model: closed -> open (after N failures) -> half-open."""

    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)

    def _load(self) -> dict:
        data, _ = load_json(self.path, default={})
        return data if isinstance(data, dict) else {}

    def _save(self, data: dict) -> None:
        atomic_write(self.path, json.dumps(data, indent=2, sort_keys=True) + "\n")

    def record(self, model: str, status: int, error_kind: str | None = None, now: float | None = None) -> dict:
        """Record one outcome and return the updated entry."""
        now = time.time() if now is None else now
        data = self._load()
        entry = data.setdefault(model, {
            "state": "closed", "consecutive_failures": 0, "opened_at": None,
            "last_status": None, "last_kind": None, "last_at": None, "total": 0, "failures": 0,
        })
        kind = error_kind or classify(status)
        entry["total"] = int(entry.get("total", 0)) + 1
        entry["last_status"] = int(status)
        entry["last_kind"] = kind
        entry["last_at"] = now
        if kind == "ok":
            entry["consecutive_failures"] = 0
            entry["state"] = "closed"
            entry["opened_at"] = None
        else:
            entry["failures"] = int(entry.get("failures", 0)) + 1
            entry["consecutive_failures"] = int(entry.get("consecutive_failures", 0)) + 1
            if entry["consecutive_failures"] >= FAIL_THRESHOLD:
                entry["state"] = "open"
                entry["opened_at"] = now
        data[model] = entry
        self._save(data)
        return entry

    def available(self, model: str, now: float | None = None) -> bool:
        """Closed -> available; open -> available again as half-open after the cooldown."""
        now = time.time() if now is None else now
        entry = self._load().get(model)
        if not entry:
            return True
        if entry.get("state") != "open":
            return True
        opened = float(entry.get("opened_at") or 0)
        if now - opened >= COOLDOWN_SECONDS:
            data = self._load()
            data[model]["state"] = "half_open"
            self._save(data)
            return True
        return False

    def snapshot(self) -> dict:
        return self._load()
