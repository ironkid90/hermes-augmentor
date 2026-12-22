import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from augmentor import doctor, health, native  # noqa: E402

CONFIG_TMPL = """plugins:
  enabled:
    - advanced-delegation
model:
  provider: gemini
  default: gemini-4-neon
  base_url: {base}
  api_mode: chat_completions
"""


def make_home(tmp: str, base: str = "http://127.0.0.1:8045/v1") -> Path:
    home = Path(tmp)
    (home / "config.yaml").write_text(CONFIG_TMPL.format(base=base), encoding="utf-8")
    (home / ".env").write_text(f"GEMINI_BASE_URL={base}\n", encoding="utf-8")
    (home / "auth.json").write_text(json.dumps({
        "credential_pool": {"gemini": [{"id": "x", "base_url": base}]},
    }), encoding="utf-8")
    return home


class DoctorTests(unittest.TestCase):
    def test_clean_profile_passes_without_live(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp)
            report = doctor.run_doctor(home, live=False)
            self.assertTrue(report["ok"], report["checks"])
            names = [c["name"] for c in report["checks"]]
            self.assertIn("config.consistency", names)
            self.assertNotIn("proxy.chat", names)

    def test_bare_url_profile_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "config.yaml").write_text(CONFIG_TMPL.format(base="http://127.0.0.1:8045"), encoding="utf-8")
            (home / ".env").write_text("GEMINI_BASE_URL=http://127.0.0.1:8045\n", encoding="utf-8")
            (home / "auth.json").write_text(json.dumps({
                "credential_pool": {"gemini": [{"id": "x", "base_url": "http://127.0.0.1:8045"}]},
            }), encoding="utf-8")
            report = doctor.run_doctor(home, live=False)
            self.assertFalse(report["ok"])
            bad = [c["name"] for c in report["checks"] if not c["ok"]]
            self.assertIn("config.consistency", bad)

    def test_non_gemini_profile_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "config.yaml").write_text(
                "plugins:\n  enabled: []\nmodel:\n  provider: tokenrouter\n  default: deepseek/x\n", encoding="utf-8")
            report = doctor.run_doctor(home, live=False)
            self.assertTrue(report["ok"], report["checks"])
            c = next(c for c in report["checks"] if c["name"] == "config.consistency")
            self.assertEqual(c["severity"], "info")

    def test_gateway_drift_is_warning_only(self):
        import time
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp)
            (home / "gateway.lock").write_text(json.dumps({"pid": 1, "start_time": int((time.time() - 60) * 100)}),
                                               encoding="utf-8")
            report = doctor.run_doctor(home, live=False)
            drift = next(c for c in report["checks"] if c["name"] == "gateway.drift")
            self.assertFalse(drift["ok"])
            self.assertEqual(drift["severity"], "warn")
            self.assertTrue(report["ok"])  # warnings do not fail the doctor


