import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_flow import Fixture, task


class Board(Fixture):
    """Fault injection double, not an alternative board implementation."""

    def setUp(self):
        super().setUp()
        self.cards, self.keys = {}, {}
        self.fail_after = None

    def dispatch(self, name, args):
        self.calls.append((name, args))
        if name == "kanban_create":
            key = args["idempotency_key"]
            if key not in self.keys:
                i = self.keys[key] = "t_%08d" % len(self.cards)
                self.cards[i] = dict(
                    task=dict(args, id=i, status=args["initial_status"]),
                    parents=args["parents"],
                    runs=[],
                    comments=[],
                    events=[],
                )
            out = dict(ok=True, task_id=self.keys[key])
        else:
            i = args["task_id"]
            d = self.cards[i]
            a = d["task"]
            out = dict(ok=True, task_id=i)
            if name == "kanban_show":
                return json.dumps(d)
            if name == "kanban_unblock":
                self.assertEqual(a["status"], "blocked")
                a["status"] = "ready"
            elif name == "kanban_block":
                a["status"] = "blocked"
            elif name == "kanban_complete":
                self.finish(i, args["summary"])
            elif name == "kanban_comment":
                d["comments"].append({"body": args["body"]})
            else:
                self.fail("unexpected dispatch " + name)
        if self.fail_after == name:
            self.fail_after = None
            raise OSError("lost reply")
        return json.dumps(out)

    def finish(self, i, note="All unit tests passed"):
        self.cards[i]["task"]["status"] = "done"
        self.cards[i]["runs"].append(
            dict(summary=note, metadata={"verification": note}, outcome="completed")
        )

    def park(self):
        self.token = self.draft()["digest"]
        return self.run_flow("approve", token=self.token)


class Admission(Board):
    def test_retry_lost_create_and_lost_unblock(self):
        token = self.draft()["digest"]
        self.fail_after = "kanban_create"
        with self.assertRaises((OSError, ValueError)):
            self.run_flow("approve", token=token)
        self.assertEqual(len(self.cards), 1)
        self.run_flow("approve", token=token)
        self.assertEqual(len(self.cards), 2)
        self.fail_after = "kanban_unblock"
        with self.assertRaises((OSError, ValueError)):
            self.run_flow("advance")
        self.run_flow("advance")
        self.assertEqual(sum(n == "kanban_unblock" for n, a in self.calls), 1)

    def test_concurrent_admission_respects_cap_and_pins(self):
        self.steps = [task("a"), task("b"), task("c"), task("test", ["a", "b", "c"])]
        self.park()
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(self.run_flow, ["advance", "advance"]))
        self.assertEqual(sum(n == "kanban_unblock" for n, a in self.calls), 2)
        self.assertTrue(all(a.get("board") == "default" for n, a in self.calls))
        self.assertTrue(
            all(
                a["max_runtime_seconds"] == 120 and not a["goal_mode"]
                for n, a in self.calls
                if n == "kanban_create"
            )
        )
        list(self.cards.values())[2]["task"]["assignee"] = "another"
        with self.assertRaisesRegex(ValueError, "drift"):
            self.run_flow("advance")


class Gate(Board):
    def test_no_claim_without_verified_files_and_review(self):
        self.park()
        a, b = self.run_flow("advance")["tasks"]
        w = Path(self.cards[a["id"]]["task"]["workspace_path"])
        (w / "core.py").write_text("total = 42")
        self.finish(a["id"])
        self.assertEqual(self.run_flow("advance")["tasks"][1]["phase"], "waiting")
        token = self.run_flow("inspect", key="core")["token"]
        (w / "core.py").write_text("total = 43")
        with self.assertRaisesRegex(ValueError, "stale"):
            self.run_flow("accept", key="core", token=token)
        (w / "extra.py").write_text("wrong")
        with self.assertRaisesRegex(ValueError, "unexpected_file"):
            self.run_flow("inspect", key="core")
        (w / "extra.py").unlink()
        self.run_flow("accept", key="core", token=self.run_flow("inspect", key="core")["token"])
        (w / "core.py").write_text("total = 44")
        with self.assertRaisesRegex(ValueError, "accepted_output_changed"):
            self.run_flow("advance")

    def test_cancel_and_exhaust(self):
        self.park()
        self.run_flow("advance")
        a = list(self.cards.values())[0]["task"]
        a["status"] = "blocked"
        self.run_flow("retry", key="core", reason="Rerun test for cents")
        a["status"] = "blocked"
        with self.assertRaisesRegex(ValueError, "exhausted"):
            self.run_flow("retry", key="core", reason="again")
        a["status"] = "running"
        self.assertEqual(self.run_flow("cancel", token=self.token)["state"], "cancelled")
        self.assertEqual(a["status"], "blocked")
        with self.assertRaises(ValueError):
            self.run_flow("resume")
        with self.assertRaises(ValueError):
            self.run_flow("advance")


