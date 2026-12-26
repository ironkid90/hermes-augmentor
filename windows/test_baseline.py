"""Exercise the operator entry point without spawning an interactive chat."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


class Baseline(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = root
        self.enterContext(patch.dict(os.environ, {"LOCALAPPDATA": str(root), "APPDATA": str(root / "Roaming")}, clear=True))
        self.enterContext(patch.object(Path, "home", return_value=root))
        spec = importlib.util.spec_from_file_location("launcher", HERE / "augmentor_lifecycle.py")
        self.m = m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.shop = root / "augmentor-acceptance" / "shop"
        self.shop.mkdir(parents=True)
        playbook = m.LIVE / "skills" / "augmentor-playbook"
        playbook.mkdir(parents=True)
        (playbook / "SKILL.md").write_text("---\nname: augmentor-playbook\n---\n", encoding="utf-8")
        self.version = "Hermes Agent v1.0.8 · stable"
        self.approval = "manual"
        rows = {}
        for name in m.PLUGIN_NAMES:
            data = m.LIVE / "plugin-data" / name
            data.mkdir(parents=True)
            if name == "redteam-ops":
                config = {"version": 1, "engagements": {"local-lab": {"authorized": False}}}
            elif name == "hermes-plus-plus":
                config = {"version": 1, "default_mode": "moa", "modes": {}, "providers": {}}
            else:
                config = {"projects": {"shop": {"root": str(self.shop), "board": "augmentor-acceptance"}}}
            (data / "settings.json").write_text(json.dumps(config), encoding="utf-8")
            rows[name] = {"version": "1.0.0", "status": "enabled"}
        self.enterContext(patch.object(m, "health_guards"))
        self.enterContext(patch.object(m, "check_code"))
        self.enterContext(patch.object(m, "plugin_rows", return_value=rows))
        self.reply = self.enterContext(patch.object(m, "run", side_effect=self.respond))
        self.chat = self.enterContext(patch.object(m.subprocess, "call", return_value=0))
        self.enterContext(patch.object(m, "kanban_idle", return_value=[]))

    def respond(self, *args, **kwargs):
        if args == ("--version",):
            return self.version
        if args[:3] == ("config", "get", "approvals.mode"):
            return json.dumps(self.approval)
        if args[:3] == ("config", "get", f"platform_toolsets.{self.m.PLATFORM}"):
            return json.dumps(list(set(self.m.TOOLSETS) | {"kanban", "delegation"}))
        if args == ("acp", "--check"):
            return "ACP check OK"
        if args[:2] == ("gateway", "status"):
            return "gateway ok"
        if args[:2] == ("plugins", "validate"):
            return json.dumps({"ok": True, "checks": [{"ok": True}], "isolation": {"host_ready": True}})
        if args[:2] == ("plugins", "doctor"):
            return "All checks passed"
        return json.dumps("ok")

    def test_rehearsed_start(self):
        self.assertEqual(self.m.verb_start(), 0)
        self.chat.assert_called_once_with([str(self.m.CLI), "chat", "--cli", "--skills",
                                           "project-flow:guide", "--skills",
                                           "augmentor-playbook"], cwd=self.shop)

    def test_missing_playbook_refused(self):
        (self.m.LIVE / "skills" / "augmentor-playbook" / "SKILL.md").unlink()
        with self.assertRaisesRegex(self.m.Stop, "augmentor-playbook skill missing"):
            self.m.verb_start()
        self.chat.assert_not_called()

    def test_other_versions_do_not_launch(self):
        for version in ("v1.0.2 · stable", "v1.0.30 · stable", "v1.0.4 · stable",
                        "v1.0.6 · stable", "v1.0.7 · stable", "v1.0.8 · nightly",
                        "v1.0.8-rc1 · stable", "v1.0.9 · stable", "unknown"):
            with self.subTest(version=version):
                self.version = "Hermes Agent " + version
                with self.assertRaisesRegex(self.m.Stop, "Unrehearsed"):
                    self.m.verb_start()
                self.chat.assert_not_called()

    def test_approvals_off_refused_and_health_errors(self):
        self.approval = "off"
        with self.assertRaisesRegex(self.m.Stop, "Unsafe approvals.mode"):
            self.m.verb_start()
        with self.assertRaisesRegex(self.m.Stop, "Unsafe approvals.mode"):
            self.m.verb_health()
        self.chat.assert_not_called()

    def test_missing_active_profile_plugin_data_refused(self):
        path = self.m.LIVE / "plugin-data/redteam-ops/settings.json"
        path.unlink()
        with self.assertRaisesRegex(self.m.Stop, "redteam-ops has no local settings"):
            self.m.verb_health()
        path.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(self.m.Stop, "Invalid redteam-ops settings"):
            self.m.verb_health()

    def test_mismatched_board(self):
        path = self.m.LIVE / "plugin-data/project-flow/settings.json"
        config = json.loads(path.read_bytes())
        config["projects"]["shop"]["board"] = "other"
        path.write_text(json.dumps(config), encoding="utf-8")
        self.assertEqual(Path(config["projects"]["shop"]["root"]), self.shop.resolve())
        with self.assertRaisesRegex(self.m.Stop, "Shop project"):
            self.m.verb_start()
        self.chat.assert_not_called()

    def test_warning_gates(self):
        m = self.m
        self.enterContext(patch.object(m, "toolsets_state", return_value=set(m.TOOLSETS) | {"kanban", "delegation"}))
        stable = self.version
        for verb in (m.verb_health, m.verb_compat):
            for version, warning in ((stable, False), ("Hermes Agent v1.0.4 · stable", True),
                                     ("Hermes Agent v1.0.6 · stable", True),
                                     ("Hermes Agent v1.0.8 · nightly", True)):
                with self.subTest(verb=verb.__name__, version=version), patch.object(m, "emit") as emit:
                    self.version = version
                    self.assertEqual(verb(), 0)
                    self.assertEqual(any("Unrehearsed Agent" in c.args[0] for c in emit.call_args_list), warning)
        self.chat.assert_not_called()

    def test_worker_refused(self):
        for key in self.m.WORKER_KEYS:
            with patch.dict(os.environ, {key: "worker"}):
                with self.assertRaisesRegex(self.m.Stop, "dispatched worker"):
                    self.m.verb_start()
                self.chat.assert_not_called()

    def test_desktop_profile_discovery_and_cli_arguments(self):
        m = self.m
        active = self.root / "Roaming" / "Hermes" / "active-profile.json"
        active.parent.mkdir(parents=True)
        active.write_text(json.dumps({"connectionProfiles": {"local": "agent2"}}), encoding="utf-8")
        m.PROFILE = "default"
        m.ISOLATED = False
        with patch.object(m, "isolated_home", return_value=None):
            self.assertEqual(m.activate(), m.LIVE / "profiles" / "agent2")
        self.assertEqual(m.PROFILE, "agent2")
        self.assertEqual(m.cli_command("config", "path"), [str(m.CLI), "-p", "agent2", "config", "path"])
        m.REQUESTED_PROFILE = "default"
        self.assertEqual(m.discover_profile(), "default")
        active.write_text(json.dumps({"connectionProfiles": {"local": "../escape"}}), encoding="utf-8")
        m.REQUESTED_PROFILE = None
        with self.assertRaisesRegex(m.Stop, "Invalid Desktop active profile"):
            m.discover_profile()

    def test_manifest(self):
        import hashlib
        manifest = json.loads((HERE / "versions.json").read_bytes())
        self.assertEqual(manifest["agent"], "1.0.8 stable")
        self.assertEqual(manifest["desktop"], "2026.8478.2506.0")
        self.assertTrue(manifest["agent_ref_from_baseline"])
        for name in ("augmentor_lifecycle.py", "augmentor.cmd"):
            self.assertEqual(manifest["launcher_sha256"][name],
                             hashlib.sha256((HERE / name).read_bytes()).hexdigest())
        self.assertIn("redteam-ops", manifest["plugins"])
        self.assertIn("hermes-plus-plus", manifest["plugins"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