class NativeToolTests(unittest.TestCase):
    class Ctx:
        def __init__(self):
            self.tools, self.skills = {}, {}

        def register_tool(self, name, toolset, schema, handler, check_fn=None):
            self.tools[name] = {"toolset": toolset, "schema": schema, "handler": handler, "check_fn": check_fn}

        def register_skill(self, name, path, description=""):
            self.skills[name] = str(path)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = make_home(self.tmp.name)
        self._old = os.environ.get("HERMES_HOME")
        os.environ["HERMES_HOME"] = self.tmp.name

    def tearDown(self):
        if self._old is None:
            os.environ.pop("HERMES_HOME", None)
        else:
            os.environ["HERMES_HOME"] = self._old
        self.tmp.cleanup()

    def call(self, handler, **args):
        return json.loads(handler(args))

    def test_registers_tool_and_skill(self):
        ctx = self.Ctx()
        native.register(ctx)
        self.assertIn("augmentor", ctx.tools)
        self.assertEqual(ctx.tools["augmentor"]["toolset"], "augmentor")
        self.assertTrue(ctx.tools["augmentor"]["check_fn"]())
        self.assertIn("guide", ctx.skills)

    def test_audit_and_ledger_roundtrip(self):
        ctx = self.Ctx()
        native.register(ctx)
        handler = ctx.tools["augmentor"]["handler"]

        audit = self.call(handler, op="audit")
        self.assertTrue(audit["consistent"])

        # bad plan: scope conflict
        bad = self.call(handler, op="plan", goal="g", steps=[
            {"title": "a", "scope": ["src/x.py"]}, {"title": "b", "scope": ["src/x.py"]}])
        self.assertFalse(bad["ok"])
        self.assertTrue(any("scope conflict" in e for e in bad["errors"]))

        plan = self.call(handler, op="plan", goal="harden", steps=[
            {"title": "one", "scope": ["a.py"]},
            {"title": "two", "scope": ["b.py"], "needs": [1]}])
        self.assertTrue(plan["ok"])
        pid = plan["project"]

        nxt = self.call(handler, op="next", project=pid)["next"]
        self.assertEqual(nxt["title"], "one")
        self.assertTrue(self.call(handler, op="start", step_id=nxt["id"])["ok"])

        # evidence gate: no evidence -> rejected
        no_ev = self.call(handler, op="complete", step_id=nxt["id"], evidence=[])
        self.assertFalse(no_ev["ok"])
        # failing command -> rejected
        bad_ev = self.call(handler, op="complete", step_id=nxt["id"], evidence=[
            {"kind": "test", "command": "pytest -q", "exit_code": 1}])
        self.assertFalse(bad_ev["ok"])
        # good evidence -> done
        good = self.call(handler, op="complete", step_id=nxt["id"], evidence=[
            {"kind": "test", "command": "python -m unittest", "exit_code": 0}])
        self.assertTrue(good["ok"], good)

        nxt2 = self.call(handler, op="next", project=pid)["next"]
        self.assertEqual(nxt2["title"], "two")

        fail1 = self.call(handler, op="fail", step_id=nxt2["id"], note="flake")
        self.assertEqual(fail1["verdict"], "retry")
        fail2 = self.call(handler, op="fail", step_id=nxt2["id"], note="flake again")
        self.assertEqual(fail2["status"], "blocked")
        self.assertEqual(fail2["verdict"], "escalate")

        snap = self.call(handler, op="snapshot", project=pid)
        self.assertEqual(snap["counts"].get("done"), 1)
        self.assertEqual(snap["counts"].get("blocked"), 1)

    def test_profile_dir_uses_plugin_storage_when_host_strips_home(self):
        import types
        old_home = os.environ.pop("HERMES_HOME", None)
        old_module = sys.modules.get("plugins.plugin_storage")
        module = types.ModuleType("plugins.plugin_storage")
        module.plugin_data_dir = lambda name: str(self.home / "plugin-data" / name)
        (self.home / "plugins").mkdir(exist_ok=True)
        sys.modules["plugins.plugin_storage"] = module
        try:
            self.assertEqual(native._profile_dir(), self.home)
        finally:
            if old_home is not None:
                os.environ["HERMES_HOME"] = old_home
            if old_module is None:
                sys.modules.pop("plugins.plugin_storage", None)
            else:
                sys.modules["plugins.plugin_storage"] = old_module

    def test_brief_validation(self):
        ctx = self.Ctx()
        native.register(ctx)
        handler = ctx.tools["augmentor"]["handler"]
        bad = self.call(handler, op="brief", brief={"objective": "x"})
        self.assertFalse(bad["ok"])
        self.assertEqual(len(bad["errors"]), 3)
        ok = self.call(handler, op="brief", brief={
            "objective": "fix routing", "acceptance": ["probe passes"], "scope": ["augmentor/routing.py"],
            "owner": "ds-worker-1"})
        self.assertTrue(ok["ok"])
        self.assertIn("Acceptance criteria", ok["markdown"])


class HealthTests(unittest.TestCase):
    def test_classify_local_vs_upstream(self):
        self.assertEqual(health.classify(200), "ok")
        self.assertEqual(health.classify(404, '{"detail":"Not Found"}'), "route_not_found")
        self.assertEqual(health.classify(404, '{"detail":"Not Found /chat/completions"}'), "local_routing_missing_v1")
        self.assertEqual(health.classify(404, "GET /v1/v1/chat/completions"), "local_routing_duplicate_v1")
        self.assertEqual(health.classify(502, "model gemini-4-carbon-xhigh unavailable"), "upstream_unavailable")
        self.assertEqual(health.classify(401), "credential")

    def test_breaker_opens_and_half_opens(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = health.HealthBook(Path(tmp) / "h.json")
            now = 1000.0
            for i in range(3):
                entry = book.record("gemini-4-neon", 503, now=now + i)
            self.assertEqual(entry["state"], "open")
            self.assertFalse(book.available("gemini-4-neon", now=now + 10))
            self.assertTrue(book.available("gemini-4-neon", now=now + health.COOLDOWN_SECONDS + 10))
            entry = book.record("gemini-4-neon", 200, now=now + 400)
            self.assertEqual(entry["state"], "closed")
            self.assertEqual(entry["consecutive_failures"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
