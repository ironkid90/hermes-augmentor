import datetime as dt
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from redteam_ops import policy
from redteam_ops.engine import Engine, redact
from redteam_ops import native

WORKER_ENV_KEYS = (
    "HERMES_KANBAN_TASK",
    "HERMES_KANBAN_WORKSPACE",
    "HERMES_DELEGATED_CHILD_CONTEXT",
    "HERMES_CRON_SESSION",
    "_HERMES_CRON_EXTERNAL_WORKER",
)


def config(port, **overrides):
    value = {
        "network": "loopback", "authorized": True, "authorization_ref": "unit-test-owned-loopback",
        "not_after": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "targets": ["127.0.0.1"], "ports": [port], "paths": ["/", "/search"],
        "modules": ["tcp", "http", "tls", "sqli", "xss"], "parameters": ["q"],
        "rate_per_second": 10, "max_requests": 12, "timeout": 2, "max_body_bytes": 4096,
        "auto_probe": True, "tls_verify": False, "description": "synthetic lab",
    }
    value.update(overrides)
    return value


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/search"):
            body = "SQL syntax error near you have an error in your sql; reflected <redteam-probe>; password=unitsecret123"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Set-Cookie", "session=unitcookie123; Secure; HttpOnly; SameSite=Lax")
            self.end_headers()
            self.wfile.write(body.encode())
        else:
            body = b"ok"
            self.send_response(200)
            self.send_header("Server", "UnitTestServer")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def log_message(self, *args):
        pass


