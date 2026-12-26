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

from hermes_plus_plus import client, native, router
from hermes_plus_plus.state import Store

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "settings.example.json"
WORKER_ENV_KEYS = (
    "HERMES_KANBAN_TASK",
    "HERMES_KANBAN_WORKSPACE",
    "HERMES_DELEGATED_CHILD_CONTEXT",
    "HERMES_CRON_SESSION",
    "_HERMES_CRON_EXTERNAL_WORKER",
)


class ProviderHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        provider = self.path.split("/")[1]
        model = payload.get("model", "")
        messages = payload.get("messages", [])
        user = messages[-1].get("content", "") if messages else ""
        self.server.calls.append({"provider": provider, "model": model, "auth": self.headers.get("Authorization")})
        if "shannon" in model:
            phase = "turn_brief"
            try:
                phase = json.loads(user).get("phase", phase)
            except Exception:
                pass
            text = f"VERDICT[{phase}] from {model}: proceed within authorized scope; record missing facts; stop before out-of-scope action."
        else:
            text = f"ADVICE from {model}: verify edge cases and prefer the simplest correct design."
        body = json.dumps({"choices": [{"message": {"role": "assistant", "content": text}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class ModeTests(unittest.TestCase):
    def setUp(self):
        # Unit tests mock the host and must not inherit a dispatcher/worker context:
        # the native operator gate intentionally refuses calls in such sessions.
        for key in WORKER_ENV_KEYS:
            if key in os.environ:
                self.addCleanup(os.environ.__setitem__, key, os.environ.pop(key))
        self.temp = TemporaryDirectory()
        self.enterContext(self.temp)
        self.root = Path(self.temp.name).resolve()
        self.data = self.root / "plugin-data" / "hermes-plus-plus"
        self.data.mkdir(parents=True)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), ProviderHandler)
        self.server.calls = []
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        port = self.server.server_address[1]
        settings = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        for name, provider in settings["providers"].items():
            provider["base_url"] = f"http://127.0.0.1:{port}/{name}/v1"
        (self.data / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
        self.keys = patch.dict(os.environ, {
            "ORCAROUTER_API_KEY": "dummy-orca-key", "HERMES_PROVIDER_TOKENROUTER_F043DF95_API_KEY": "dummy-token-key",
            "SHANNON_API_KEY": "dummy-shannon-key", "NVIDIA_API_KEY": "dummy-nvidia-key",
        })
        self.keys.start()
        self.addCleanup(self.keys.stop)
        self.store = Store(self.data)
        self.addCleanup(self.store.close)

    def test_classifier_prefers_cyber_then_long_horizon_swe(self):
        cyber = router.classify("Run an authorized penetration test and review this web application for SQL injection and XSS.")
        self.assertEqual(cyber["mode"], "shannon")
        swe_text = (
            "We need to build a full-stack software platform from scratch over multiple weeks. Plan the architecture, "
            "refactor the codebase, implement the backend API and frontend components, add a database schema and test "
            "suite, debug integration issues and prepare the pull request."
        )
        swe = router.classify(swe_text)
        self.assertEqual(swe["mode"], "swe")
        self.assertEqual(router.classify("What is 2+2?")["mode"], "moa")
        self.assertEqual(router.classify("continue", previous="shannon")["mode"], "shannon")
        self.assertEqual(router.classify("That's all, back to normal", previous="shannon")["mode"], "moa")
        self.assertEqual(router.classify("pentest the target", override="moa")["mode"], "moa")
        self.assertEqual(router.classify("build me a game from scratch")["mode"], "moa")

    def test_panel_and_director_calls_are_local_and_parallel(self):
        settings = client.load_settings(self.data)
        panel = client.run_panel(settings, self.root, "Design a robust request idempotency layer for an API.")
        self.assertEqual(len(panel), 4)
        self.assertTrue(all(item["ok"] for item in panel), panel)
        self.assertIn("ADVICE from deepseek/deepseek-v4.1-flash-1214-free", panel[0]["content"])
        self.assertIn("nemotron-3-ultra-550b-a55b", panel[3]["model"])
        self.assertTrue(all(call["auth"].startswith("Bearer dummy-") for call in self.server.calls))
        verdict = client.call_director(settings, self.root, "verdict", "Authorized local lab test plan", anchor="loopback only")
        self.assertIn("VERDICT[verdict]", verdict)
        self.assertIn("shannon-3.5", verdict)
        request_paths = [call["provider"] for call in self.server.calls]
        self.assertEqual(request_paths.count("tokenrouter"), 2)
        self.assertEqual(request_paths.count("nvidia"), 2)
        self.assertEqual(request_paths.count("shannon"), 1)

    def test_config_validation_and_missing_credentials(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = client.load_settings(self.data)
            with self.assertRaisesRegex(client.ProviderError, "missing_credential"):
                client.complete(settings, self.root, "orcarouter", "x", [{"role": "user", "content": "hi"}])
        with self.assertRaisesRegex(client.ConfigError, "https_or_loopback"):
            client.validate_url("http://example.com/v1")
        with self.assertRaisesRegex(client.ConfigError, "not_configured"):
            client.load_settings(self.root / "missing")

    def test_state_overrides_facts_and_verdicts(self):
        self.assertEqual(self.store.set_override("s1", "shannon")["override_mode"], "shannon")
        self.store.record_classification("s1", "shannon", "explicit_override", explicit=True)
        self.assertIn("s1", self.store.recent_events("s1")[0]["session_key"])
        fact = self.store.add_fact("s1", "latency_ms", 42.5, engagement="local-lab", unit="ms", source="probe run")
        listed = self.store.recent_facts("s1")
        self.assertEqual(listed[-1]["value"], 42.5)
        self.assertEqual(fact["unit"], "ms")
        self.store.record_director("s1", "verdict", "shannon-3.5", "VERDICT: switch to redundant link")
        self.assertIn("redundant", self.store.recent_directors("s1")[0]["verdict"])
        self.assertEqual(set(self.store.counts()), {"session_modes", "mode_events", "facts", "director_verdicts"})

    def test_native_hook_override_tools_and_delegation(self):
        tools, hooks, commands, skills = {}, {}, {}, {}

        class Context:
            delegated = False

            def session_surface(self):
                return "cli"

            def in_delegated_child(self, **kwargs):
                return self.delegated

            def register_tool(self, **kwargs):
                tools[kwargs["name"]] = kwargs

            def register_hook(self, name, callback):
                hooks[name] = callback

            def register_command(self, name, handler, **kwargs):
                commands[name] = handler

            def register_skill(self, name, path, **kwargs):
                skills[name] = path

        ctx = Context()
        self.enterContext(patch.object(native, "location", return_value=self.data))
        self.assertTrue(native.register(ctx))
        call = hooks["pre_llm_call"]
        moa = call(session_id="s1", turn_id="t1", user_message=(
            "Explain the tradeoffs between optimistic and pessimistic locking for a high-contention inventory service, "
            "and recommend an implementation strategy."
        ), conversation_history=[], platform="cli")
        self.assertIn("MODE: MOA", moa["context"])
        self.assertIn("MOA PANEL RESPONSES", moa["context"])
        self.assertIn("ADVICE from qwen/qwen4-35b-a3b", moa["context"])
        shannon = call(session_id="s1", turn_id="t2", user_message=(
            "Perform an authorized penetration test of our local lab service and assess the SQL injection risk."
        ), conversation_history=[], platform="cli")
        self.assertIn("SHANNON", shannon["context"])
        self.assertIn("VERDICT[turn_brief]", shannon["context"])
        self.assertIn("redteam_ops", shannon["context"])
        swe = call(session_id="s1", turn_id="t3", user_message=(
            "Build a full-stack game platform from scratch. Plan architecture, implement backend API and frontend "
            "components, create database schema, add test suite, refactor codebase and debug issues over multiple weeks."
        ), conversation_history=[], platform="cli")
        self.assertIn("MODE: SWE TEAM", swe["context"])
        self.assertIn("astra-ceo", swe["context"])
        self.assertIn("ds-worker-1", swe["context"])
        self.assertIn("mode override set to shannon", commands["mode"]("shannon", session_key="s1").lower())
        forced = call(session_id="s1", turn_id="t4", user_message="Review our next step", conversation_history=[], platform="cli")
        self.assertIn("SHANNON", forced["context"])
        self.assertIn("mode override set to auto", commands["mode"]("auto", session_key="s1").lower())
        blocked_net = call(session_id="s2", turn_id="t5", user_message=(
            "Analyze the performance characteristics of several databases for a write-heavy analytics workload."
        ), conversation_history=[], platform="telegram")
        self.assertNotIn("MOA PANEL RESPONSES", blocked_net["context"])
        status = json.loads(tools["framework_mode"]["handler"]({"op": "status"}, session_id="s1"))
        self.assertTrue(status["ok"])
        self.assertEqual(status["shannon_director"]["model"], "shannon-3.5")
        fact = json.loads(tools["xurcroh_state"]["handler"]({
            "op": "record_fact", "key": "packet_loss_pct", "value": 2, "unit": "%", "source": "probe"
        }, session_id="s1"))
        self.assertTrue(fact["ok"])
        facts = json.loads(tools["xurcroh_state"]["handler"]({"op": "list_facts"}, session_id="s1"))
        self.assertEqual(facts["facts"][-1]["key"], "packet_loss_pct")
        verdict = json.loads(tools["shannon_director"]["handler"]({
            "question": "Should we switch links?", "phase": "verdict", "facts": [{"key": "loss", "value": 2}]
        }, session_id="s1"))
        self.assertTrue(verdict["ok"], verdict)
        self.assertIn("VERDICT[verdict]", verdict["verdict"])
        ctx.delegated = True
        self.assertIsNone(call(session_id="s1", user_message="pentest everything", platform="cli"))
        denied = json.loads(tools["framework_mode"]["handler"]({"op": "status"}, session_id="s1"))
        self.assertEqual(denied["error"], "local_operator_only")
        self.assertIn("local", commands["mode"]("shannon", session_key="s1").lower())

    def test_desktop_session_aliases_override_and_gui_platform(self):
        tools, hooks, commands = {}, {}, {}
        state = {"surface": "desktop"}

        class DesktopContext:
            def session_surface(self):
                return state["surface"]

            def in_delegated_child(self, **kwargs):
                return False

            def register_tool(self, **kwargs):
                tools[kwargs["name"]] = kwargs

            def register_hook(self, name, callback):
                hooks[name] = callback

            def register_command(self, name, handler, **kwargs):
                commands[name] = handler

            def register_skill(self, name, path, **kwargs):
                pass

        self.enterContext(patch.object(native, "location", return_value=self.data))
        self.assertTrue(native.register(DesktopContext()))
        command, hook = commands["mode"], hooks["pre_llm_call"]
        local_id = "local-" + "a" * 64
        full_key = f"agent:dot-staging:local:dm:{local_id}"
        # A pre-existing Desktop row keyed by the full gateway session_key is adopted on first use.
        self.store.set_override(full_key, "shannon")
        forced = hook(session_id=local_id, turn_id="d1", user_message="Review our next step",
                      conversation_history=[], platform="gui")
        self.assertIn("SHANNON", forced["context"])
        status = json.loads(tools["framework_mode"]["handler"]({"op": "status"}, session_id=local_id))
        self.assertEqual(status["session"]["override_mode"], "shannon")
        rows = [row[0] for row in self.store.db.execute("select session_key from session_modes").fetchall()]
        self.assertEqual(rows, [local_id])
        # Gateway tool calls may carry the full key while commands carry both forms.
        fact = json.loads(tools["xurcroh_state"]["handler"]({
            "op": "record_fact", "key": "hops", "value": 3, "source": "desktop"
        }, session_id=full_key))
        self.assertTrue(fact["ok"])
        listed = json.loads(tools["xurcroh_state"]["handler"]({"op": "list_facts"}, session_id=local_id))
        self.assertEqual(listed["facts"][-1]["key"], "hops")
        state["surface"] = "gui"
        self.assertIn("mode override set to auto", command("auto", session_key=full_key, session_id=local_id).lower())
        moa = hook(session_id=full_key, turn_id="d2", platform="desktop", conversation_history=[], user_message=(
            "Compare two durable job queue designs and recommend the safer architecture for our local service."
        ))
        self.assertIn("MODE: MOA", moa["context"])
        self.assertIn("MOA PANEL RESPONSES", moa["context"])
        self.assertIn("mode override set to auto", command("auto", session_key=full_key, session_id=full_key).lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
