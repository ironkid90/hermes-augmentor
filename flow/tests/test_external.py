"""The process tests use an explicit fixture; no model traffic or login."""

import hashlib
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

from test_board import Board
from project_flow.safety import text
from test_flow import task


class Codex(Board):
    def start(self):
        self.policy["routes"]["design"] = {"profile": "default", "engine": "codex"}
        self.policy["codex"] = dict(
            binary=sys.executable, sha256=hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest()
        )
        self.save()
        self.steps = [task("lib", files=["lib.py"], route="design")]
        self.park()
        self.assertEqual(self.run_flow("advance")["tasks"][0]["board"], "blocked")

    def test_missing_codex_is_not_hermes(self):
        self.start()
        with self.assertRaisesRegex(ValueError, "codex_unavailable"):
            self.run_flow("code", key="lib", token=self.token)
        self.assertEqual(self.run_flow("status")["tasks"][0]["attempts"], 1)
        self.assertFalse(any(n == "kanban_unblock" for n, a in self.calls))

    def test_local_protocol_and_review(self):
        self.start()
        from project_flow import codex

        fixture = self.base / "fixture.py"
        fixture.write_text("""import json, os, sys
from pathlib import Path
args=sys.argv
assert 'NOT_FOR_CODEX' not in os.environ
assert args[args.index('--sandbox')+1]=='read-only' and '--ephemeral' in args
assert 'integer cents' in sys.stdin.read()
assert json.loads(Path(args[args.index('--output-schema')+1]).read_text())['additionalProperties'] is False
Path(args[args.index('--output-last-message')+1]).write_text(json.dumps({'summary':'Proposed function; needs independent review','files':[{'path':'lib.py','content':'def price(): return 42'}]}))
""")
        argv = codex.argv

        def local(*args):
            return [sys.executable, "-B", str(fixture)] + argv(*args)[1:]

        with patch.object(codex, "argv", local), patch.dict(os.environ, {"NOT_FOR_CODEX": "private"}):
            self.run_flow("code", key="lib", token=self.token)
            with self.assertRaises(ValueError):
                self.run_flow("code", key="lib", token=self.token)
        info = self.run_flow("inspect", key="lib")
        self.assertEqual((Path(info["workspace"]) / "lib.py").read_text(), "def price(): return 42")
        self.assertEqual(self.run_flow("status")["tasks"][0]["board"], "blocked")
        self.run_flow("accept", key="lib", token=info["token"])
        self.assertEqual(self.run_flow("status")["state"], "complete")

    def test_reject_paths_and_secrets(self):
        from project_flow import codex

        for path, value in [
            ("../lib.py", "escape"),
            ("lib.py", "password=unsafe"),
            ("x.py", "unapproved"),
        ]:
            with self.assertRaises(ValueError):
                codex.parse(dict(summary="sample", files=[dict(path=path, content=value)]), ["lib.py"])

    def test_interrupt_and_timeout(self):
        from project_flow import codex

        for alive, timeout in [(False, 5), (True, 0.12)]:
            with self.assertRaisesRegex(ValueError, "interrupted|timeout"):
                codex.launch(
                    [sys.executable, "-B", "-c", "import time;time.sleep(5)"],
                    self.stage,
                    b"",
                    timeout,
                    lambda: alive,
                )

    def test_stale_lease_recovers_without_replay(self):
        self.start()
        from project_flow import codex

        with patch.object(codex, "propose", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_flow("code", key="lib", token=self.token)
        with self.assertRaises(ValueError):
            self.run_flow("code", key="lib", token=self.token)
        with patch("time.time", return_value=time.time() + 300):
            out = self.run_flow("recover", key="lib", token=self.token)
        self.assertEqual(out["tasks"][0]["phase"], "retry_or_reconcile")
        self.assertEqual(out["tasks"][0]["attempts"], 1)

    def test_invalid_binary_pin_rejected_before_launch(self):
        from project_flow import codex

        with self.assertRaisesRegex(ValueError, "codex_binary_changed"):
            codex.verify(Path(sys.executable), "0" * 64, self.stage, self.root)

    def test_declared_codex_without_enablement_is_rejected(self):
        self.policy["routes"]["design"] = {"profile": "default", "engine": "codex"}
        self.save()
        self.steps = [task("lib", files=["lib.py"], route="design")]
        with self.assertRaisesRegex(ValueError, "codex_disabled"):
            self.draft()

    def test_filter_rejects_credentials_but_allows_ordinary_plan_text(self):
        for bad in ['password=abc','sk-AAAAAAAAAAAAAAAA','Authorization: Bearer abcdefgh',
                    'user@example.com','A'*128,chr(0)]:
            with self.subTest(bad=bad[:10]), self.assertRaises(ValueError):
                text(bad)
        thinking='Review checks for zero, exact and fractional cent amounts.'
        self.assertEqual(text(thinking),thinking)