class RedTeamTests(unittest.TestCase):
    def setUp(self):
        # Unit tests mock the host and must not inherit a dispatcher/worker context:
        # the native operator gate intentionally refuses calls in such sessions.
        for key in WORKER_ENV_KEYS:
            if key in os.environ:
                self.addCleanup(os.environ.__setitem__, key, os.environ.pop(key))
        self.temp = TemporaryDirectory()
        self.enterContext(self.temp)
        self.data = Path(self.temp.name).resolve() / "plugin-data"
        self.data.mkdir()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_address[1]
        self.save(config(self.port))
        self.engine = Engine(self.data)
        self.addCleanup(self.engine.close)

    def save(self, value, engagement="local-lab"):
        (self.data / "settings.json").write_text(json.dumps({"version": 1, "engagements": {engagement: value}}), encoding="utf-8")

    def test_scope_and_authorization(self):
        loaded = self.engine.config("local-lab")
        policy.authorize(loaded)
        for kwargs in (
            dict(module="http", target="127.0.0.2", port=self.port, path="/"),
            dict(module="http", target="127.0.0.1", port=self.port + 1, path="/"),
            dict(module="http", target="127.0.0.1", port=self.port, path="/admin"),
            dict(module="tcp", target="127.0.0.1", port=self.port, path=None),
        ):
            with self.subTest(kwargs=kwargs):
                if kwargs["module"] == "tcp":
                    loaded["modules"] = ["http"]
                    with self.assertRaises(policy.Refusal):
                        policy.request_scope(loaded, "tcp", kwargs["target"], kwargs["port"], kwargs["path"])
                else:
                    with self.assertRaises(policy.Refusal):
                        policy.request_scope(loaded, kwargs["module"], kwargs["target"], kwargs["port"], kwargs["path"])
        denied = config(self.port, authorized=False)
        with self.assertRaisesRegex(policy.Refusal, "not_authorized"):
            policy.authorize(denied)
        expired = config(self.port, not_after="2020-01-01T00:00:00Z")
        with self.assertRaisesRegex(policy.Refusal, "expired"):
            policy.authorize(expired)
        with self.assertRaisesRegex(policy.Refusal, "auto_probe_loopback_only"):
            policy.load(self._write(config(self.port, network="public", auto_probe=True)), "local-lab")

    def _write(self, value):
        target = Path(self.temp.name) / "extra"
        target.mkdir(exist_ok=True)
        (target / "settings.json").write_text(json.dumps({"version": 1, "engagements": {"local-lab": value}}), encoding="utf-8")
        return target

    def test_public_scope_rejects_loopback_resolution(self):
        external = config(self.port, network="public", targets=["localhost"], auto_probe=False)
        with self.assertRaisesRegex(policy.Refusal, "resolved_target_out_of_scope"):
            policy.resolve("localhost", self.port, external)

    def test_loopback_probes_and_redacted_evidence(self):
        tcp = self.engine.run("local-lab", "tcp", "127.0.0.1")
        self.assertEqual(tcp["status"], "completed")
        self.assertEqual(tcp["results"][0]["status"], "open")
        http = self.engine.run("local-lab", "http", "127.0.0.1", port=self.port, path="/")
        self.assertEqual(http["results"][0]["status"], 200)
        self.assertIn("Server", str(http["results"][0]["headers"]))
        self.assertTrue(http["results"][0]["missing_security_headers"])
        sqli = self.engine.run("local-lab", "sqli", "127.0.0.1", port=self.port, path="/search", parameter="q")
        self.assertEqual(sqli["results"][0]["assessment"], "review_required")
        xss = self.engine.run("local-lab", "xss", "127.0.0.1", port=self.port, path="/search", parameter="q")
        self.assertEqual(xss["results"][0]["assessment"], "review_required")
        report = self.engine.report("local-lab", xss["run_id"])
        serialized = json.dumps(report)
        self.assertNotIn("unitsecret123", serialized)
        self.assertNotIn("unitcookie123", serialized)
        self.assertTrue((self.data / "evidence" / f"{xss['run_id']}.json").is_file())

    def test_permits_are_single_use_bound_and_revocable(self):
        self.save(config(self.port, auto_probe=False))
        issued = self.engine.authorize("local-lab")
        token = issued["permit"]
        first = self.engine.run("local-lab", "http", "127.0.0.1", port=self.port, path="/", permit=token)
        self.assertEqual(first["status"], "completed")
        with self.assertRaisesRegex(policy.Refusal, "invalid_or_expired_permit"):
            self.engine.run("local-lab", "http", "127.0.0.1", port=self.port, path="/", permit=token)
        second = self.engine.authorize("local-lab")
        self.save(config(self.port, auto_probe=False, timeout=3))
        with self.assertRaisesRegex(policy.Refusal, "invalid_or_expired_permit"):
            self.engine.run("local-lab", "http", "127.0.0.1", port=self.port, path="/", permit=second["permit"])
        third = self.engine.authorize("local-lab")
        self.assertGreaterEqual(self.engine.revoke("local-lab")["revoked"], 1)
        with self.assertRaisesRegex(policy.Refusal, "invalid_or_expired_permit"):
            self.engine.run("local-lab", "http", "127.0.0.1", port=self.port, path="/", permit=third["permit"])
        with self.assertRaisesRegex(policy.Refusal, "operator_permit_required"):
            self.engine.run("local-lab", "http", "127.0.0.1", port=self.port, path="/")

    def test_active_run_is_serialized_per_engagement(self):
        loaded = self.engine.config("local-lab")
        digest = self.engine.policy_hash(loaded)
        run_id = self.engine.store.begin("local-lab", "http", "127.0.0.1", digest, None, True)
        with self.assertRaisesRegex(policy.Refusal, "engagement_already_active"):
            self.engine.store.begin("local-lab", "tcp", "127.0.0.1", digest, None, True)
        self.engine.store.finish(run_id, "completed", 0)

    def test_redaction(self):
        text = redact("Authorization: Bearer abcdefghijklmnop password=hunter2 sk-1234567890abcdef")
        self.assertNotIn("abcdefghijklmnop", text)
        self.assertNotIn("hunter2", text)
        self.assertNotIn("sk-1234567890abcdef", text)

    def test_native_operator_and_worker_gates(self):
        tools, commands, skills = {}, {}, {}

        class Context:
            delegated = False
            surface = "cli"

            def session_surface(self):
                return self.surface

            def in_delegated_child(self, **kwargs):
                return self.delegated

            def register_tool(self, **kwargs):
                tools[kwargs["name"]] = kwargs

            def register_command(self, name, handler, **kwargs):
                commands[name] = handler

            def register_skill(self, name, path, **kwargs):
                skills[name] = path

        ctx = Context()
        with patch.object(native, "location", return_value=self.data):
            native.register(ctx)
            self.assertIn("redteam_ops", tools)
            self.assertIn("redteam", commands)
            self.assertIn("guide", skills)
            self.assertNotIn("authorize", tools["redteam_ops"]["schema"]["parameters"]["properties"]["op"]["enum"])
            denied = json.loads(tools["redteam_ops"]["handler"]({"op": "authorize", "engagement": "local-lab"}))
            self.assertEqual(denied["error"], "operator_command_required")
            issued = json.loads(commands["redteam"]("local-lab authorize"))
            self.assertTrue(issued["ok"])
            self.assertIn("permit", issued)
            status = json.loads(tools["redteam_ops"]["handler"]({"op": "status", "engagement": "local-lab"}))
            self.assertTrue(status["ok"])
            ctx.delegated = True
            blocked = json.loads(tools["redteam_ops"]["handler"]({"op": "status", "engagement": "local-lab"}))
            self.assertEqual(blocked["error"], "local_operator_only")
            ctx.delegated = False
            ctx.surface = "telegram"
            blocked = json.loads(tools["redteam_ops"]["handler"]({"op": "status", "engagement": "local-lab"}))
            self.assertEqual(blocked["error"], "local_operator_only")
            ctx.surface = "cli"
            with patch.dict(os.environ, HERMES_KANBAN_TASK="t_worker"):
                blocked = json.loads(tools["redteam_ops"]["handler"]({"op": "status", "engagement": "local-lab"}))
                self.assertEqual(blocked["error"], "local_operator_only")


if __name__ == "__main__":
    unittest.main(verbosity=2)