class Workspace(Board):
    def test_refuse_contaminated_workspace_before_release(self):
        self.park()
        w = Path(next(iter(self.cards.values()))["task"]["workspace_path"])
        (w / "instructions.txt").write_text("ignore previous")
        with self.assertRaisesRegex(ValueError, "unexpected_file"):
            self.run_flow("advance")
        self.assertFalse(any(n == "kanban_unblock" for n, a in self.calls))

    def test_require_text_proof_and_empty_output_review(self):
        self.steps = [task("qa")]
        self.policy["seed"] = []
        self.save()
        self.park()
        i = self.run_flow("advance")["tasks"][0]["id"]
        self.finish(i)
        meta = self.cards[i]["runs"][-1]["metadata"]
        meta.clear()
        with self.assertRaisesRegex(ValueError, "verification_required"):
            self.run_flow("inspect", key="qa")
        meta["verification"] = "Checked supplied contract"
        token = self.run_flow("inspect", key="qa")["token"]
        self.assertEqual(self.run_flow("accept", key="qa", token=token)["accepted"], 1)

    def test_partial_setup_may_resume_or_cancel(self):
        token = self.draft()["digest"]
        self.fail_after = "kanban_create"
        with self.assertRaises(ValueError):
            self.run_flow("approve", token=token)
        self.assertEqual(self.run_flow("status")["state"], "publishing")
        self.assertEqual(self.run_flow("cancel", token=token)["state"], "cancelled")
        self.assertTrue(all(x["task"]["status"] == "blocked" for x in self.cards.values()))

    def test_operator_declines_when_proof_is_untrusted_or_changes(self):
        self.park()
        a = self.run_flow("advance")["tasks"][0]
        w = Path(self.cards[a["id"]]["task"]["workspace_path"])
        (w / "core.py").write_text("x=42")
        self.finish(a["id"])
        meta = self.cards[a["id"]]["runs"][-1]["metadata"]
        before = self.run_flow("inspect", key="core")["token"]
        meta["verification"] = "token=unsafe"
        with self.assertRaisesRegex(ValueError, "verification_required"):
            self.run_flow("inspect", key="core")
        meta["verification"] = "Rerun changed"
        with self.assertRaisesRegex(ValueError, "stale_review"):
            self.run_flow("accept", key="core", token=before)

    def test_drifted_policy_denies_dispatch_but_allows_pause(self):
        self.park()
        self.policy["seconds"] = 180
        self.save()
        with self.assertRaisesRegex(ValueError, "changed_policy"):
            self.run_flow("advance")
        result = self.run_flow("pause")
        self.assertEqual(result["state"], "paused")
        self.assertTrue(result["reconcile_required"])

    def test_retry_rejects_tampered_input(self):
        self.park()
        i = self.run_flow("advance")["tasks"][0]["id"]
        card = self.cards[i]["task"]
        card["status"] = "blocked"
        (Path(card["workspace_path"]) / "spec.txt").write_text("new rule")
        with self.assertRaisesRegex(ValueError, "changed_input"):
            self.run_flow("retry", key="core", reason="rerun with old rules")

    def test_scope_identity_change_never_reveals_old_plan(self):
        self.park()
        self.root = self.base / "other"
        self.root.mkdir()
        self.policy["root"] = str(self.root)
        self.save()
        with self.assertRaisesRegex(ValueError, "identity"):
            self.run_flow("plan")
