import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from augmentor import delegation, evidence, state  # noqa: E402


class EvidenceTests(unittest.TestCase):
    def test_redact_masks_secrets(self):
        raw = "key sk-abcdefgh12345 mail a.b@example.com authorization: Bearer abcdefghijklmnop api_key=supersecret"
        out = evidence.redact(raw)
        self.assertNotIn("sk-abcdefgh12345", out)
        self.assertNotIn("a.b@example.com", out)
        self.assertNotIn("abcdefghijklmnop", out)
        self.assertNotIn("supersecret", out)
        self.assertIn("<email>", out)

    def test_claim_requires_passing_evidence(self):
        ok, reasons = evidence.verify_claim({"summary": "done", "evidence": []})
        self.assertFalse(ok)
        self.assertTrue(reasons)
        ok, _ = evidence.verify_claim({"summary": "done", "evidence": [
            {"kind": "test", "command": "pytest -q", "exit_code": 1}]})
        self.assertFalse(ok)
        ok, reasons = evidence.verify_claim({"summary": "done", "evidence": [
            {"kind": "test", "command": "pytest -q", "exit_code": 0,
             "output_excerpt": "3 passed"}]})
        self.assertTrue(ok, reasons)

    def test_new_record_hashes_output_and_redacts_excerpt(self):
        rec = evidence.new_record("probe", "curl ...", 0, output="token=sk-zzzzzzzzzzzzzzz ok")
        self.assertEqual(rec["exit_code"], 0)
        self.assertEqual(len(rec["output_sha256"]), 16)
        self.assertNotIn("sk-zzzz", rec["output_excerpt"])


class StateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = state.Ledger(Path(self.tmp.name) / "ledger.db")
        self.pid = self.ledger.create("ship it", [
            {"title": "a", "scope": ["a.py"]},
            {"title": "b", "scope": ["b.py"], "needs": [1]},
            {"title": "c", "scope": ["c.py"], "needs": [2]},
        ])

    def tearDown(self):
        self.ledger.close()
        self.tmp.cleanup()

    def test_dependency_order_and_resume(self):
        nxt = self.ledger.next_ready(self.pid)
        self.assertEqual(nxt["title"], "a")
        self.assertTrue(self.ledger.start(nxt["id"]))
        # b cannot start before a is done
        self.assertEqual(self.ledger.next_ready(self.pid)["title"], "a")
        ok, _ = self.ledger.complete(nxt["id"], [{"kind": "test", "command": "x", "exit_code": 0}])
        self.assertTrue(ok)
        self.assertEqual(self.ledger.next_ready(self.pid)["title"], "b")
        # simulate crash: reopen and resume
        self.ledger.close()
        again = state.Ledger(Path(self.tmp.name) / "ledger.db")
        self.assertEqual(again.snapshot(self.pid)["remaining"], ["b", "c"])
        again.close()
        self.ledger = state.Ledger(Path(self.tmp.name) / "ledger.db")

    def test_retry_budget_blocks_after_two_attempts(self):
        self.assertEqual(self.ledger.fail(1, "flake")["verdict"], "retry")
        res = self.ledger.fail(1, "flake again")
        self.assertEqual(res["status"], "blocked")
        self.assertEqual(res["verdict"], "escalate")
        # a blocked first step stalls the dependent steps: no ready work left
        self.assertIsNone(self.ledger.next_ready(self.pid))
        self.assertEqual(self.ledger.snapshot(self.pid)["counts"].get("blocked"), 1)

    def test_checkpoint_and_snapshot(self):
        self.ledger.checkpoint(self.pid, "halfway", step_id=1)
        snap = self.ledger.snapshot(self.pid)
        self.assertEqual(snap["counts"].get("pending"), 3)
        self.assertEqual(snap["next"], "a")


class DelegationTests(unittest.TestCase):
    def test_validate_brief(self):
        self.assertEqual(len(delegation.validate_brief({"objective": "x"})), 3)
        good = {"objective": "fix routing", "acceptance": ["probe ok"], "scope": ["augmentor/routing.py"], "owner": "ds-worker-1"}
        self.assertEqual(delegation.validate_brief(good), [])
        self.assertIn("Acceptance criteria", delegation.render_brief(good))

    def test_validate_plan_catches_cycles_conflicts_and_bad_needs(self):
        conflict = delegation.validate_plan([
            {"title": "a", "scope": ["src/*.py"]}, {"title": "b", "scope": ["src/x.py"]}])
        self.assertTrue(any("scope conflict" in e for e in conflict))
        bad_needs = delegation.validate_plan([{"title": "a", "needs": [1]}])
        self.assertTrue(any("earlier step" in e for e in bad_needs))
        dup = delegation.validate_plan([{"title": "a"}, {"title": "a"}])
        self.assertTrue(any("duplicate" in e for e in dup))
        self.assertEqual(delegation.validate_plan([
            {"title": "a", "scope": ["a.py"]},
            {"title": "b", "scope": ["b.py"], "needs": ["a"]},
        ]), [])

    def test_retry_verdict(self):
        self.assertEqual(delegation.retry_verdict(0), "retry")
        self.assertEqual(delegation.retry_verdict(1), "retry")
        self.assertEqual(delegation.retry_verdict(2), "escalate")
        self.assertEqual(delegation.retry_verdict(0, transient=False), "escalate")


if __name__ == "__main__":
    unittest.main(verbosity=2)
