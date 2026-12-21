"""Deterministic fault-injection coverage for Augmentor v2."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from augmentor import context_mgr, health, memory_guard, routing, state, tool_guard
from augmentor.plugin_installer import cleanup_stale_caches, doctor as plugin_doctor, install, uninstall
from augmentor.resilience import ApprovalTimeout, atomic_write, load_json, normalize_path, retry_call, wait_for_approval


class ResilienceTests(unittest.TestCase):
    def test_atomic_write_and_corrupt_json_quarantine(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            atomic_write(path, '{"ok": true}\n')
            self.assertEqual(json.loads(path.read_text())["ok"], True)
            path.write_text("{truncated", encoding="utf-8")
            value, error = load_json(path)
            self.assertEqual(value, None)
            self.assertIn("JSONDecodeError", error)
            self.assertFalse(path.exists())
            self.assertTrue(list(Path(tmp).glob("state.json.corrupt-*")))

    def test_msys_path_normalizes_on_windows_shape(self):
        with patch("augmentor.resilience.os.name", "nt"):
            self.assertTrue(str(normalize_path("/c/Users/demo")).startswith("C:"))

    def test_retry_only_transient_and_approval_fails_closed(self):
        calls = []
        def operation():
            calls.append(1)
            if len(calls) < 3:
                raise TimeoutError("proxy timeout")
            return "ok"
        self.assertEqual(retry_call(operation, attempts=3, sleep=lambda _: None), "ok")
        self.assertEqual(len(calls), 3)
        clock = [0.0]
        with self.assertRaises(ApprovalTimeout):
            wait_for_approval(lambda: False, timeout=1, poll_interval=1,
                              clock=lambda: clock[0], sleep=lambda _: clock.__setitem__(0, clock[0] + 1))


class ContextMemoryToolTests(unittest.TestCase):
    def test_context_compacts_and_checkpoint_roundtrips(self):
        with tempfile.TemporaryDirectory() as tmp:
            mgr = context_mgr.ContextManager(40, reserve=4)
            msgs = [{"role": "system", "content": "rules"}] + [{"role": "user", "content": "x" * 100} for _ in range(4)]
            compacted = mgr.compact(msgs)
            self.assertTrue(compacted["compacted"])
            self.assertTrue(compacted["dropped"])
            path = Path(tmp) / "checkpoint.json"
            mgr.checkpoint(path, messages=msgs, metadata={"owner": "agent2"})
            self.assertEqual(context_mgr.ContextManager.load_checkpoint(path)["version"], 1)

    def test_memory_boundary_redacts_and_blocks_cross_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "profiles" / "agent2"
            root.mkdir(parents=True)
            guard = memory_guard.MemoryGuard(root, owner="agent2")
            target = root / "memories" / "facts.json"
            guard.write_json(target, {"contact": "person@example.com", "token": "sk-1234567890abcdef"})
            text = target.read_text()
            self.assertNotIn("person@example.com", text)
            self.assertNotIn("sk-1234567890abcdef", text)
            with self.assertRaises(memory_guard.MemoryBoundaryError):
                guard.write_text(Path(tmp) / "profiles" / "dot-staging" / "memories" / "x.txt", "x")

    def test_tool_guard_rejects_empty_and_wrong_model(self):
        guard = tool_guard.ToolGuard(expected_model="gemini-4-neon")
        with self.assertRaises(tool_guard.ToolGuardError):
            guard.assert_response({"model": "gemini-4-neon", "choices": [{"message": {"content": ""}}]})
        with self.assertRaises(tool_guard.ToolGuardError):
            guard.assert_response({"model": "moa/default", "choices": [{"message": {"content": "ok"}}]})
        result = guard.preflight({"get_time": {"type": "object", "required": ["tz"], "properties": {"tz": {"type": "string"}}}},
                                 required=["get_time"], calls=[{"name": "get_time", "arguments": {}}])
        self.assertFalse(result["ok"])


class LifecycleHardeningTests(unittest.TestCase):
    def test_install_doctor_repair_cleanup_and_uninstall_are_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "config.yaml").write_text("plugins:\n  enabled: []\n", encoding="utf-8")
            (home / "local_endpoint_probes.json").write_text('{"url":"http://127.0.0.1:8045"}', encoding="utf-8")
            result = install(home)
            self.assertTrue(result["config_enabled"])
            self.assertFalse((home / "local_endpoint_probes.json").exists())
            self.assertTrue(plugin_doctor(home)["ok"])
            removed = uninstall(home)
            self.assertTrue(removed["removed"])
            self.assertFalse((home / "plugins" / "augmentor").exists())
            self.assertNotIn("- augmentor", (home / "config.yaml").read_text(encoding="utf-8"))

    def test_health_corrupt_file_is_quarantined_and_sqlite_recovers(self):
        with tempfile.TemporaryDirectory() as tmp:
            health_path = Path(tmp) / "health.json"
            health_path.write_text("{broken", encoding="utf-8")
            book = health.HealthBook(health_path)
            book.record("model", 200)
            self.assertTrue(health_path.exists())
            self.assertTrue(list(Path(tmp).glob("health.json.corrupt-*")))
            db = Path(tmp) / "ledger.db"
            db.write_bytes(b"not sqlite")
            ledger = state.Ledger(db)
            self.assertTrue(ledger.recovered_from)
            ledger.close()

    def test_empty_200_probe_is_not_success(self):
        responses = [(200, b'{"data":[{"id":"gemini-4-neon"}]}'),
                     (200, b'{"model":"gemini-4-neon","choices":[{"message":{"content":""}}]}'),
                     (200, b'data: {"choices":[{"delta":{"content":"x"}}]}\n\ndata: [DONE]\n'),
                     (200, b'{"choices":[{"message":{"tool_calls":[{"function":{"name":"get_time"}}]}}]}')]
        with patch("augmentor.routing._http", side_effect=responses):
            result = routing.probe("http://127.0.0.1:8045/v1", timeout=1)
        self.assertFalse(result["checks"]["chat"]["ok"])
        self.assertEqual(result["checks"]["chat"]["detail"], "empty response")

    def test_transient_proxy_status_retries_then_passes(self):
        responses = [(503, b"upstream unavailable"), (429, b"rate limited"), (200, b'{"data":[{"id":"gemini-4-neon"}]}'),
                     (200, b'{"model":"gemini-4-neon","choices":[{"message":{"content":"pong"}}]}'),
                     (200, b'data: {"choices":[{"delta":{"content":"pong"}}]}\n\ndata: [DONE]\n'),
                     (200, b'{"choices":[{"message":{"tool_calls":[{"function":{"name":"get_time"}}]}}]}')]
        with patch("augmentor.routing._http", side_effect=responses):
            result = routing.probe("http://127.0.0.1:8045/v1", timeout=1, retry_backoff=0)
        self.assertTrue(result["checks"]["models"]["ok"])

    def test_stale_gateway_lock_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "gateway.lock").write_text(json.dumps({"pid": 999999, "start_time": 179782044869}), encoding="utf-8")
            self.assertTrue(routing.gateway_status(tmp)["stale"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
