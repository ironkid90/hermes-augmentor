"""Token-budgeted context, checkpoints, and crash-safe handoff snapshots."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Callable

from .resilience import atomic_write, load_json


class ContextError(ValueError):
    pass


def estimate_tokens(value: Any) -> int:
    """Conservative provider-independent token estimate."""
    if isinstance(value, str):
        return max(1, (len(value) + 3) // 4)
    if isinstance(value, dict):
        return sum(estimate_tokens(k) + estimate_tokens(v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return sum(estimate_tokens(v) for v in value)
    return estimate_tokens(str(value))


class ContextManager:
    def __init__(self, budget: int, *, reserve: int = 256, token_counter: Callable[[Any], int] = estimate_tokens):
        if int(budget) <= 0 or int(reserve) < 0 or int(reserve) >= int(budget):
            raise ContextError("budget must be positive and reserve must be smaller than budget")
        self.budget = int(budget)
        self.reserve = int(reserve)
        self.token_counter = token_counter

    @property
    def usable_budget(self) -> int:
        return self.budget - self.reserve

    def count(self, messages: list[dict]) -> int:
        return self.token_counter(messages)

    def compact(self, messages: list[dict], *, keep_system: bool = True) -> dict:
        """Keep system and newest messages while returning a deterministic summary."""
        if not isinstance(messages, list) or any(not isinstance(m, dict) for m in messages):
            raise ContextError("messages must be a list of objects")
        if self.count(messages) <= self.usable_budget:
            return {"messages": list(messages), "dropped": [], "summary": "", "compacted": False}
        system = [m for m in messages if keep_system and m.get("role") == "system"]
        rest = [m for m in messages if not (keep_system and m.get("role") == "system")]
        kept: list[dict] = []
        used = self.count(system)
        if used > self.usable_budget:
            raise ContextError("system context exceeds the usable token budget")
        for message in reversed(rest):
            cost = self.count(message)
            if used + cost > self.usable_budget:
                break
            kept.append(message)
            used += cost
        kept.reverse()
        dropped = rest[: max(0, len(rest) - len(kept))]
        summary_parts = []
        for item in dropped:
            text = str(item.get("content") or "").replace("\n", " ").strip()
            if text:
                summary_parts.append(f"{item.get('role', 'message')}: {text[:240]}")
        summary = "Prior context compacted. " + " | ".join(summary_parts[:12]) if summary_parts else "Prior context compacted."
        return {"messages": system + kept, "dropped": dropped, "summary": summary, "compacted": True}

    def checkpoint(self, path: str | Path, *, messages: list[dict], metadata: dict | None = None) -> dict:
        result = self.compact(messages)
        payload = {
            "version": 1, "created_at": time.time(), "budget": self.budget,
            "messages": result["messages"], "summary": result["summary"], "metadata": metadata or {},
        }
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        payload["sha256"] = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        atomic_write(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        return {"path": str(path), "tokens": self.count(result["messages"]), "compacted": result["compacted"], "sha256": payload["sha256"]}

    @staticmethod
    def load_checkpoint(path: str | Path) -> dict:
        value, error = load_json(path, default=None, quarantine=True)
        if error or not isinstance(value, dict) or not isinstance(value.get("messages"), list):
            raise ContextError(f"invalid checkpoint: {error or 'missing messages'}")
        return value

    def handoff_snapshot(self, path: str | Path, *, messages: list[dict], owner: str, next_action: str,
                         metadata: dict | None = None) -> dict:
        return self.checkpoint(path, messages=messages, metadata={
            **(metadata or {}), "owner": str(owner), "next_action": str(next_action), "handoff": True,
        })
