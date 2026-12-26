"""Live integration probe against the Antigravity Tools proxy (127.0.0.1:8045).

Skips (not fails) when the proxy is not running so the unit suite is portable.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from augmentor import routing  # noqa: E402

BASE = routing.CANONICAL_AGY_BASE
MODEL = "gemini-4-neon"


class LiveProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        status, _ = routing._http("GET", BASE + "/models", timeout=5)
        if status != 200:
            raise unittest.SkipTest(f"antigravity proxy not reachable on {BASE} (status={status})")
        cls.result = routing.probe(BASE, model=MODEL, timeout=45)

    def _skip_if_limited(self, *checks):
        for check in checks:
            detail = str(check.get("detail") or "")
            if check.get("status") == 429 or "scheduling limited" in detail.lower():
                self.skipTest(f"proxy gateway scheduling limited (status={check.get('status')}): {detail[:120]}")

    def test_01_models(self):
        c = self.result["checks"]["models"]
        self.assertEqual(c["status"], 200)
        self.assertTrue(c["model_listed"], c)

    def test_02_chat_200_and_model_echo(self):
        c = self.result["checks"]["chat"]
        self._skip_if_limited(c)
        self.assertEqual(c["status"], 200, c)
        self.assertTrue(c["matches"], c)
        self.assertTrue(c["returned_model"].startswith(MODEL), c)

    def test_03_no_duplicated_v1(self):
        self.assertTrue(self.result["endpoint"].endswith("/v1/chat/completions"))
        self.assertNotIn("/v1/v1", self.result["endpoint"])

    def test_04_sse_stream(self):
        c = self.result["checks"]["stream"]
        self._skip_if_limited(c)
        self.assertTrue(c["ok"], c)
        self.assertGreaterEqual(c["chunks"], 1)
        self.assertTrue(c["done"])

    def test_05_tool_calling(self):
        c = self.result["checks"]["tools"]
        self._skip_if_limited(c)
        self.assertTrue(c["ok"], c)
        self.assertIn("get_time", c["tool_calls"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
