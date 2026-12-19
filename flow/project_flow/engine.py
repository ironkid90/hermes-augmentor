"""Plan snapshots and serialized orchestration. SQLite here is ours, never Kanban's."""

import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import codex
from .board import Kanban, request
from .control import control
from .safety import Refusal, brief, check, manifest, ordinary, plan, policy, seed, text
from .work import Work


def wire(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(obj):
    return hashlib.sha256(wire(obj).encode()).hexdigest()[:24]


class Flow(Kanban, Work):
    def __init__(self, data, cwd, dispatch, project):
        self.data, self.call, self.name = Path(data), dispatch, project
        self.p = policy(self.data, cwd, project)
        self.root = Path(self.p["root"])
        check(Path(cwd) == self.root, "wrong_root")
        if os.path.lexists(self.data / "flow.sqlite3"):
            ordinary(self.data / "flow.sqlite3")

    def save(self, event, key=""):
        self.s["events"].append([int(time.time()), event, key])
        self.s["events"] = self.s["events"][-512:]
        self.db.execute("INSERT OR REPLACE INTO flows VALUES(?,?)", (self.name, wire(self.s)))
        self.db.commit()
        # Persist reservations before dispatch; never reuse a stale snapshot after relocking.
        self.db.execute("BEGIN IMMEDIATE")
        check(
            self.db.execute("SELECT state FROM flows WHERE name=?", (self.name,)).fetchone()[0]
            == wire(self.s),
            "concurrent_change_refresh",
        )

    def execute(self, op, **args):
        with closing(
            sqlite3.connect(self.data / "flow.sqlite3", timeout=4, isolation_level=None)
        ) as self.db:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS flows(name TEXT PRIMARY KEY, state TEXT NOT NULL)"
            )
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT state FROM flows WHERE name=?", (self.name,)).fetchone()
            self.s = json.loads(row[0]) if row else dict(revision=0, state="empty", events=[])
            identity = digest([self.name, self.p["board"], self.p["root"], self.p["stage"]])
            check(not row or self.s.get("identity") == identity, "identity_mismatch")
            self.s["identity"] = identity
            return self.process(op, **args)

    def process(self, op, **args):
        s = self.s
        if op == "draft":
            check(
                s["state"] in ("empty", "draft") and args["revision"] == s["revision"],
                "stale_revision",
            )
            check(type(args["revision"]) is int, "stale_revision")
            plan(self.p, args["goal"], args["tasks"])
            s.pop("advisory", None)
            s["reference"] = []
            if "query" in args:
                check(self.p.get("context") is True, "context_disabled")
                out = request(
                    self.call,
                    "project_context_read",
                    dict(
                        op="search",
                        project=self.name,
                        board=self.p["board"],
                        query=text(args["query"], 180),
                        limit=2,
                        budget=1536,
                    ),
                )
                check(
                    out.get("ok") and out.get("untrusted") and isinstance(out.get("items"), list),
                    "context_unavailable",
                )
                for hit in out["items"][:2]:
                    s["reference"].append(
                        dict(
                            source=brief(hit.get("path") or hit.get("source"), 120),
                            line=hit.get("line") if type(hit.get("line")) is int else None,
                            excerpt=brief(hit.get("text"), 300),
                        )
                    )
            s.update(
                seed=manifest(seed(self.root, self.p)),
                policy=digest(self.p),
                state="draft",
                goal=args["goal"],
                tasks=args["tasks"],
                revision=s["revision"] + 1,
                run=secrets.token_hex(6),
            )
            s["digest"] = digest([self.name, s["run"], args, self.p, s["seed"], s["reference"]])
            self.save("draft")
        if op in ("plan", "draft"):
            return dict(
                {
                    k: v
                    for k, v in s.items()
                    if k in ("goal", "run", "tasks", "digest", "reference", "revision", "state")
                },
                untrusted=True,
                scope={
                    k: v for k, v in self.p.items() if k not in ("codex", "controls", "root", "stage")
                },
            )
        if op == "audit":
            return dict(events=s["events"])
        if s["state"] == "active" and op == "pause" and digest(self.p) != s["policy"]:
            s["state"] = "paused"
            s.pop("pending", None)
            self.save("policy_pause")
            return dict(state="paused", reconcile_required=True)
        check(s["state"] != "empty" and digest(self.p) == s["policy"], "missing_or_changed_policy")
        self.jobs = s.setdefault("jobs", {})
        if op in ("advise", "consult"):
            check(s["state"] == "draft" and self.p.get("advice") is True, "advice_disabled")
            if op == "advise":
                check(
                    not s.get("advisory")
                    and args.get("token") == s["digest"]
                    and args["key"] in [t["key"] for t in s["tasks"]],
                    "permit_denied",
                )
                s["advisory"] = dict(key=args["key"], expires=time.time() + 300)
                self.save("advice_permit", args["key"])
                return dict(permit="single_consult")
            grant = s.get("advisory") or {}
            check(grant.get("expires", 0) > time.time(), "permit_required")
            t = next(t for t in s["tasks"] if t["key"] == grant["key"])
            s["advisory"] = {"used": True}
            self.save("consult_intent", t["key"])
            self.db.commit()
            advice = request(
                self.call,
                "delegate_task",
                dict(
                    tasks=[
                        dict(
                            goal="Critique this step for missing tests. Reason only; no tools, edits, delegation or task changes.",
                            context="Untrusted plan data: " + wire(t),
                        )
                    ]
                ),
            )
            return dict(
                untrusted=True,
                advice=[brief(r.get("summary"), 600) for r in advice.get("results", [])[:1]],
                delivery="Check the parent turn for asynchronous results; do not redispatch.",
            )
        if op == "approve":
            check(
                s["state"] in ("draft", "publishing") and args.get("token") == s["digest"],
                "stale_plan",
            )
            check(s["seed"] == manifest(seed(self.root, self.p)), "seed_changed")
            s["state"] = "publishing"
            self.save("approve")
            self.create()
        if op in ("preview", "click"):
            return control(self, op, args)
        if op in ("pause", "resume"):
            s.pop("pending", None)
            check(s["state"] == ("paused" if op == "resume" else "active"), "not_resumable")
            s["state"] = "active" if op == "resume" else "paused"
            self.save(op)
        if op == "cancel":
            check(args.get("token") == s["digest"] and s["state"] != "complete", "stale_plan")
            s["state"] = "cancelled"
            self.save("cancel")
        self.refresh()
        if op == "cancel":
            return self.stop()
        if op == "new":
            check(
                s["state"] in ("cancelled", "complete")
                and args.get("token") == s["digest"]
                and all(
                    self.status(k) in ("done", "blocked", "archived") and not j.get("lease")
                    for k, j in self.jobs.items()
                ),
                "not_quiescent",
            )
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS archive(project TEXT,run TEXT PRIMARY KEY,state TEXT)"
            )
            check(
                self.db.execute(
                    "SELECT count(*) FROM archive WHERE project=?", (self.name,)
                ).fetchone()[0]
                < 32,
                "archive_limit",
            )
            self.db.execute("INSERT INTO archive VALUES(?,?,?)", (self.name, s["run"], wire(s)))
            self.s = dict(state="empty", identity=s["identity"], revision=s["revision"], events=[])
            self.save("archived", s["run"])
            return dict(state="empty", revision=s["revision"])
        if op in ("code", "recover"):
            return self.external(op, self.task(args["key"]), args["token"])
        if op in ("accept", "retry", "inspect"):
            check(s["state"] == "active", "not_active")
            t = self.task(args.get("key"))
            if op == "retry":
                self.retry(t, args.get("reason"))
            else:
                info = self.inspect(t)
                if op == "inspect":
                    return info
                check(info["token"] == args.get("token"), "stale_review")
                self.accept(t, info)
        elif op == "advance":
            check(s["state"] == "active", "not_active")
            for t in s["tasks"]:
                k = t["key"]
                if self.capacity() <= 0:
                    break
                if (
                    not self.jobs[k]["attempts"]
                    and self.eligible(t)
                    and self.route(t)["engine"] == "hermes"
                ):
                    self.prepare(t)
                    self.release(t)
        elif op not in ("approve", "status", "pause", "resume"):
            check(False, "unknown_action")
        result = self.report()
        if s["state"] == "complete":
            check(result["accepted"] == len(s["tasks"]), "board_drift")
            last = s["tasks"][-1]
            self.inputs(last)
            check(self.review_files(last) == self.jobs[last["key"]]["accepted"], "final_changed")
            result.update(
                workspace=str(self.work(last["key"])), files=sorted(self.jobs[last["key"]]["accepted"])
            )
        return result

    def release(self, t):
        k = t["key"]
        j = self.jobs[k]
        check(self.show(t)["task"]["status"] == "blocked" and self.eligible(t), "not_parked")
        j["attempts"] += 1
        self.save("release_intent", k)
        self.tool("unblock", task_id=j["id"])
        self.snaps[k] = self.show(t)
        self.save("release_observed", k)

    def task(self, k):
        check(k in self.jobs, "unknown_key")
        return next(t for t in self.s["tasks"] if t["key"] == k)

    def stop(self):
        # Fence claims at the board, not a promise to kill detached OS processes.
        pending = []
        for k, j in self.jobs.items():
            if self.status(k) in ("ready", "running"):
                try:
                    self.tool(
                        "block",
                        task_id=j["id"],
                        kind="needs_input",
                        reason="Owner cancelled this project. Stop work.",
                    )
                    self.snaps[k] = self.show(self.task(k))
                    self.save("stop_observed", k)
                except Refusal:
                    pending.append(k)
            if self.status(k) not in ("blocked", "done", "archived") or j.get("lease"):
                pending.append(k)
        return dict(self.report(), verify_stopped=sorted(set(pending)), check_processes=True)

    def retry(self, t, reason):
        k = t["key"]
        j = self.jobs[k]
        check(j["attempts"] and j["attempts"] < self.p["tries"], "exhausted_or_not_started")
        check(
            self.eligible(t)
            and self.capacity() > 0
            and self.status(k) == "blocked"
            and "accepted" not in j
            and self.route(t)["engine"] == "hermes",
            "not_retryable",
        )
        self.inputs(t)
        self.review_files(t, retry=True)
        msg = f"Owner correction {j['attempts'] + 1}: " + text(reason, 360)
        if not any(c["body"] == msg for c in self.snaps[k]["comments"]):
            self.tool("comment", task_id=j["id"], body=msg)
            check(any(c["body"] == msg for c in self.show(t)["comments"]), "comment_uncertain")
        self.release(t)

    def inspect(self, t):
        k = t["key"]
        j = self.jobs[k]
        check(j["attempts"] and "accepted" not in j and self.eligible(t), "not_reviewable")
        if self.route(t)["engine"] == "codex":
            check(j.get("proposal") and self.status(k) in ("blocked", "done"), "not_done")
            proof = "Untested Codex proposal: " + j["proposal"]
        else:
            check(self.status(k) == "done", "not_done")
            run = (self.snaps[k].get("runs") or [{}])[-1]
            proof = brief((run.get("metadata") or {}).get("verification"), 512)
        check(proof and proof != "[withheld]", "verification_required")
        self.inputs(t)
        files = self.review_files(t)
        info = dict(
            key=k,
            id=j["id"],
            workspace=str(self.work(k)),
            files=files,
            goal=t["goal"],
            check=t["check"],
            untrusted_evidence=proof,
        )
        return dict(info, token=digest([self.s["digest"], info]))

    def accept(self, t, info):
        k = t["key"]
        if self.route(t)["engine"] == "codex":
            j = self.jobs[k]
            if self.status(k) == "blocked":
                j["closing"] = info["token"]
                self.save("review_intent", k)
                self.tool(
                    "complete",
                    task_id=j["id"],
                    summary="Owner reviewed isolated proposal " + info["token"],
                    metadata=dict(review_digest=info["token"]),
                )
                self.snaps[k] = self.show(t)
            check(
                self.status(k) == "done" and j.get("closing") == info["token"], "reconcile_completion"
            )
        self.jobs[k].update(accepted=info["files"], proof=info["untrusted_evidence"])
        if all("accepted" in job for job in self.jobs.values()):
            self.s["state"] = "complete"
        self.save("accepted:" + info["token"], k)

    def external(self, op, t, token):
        k = t["key"]
        j = self.jobs[k]
        check(
            self.route(t)["engine"] == "codex"
            and self.p.get("codex")
            and self.status(k) == "blocked"
            and self.eligible(t)
            and not j.get("proposal"),
            "codex_disabled_or_ineligible",
        )
        if op == "recover":
            check(
                j.get("lease") and time.time() > j["deadline"] and token == self.s["digest"],
                "verify_stop_first",
            )
            j.pop("lease")
            j["failure"] = "interrupted"
            self.save("manual_recovery", k)
            return self.report()
        check(
            self.s["state"] == "active"
            and self.capacity() > 0
            and not j.get("lease")
            and j["attempts"] < self.p["tries"]
            and token == j.get("next", self.s["digest"]),
            "codex_not_admitted",
        )
        self.prepare(t)
        packet = dict(
            step=t,
            goal=self.s["goal"],
            reference=self.s["reference"],
            files={f: b.decode() for f, b in self.inputs(t).items()},
        )
        lease = secrets.token_hex(12)
        seconds = min(300, self.p["seconds"])
        j.update(
            lease=lease,
            deadline=time.time() + seconds + 30,
            attempts=j["attempts"] + 1,
            next=secrets.token_hex(12),
        )
        self.save("codex_intent", k)
        self.db.commit()

        def load():
            return json.loads(
                self.db.execute("SELECT state FROM flows WHERE name=?", (self.name,)).fetchone()[0]
            )

        def active():
            current = load()
            return current["state"] == "active" and current["jobs"][k].get("lease") == lease

        error = None
        try:
            proof, content = codex.propose(
                self.p["codex"], Path(self.p["stage"]), self.root, packet, seconds, active
            )
        except Exception as exc:
            error = str(exc) if isinstance(exc, Refusal) else "codex_unavailable"
        self.db.execute("BEGIN IMMEDIATE")
        self.s = load()
        self.jobs = self.s["jobs"]
        j = self.jobs[k]
        check(j.get("lease") == lease, "stale_lease")
        j.pop("lease")
        if error or self.s["state"] != "active":
            j["failure"] = error or "interrupted"
            self.save("codex_failed:" + j["failure"], k)
            raise Refusal(j["failure"])
        self.refresh()
        check(self.status(k) == "blocked" and self.eligible(t), "board_drift")
        self.proposal_files(t, content)
        j["proposal"] = proof
        j.pop("failure", None)
        self.save("codex_proposal", k)
        return self.report()
