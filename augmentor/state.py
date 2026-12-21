"""Durable long-horizon ledger: plans, dependency-ordered steps, evidence, checkpoints.

SQLite, stdlib only. State survives crashes, timeouts and gateway restarts.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
import shutil
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, goal TEXT NOT NULL, root TEXT DEFAULT '', created_at REAL
);
CREATE TABLE IF NOT EXISTS steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL, seq INTEGER NOT NULL, title TEXT NOT NULL,
    scope_json TEXT DEFAULT '[]', needs_json TEXT DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    evidence_json TEXT DEFAULT '[]', note TEXT DEFAULT '',
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS checkpoints (
    id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, step_id INTEGER,
    note TEXT, created_at REAL
);
"""


class Ledger:
    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.recovered_from = None
        try:
            self.db = sqlite3.connect(str(self.path))
            if self.path.exists() and self.db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("integrity_check failed")
        except sqlite3.DatabaseError:
            try:
                self.db.close()
            except Exception:
                pass
            try:
                if self.path.exists():
                    quarantine = self.path.with_name(f"{self.path.name}.corrupt-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}")
                    shutil.copy2(self.path, quarantine)
                    self.recovered_from = str(quarantine)
                    self.path.unlink()
            except OSError:
                pass
            self.db = sqlite3.connect(str(self.path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(_SCHEMA)
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    # ------------------------------------------------------------------ plans

    def create(self, goal: str, steps: list, root: str = "", project_id: str | None = None) -> str:
        goal = str(goal or "").strip()
        if not goal:
            raise ValueError("goal is required")
        if not isinstance(steps, list) or not steps:
            raise ValueError("steps must be a non-empty list")
        pid = project_id or uuid.uuid4().hex[:12]
        now = time.time()
        self.db.execute("INSERT INTO projects(id, goal, root, created_at) VALUES (?,?,?,?)",
                        (pid, goal, str(root or ""), now))
        for seq, step in enumerate(steps, 1):
            self.db.execute(
                "INSERT INTO steps(project_id, seq, title, scope_json, needs_json, status, updated_at)"
                " VALUES (?,?,?,?,?,'pending',?)",
                (pid, seq, str(step["title"]), json.dumps(step.get("scope") or []),
                 json.dumps(step.get("needs") or []), now),
            )
        self.db.commit()
        return pid

    def _step(self, row) -> dict:
        d = dict(row)
        return {
            "id": d["id"], "project_id": d["project_id"], "seq": d["seq"], "title": d["title"],
            "scope": json.loads(d["scope_json"] or "[]"), "needs": json.loads(d["needs_json"] or "[]"),
            "status": d["status"], "attempts": d["attempts"],
            "evidence": json.loads(d["evidence_json"] or "[]"), "note": d["note"],
            "updated_at": d["updated_at"],
        }

    def steps(self, project_id: str) -> list[dict]:
        rows = self.db.execute("SELECT * FROM steps WHERE project_id=? ORDER BY seq", (project_id,)).fetchall()
        return [self._step(r) for r in rows]

    def _needs_done(self, project_id: str, needs: list) -> bool:
        by_seq = {s["seq"]: s for s in self.steps(project_id)}
        for need in needs:
            target = by_seq.get(need) if isinstance(need, int) else next(
                (s for s in by_seq.values() if s["title"] == need), None)
            if target is None or target["status"] != "done":
                return False
        return True

    def next_ready(self, project_id: str) -> dict | None:
        """First pending step whose dependencies are done; a running step is returned first."""
        steps = self.steps(project_id)
        for s in steps:
            if s["status"] == "running":
                return s
        for s in steps:
            if s["status"] == "pending" and self._needs_done(project_id, s["needs"]):
                return s
        return None

    def start(self, step_id: int) -> bool:
        cur = self.db.execute("UPDATE steps SET status='running', updated_at=? WHERE id=? AND status='pending'",
                              (time.time(), step_id))
        self.db.commit()
        return cur.rowcount == 1

    def complete(self, step_id: int, evidence: list) -> tuple[bool, str]:
        """Only verified evidence (command + exit 0) may move a step to done."""
        from .evidence import verify_records

        ok, reasons = verify_records(evidence)
        if not ok:
            return False, "evidence rejected: " + "; ".join(reasons[:3])
        cur = self.db.execute(
            "UPDATE steps SET status='done', evidence_json=?, updated_at=? WHERE id=? AND status IN ('pending','running')",
            (json.dumps(evidence), time.time(), step_id),
        )
        self.db.commit()
        return (True, "done") if cur.rowcount == 1 else (False, "step not found or already done")

    def fail(self, step_id: int, note: str = "", max_attempts: int = 2) -> dict:
        """Record a failed attempt; bounded retries then block the step for escalation."""
        row = self.db.execute("SELECT * FROM steps WHERE id=?", (step_id,)).fetchone()
        if row is None:
            return {"ok": False, "reason": "step not found"}
        attempts = int(row["attempts"]) + 1
        status = "blocked" if attempts >= int(max_attempts) else "pending"
        self.db.execute("UPDATE steps SET status=?, attempts=?, note=?, updated_at=? WHERE id=?",
                        (status, attempts, str(note or "")[:500], time.time(), step_id))
        self.db.commit()
        return {"ok": True, "attempts": attempts, "status": status, "verdict": "retry" if status == "pending" else "escalate"}

    def checkpoint(self, project_id: str, note: str, step_id: int | None = None) -> None:
        self.db.execute("INSERT INTO checkpoints(project_id, step_id, note, created_at) VALUES (?,?,?,?)",
                        (project_id, step_id, str(note or "")[:500], time.time()))
        self.db.commit()

    def snapshot(self, project_id: str | None = None) -> dict:
        if project_id is None:
            rows = self.db.execute("SELECT id, goal, created_at FROM projects ORDER BY created_at DESC LIMIT 20").fetchall()
            return {"projects": [dict(r) for r in rows]}
        proj = self.db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if proj is None:
            return {"error": "unknown project"}
        steps = self.steps(project_id)
        counts: dict[str, int] = {}
        for s in steps:
            counts[s["status"]] = counts.get(s["status"], 0) + 1
        return {
            "project": dict(proj), "counts": counts,
            "steps": [{k: s[k] for k in ("id", "seq", "title", "status", "attempts", "scope", "needs")} for s in steps],
            "next": (self.next_ready(project_id) or {}).get("title"),
            "remaining": [s["title"] for s in steps if s["status"] != "done"],
        }
