import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from augmentor import install  # noqa: E402

CFG = """plugins:
  enabled:
    - advanced-delegation
    - dot-assistant
  disabled: []
model:
  provider: gemini
  base_url: http://127.0.0.1:8045/v1
"""


class InstallTests(unittest.TestCase):
    def test_enable_in_config_text_inserts_once(self):
        out, changed = install.enable_in_config_text(CFG)
        self.assertTrue(changed)
        self.assertEqual(out.count("- augmentor"), 1)
        self.assertIn("    - dot-assistant\n    - augmentor\n", out)
        self.assertIn("  disabled: []", out)  # untouched
        again, changed2 = install.enable_in_config_text(out)
        self.assertFalse(changed2)
        self.assertEqual(again, out)

    def test_enable_converts_empty_list(self):
        out, changed = install.enable_in_config_text("plugins:\n  enabled: []\nmodel: {}\n")
        self.assertTrue(changed)
        self.assertIn("  enabled:\n    - augmentor\n", out)

    def test_install_copies_plugin_enables_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "config.yaml").write_text(CFG, encoding="utf-8")
            res = install.install(home)
            dest = home / "plugins" / "augmentor"
            self.assertTrue((dest / "plugin.yaml").exists())
            self.assertTrue((dest / "native.py").exists())
            self.assertTrue((dest / "SKILL.md").exists())
            self.assertTrue(res["config_changed"])
            self.assertTrue(Path(res["backup"]).exists())
            self.assertTrue(res["config_enabled"])
            text = (home / "config.yaml").read_text(encoding="utf-8")
            self.assertEqual(text.count("- augmentor"), 1)
            self.assertTrue(json.loads((dest / "install_receipt.json").read_text())["files"])

            res2 = install.install(home)
            self.assertFalse(res2["config_changed"])
            text2 = (home / "config.yaml").read_text(encoding="utf-8")
            self.assertEqual(text2.count("- augmentor"), 1)
            self.assertEqual(text2, text)

    def test_install_creates_config_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            res = install.install(home)
            self.assertTrue(res["config_enabled"])
            self.assertIn("- augmentor", (home / "config.yaml").read_text(encoding="utf-8"))

    def test_install_adds_plugin_to_existing_toolset_lists(self):
        cfg = CFG + """platform_toolsets:
  cli:
    - hermes-cli
    - project_flow
known_plugin_toolsets:
  cli:
    - project_flow
"""
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "config.yaml").write_text(cfg, encoding="utf-8")
            res = install.install(home)
            self.assertTrue(res["toolsets_enabled"])
            text = (home / "config.yaml").read_text(encoding="utf-8")
            self.assertIn("platform_toolsets:\n  cli:\n    - hermes-cli\n    - project_flow\n    - augmentor\n", text)
            self.assertIn("known_plugin_toolsets:\n  cli:\n    - project_flow\n    - augmentor\n", text)
            res2 = install.install(home)
            self.assertFalse(res2["config_changed"])
            self.assertEqual((home / "config.yaml").read_text(encoding="utf-8"), text)

    def test_install_only_updates_existing_toolset_lists(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "config.yaml").write_text(CFG, encoding="utf-8")
            res = install.install(home)
            self.assertFalse(res["toolsets_enabled"])
            self.assertNotIn("platform_toolsets", (home / "config.yaml").read_text(encoding="utf-8"))

    def test_toolset_helper_handles_inline_lists(self):
        text = "platform_toolsets:\n  cli: [hermes-cli, project_flow]\nknown_plugin_toolsets:\n  cli: []\n"
        out, changed, listed = install.enable_toolset_in_config_text(text)
        self.assertTrue(changed)
        self.assertTrue(listed)
        self.assertIn("  cli: [hermes-cli, project_flow, augmentor]\n", out)
        self.assertIn("known_plugin_toolsets:\n  cli: [augmentor]\n", out)
        again, changed2, listed2 = install.enable_toolset_in_config_text(out)
        self.assertFalse(changed2)
        self.assertTrue(listed2)
        self.assertEqual(again, out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
