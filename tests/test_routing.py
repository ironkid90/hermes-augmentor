import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from augmentor import routing  # noqa: E402

CONFIG = """plugins:
  enabled: []
model:
  provider: gemini
  default: gemini-4-neon
  base_url: http://127.0.0.1:8045
  api_mode: chat_completions
providers:
  tokenrouter:
    base_url: https://api.tokenrouter.com/v1
"""


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        (self.home / "config.yaml").write_text(CONFIG, encoding="utf-8")
        (self.home / ".env").write_text(
            "GOOGLE_API_KEY=sk-test-12345678\nGEMINI_BASE_URL=http://127.0.0.1:8045\n", encoding="utf-8")
        (self.home / "auth.json").write_text(json.dumps({
            "version": "1",
            "credential_pool": {"gemini": [{
                "id": "a", "label": "GOOGLE_API_KEY",
                "base_url": "http://127.0.0.1:8045", "source": "env:GOOGLE_API_KEY",
            }]},
        }, indent=2), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_canonicalize_variants(self):
        c = routing.CANONICAL_AGY_BASE
        self.assertEqual(routing.canonicalize("http://127.0.0.1:8045"), c)
        self.assertEqual(routing.canonicalize("http://127.0.0.1:8045/"), c)
        self.assertEqual(routing.canonicalize("http://127.0.0.1:8045/v1"), c)
        self.assertEqual(routing.canonicalize("http://127.0.0.1:8045/v1/v1"), c)
        self.assertEqual(routing.canonicalize("http://localhost:8045"), c)
        self.assertEqual(routing.canonicalize("https://api.tokenrouter.com/v1"), "https://api.tokenrouter.com/v1")
        self.assertEqual(routing.canonicalize(""), "")

    def test_join_endpoint_never_duplicates_v1(self):
        c = routing.CANONICAL_AGY_BASE
        self.assertEqual(routing.join_endpoint("http://127.0.0.1:8045", "/chat/completions"), c + "/chat/completions")
        self.assertEqual(routing.join_endpoint("http://127.0.0.1:8045/v1", "/chat/completions"), c + "/chat/completions")
        self.assertEqual(routing.join_endpoint(c, "/v1/chat/completions"), c + "/chat/completions")
        self.assertEqual(routing.join_endpoint(c + "/", "/v1/models"), c + "/models")
        for base in ("http://127.0.0.1:8045", "http://127.0.0.1:8045/v1", "http://127.0.0.1:8045/v1/v1"):
            self.assertNotIn("/v1/v1", routing.join_endpoint(base, "/chat/completions"))

    def test_audit_detects_bare_urls(self):
        audit = routing.audit_profile(self.home)
        self.assertFalse(audit["consistent"])
        self.assertEqual(audit["sources"]["config.yaml"]["values"], ["http://127.0.0.1:8045"])
        self.assertEqual(audit["sources"][".env"]["values"], ["http://127.0.0.1:8045"])
        self.assertEqual(audit["sources"]["auth.json"]["values"], ["http://127.0.0.1:8045"])
        self.assertTrue(audit["issues"])

    def test_apply_fix_backs_up_minimally_and_is_idempotent(self):
        changes = routing.apply_fix(self.home)
        self.assertEqual(len(changes), 3)
        for ch in changes:
            self.assertTrue(Path(ch["backup"]).exists(), ch["backup"])
            self.assertNotIn("sk-test", ch["diff"])
        audit = routing.audit_profile(self.home)
        self.assertTrue(audit["consistent"])
        cfg = (self.home / "config.yaml").read_text(encoding="utf-8")
        self.assertIn("base_url: http://127.0.0.1:8045/v1", cfg)
        self.assertIn("https://api.tokenrouter.com/v1", cfg)  # other providers untouched
        self.assertIn("api_mode: chat_completions", cfg)
        auth = json.loads((self.home / "auth.json").read_text(encoding="utf-8"))
        self.assertEqual(auth["credential_pool"]["gemini"][0]["base_url"], "http://127.0.0.1:8045/v1")
        self.assertEqual(routing.apply_fix(self.home), [])  # idempotent: no-op second time

    def test_gateway_status_drift(self):
        now = time.time()
        (self.home / "gateway.lock").write_text(json.dumps({"pid": 4242, "start_time": int(now * 100) - 5000}),
                                                encoding="utf-8")
        os.utime(self.home / "config.yaml", (now, now))
        st = routing.gateway_status(self.home)
        self.assertTrue(st["exists"])
        self.assertEqual(st["pid"], 4242)
        self.assertTrue(st["drift"])
        self.assertIn("config.yaml", st["newer_files"])

    def test_model_matches(self):
        self.assertTrue(routing.model_matches("gemini-4-neon", "gemini-4-neon-high"))
        self.assertTrue(routing.model_matches("gemini-4-neon", "gemini-4-neon"))
        self.assertFalse(routing.model_matches("gemini-4-neon", "deepseek/deepseek-v4.1-flash-1214-free"))
        self.assertFalse(routing.model_matches("gemini-4-neon", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
