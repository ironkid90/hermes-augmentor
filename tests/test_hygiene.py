import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from augmentor import hygiene  # noqa: E402

ROOT_CFG = """model:
  provider: tokenrouter
  default: deepseek/deepseek-v4.1-flash-1214-free
  base_url: https://api.tokenrouter.com/v1
fallback_providers:
  - provider: tokenrouter
    model: deepseek/deepseek-v4.1-flash-1017-free
memory:
  provider: hindsight
delegation:
  backend: model_map
  backends:
    model_map:
      default: ds-flash-free
      options:
        - name: ds-flash-free
"""

DOT_CFG = """model:
  provider: gemini
  default: gemini-4-neon
  base_url: http://127.0.0.1:8045/v1
fallback_providers:
  - provider: moa
    model: default
memory:
  provider: ''
delegation:
  backend: profile_routes
  backends:
    profile_routes:
      profiles:
        - name: dot-staging
        - name: agent2
</...PLACEHOLDER>"""

SOUL = "## Roster & operating contract\nYou are @{h}.\n"


class HygieneTests(unittest.TestCase):
    def build(self, tmp: str) -> Path:
        root = Path(tmp)
        (root / "profiles" / "dot-staging").mkdir(parents=True)
        (root / "profiles" / "agent2").mkdir(parents=True)
        (root / "config.yaml").write_text(ROOT_CFG, encoding="utf-8")
        (root / "SOUL.md").write_text(SOUL.format(h="hermes"), encoding="utf-8")
        (root / "profiles" / "agent2" / "config.yaml").write_text(ROOT_CFG, encoding="utf-8")
        (root / "profiles" / "agent2" / "SOUL.md").write_text(SOUL.format(h="agent2"), encoding="utf-8")
        dot_cfg = DOT_CFG.replace("</...PLACEHOLDER>", "      default: dot-staging\n")
        (root / "profiles" / "dot-staging" / "config.yaml").write_text(dot_cfg, encoding="utf-8")
        (root / "profiles" / "dot-staging" / "SOUL.md").write_text(SOUL.format(h="dot-staging"), encoding="utf-8")
        return root

    def test_clean_roster_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = hygiene.run_hygiene(self.build(tmp))
            self.assertTrue(report["ok"], report["profiles"])

    def test_bare_gemini_url_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.build(tmp)
            cfg = root / "profiles" / "dot-staging" / "config.yaml"
            cfg.write_text(cfg.read_text().replace("8045/v1", "8045"), encoding="utf-8")
            r = hygiene.profile_hygiene(root / "profiles" / "dot-staging", "dot-staging")
            self.assertFalse(r["ok"])
            self.assertTrue(any("base_url" in i for i in r["issues"]))

    def test_carbon_fallback_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.build(tmp)
            cfg = root / "config.yaml"
            cfg.write_text(cfg.read_text().replace(
                "model: deepseek/deepseek-v4.1-flash-1017-free",
                "model: gemini-4-carbon-xhigh"), encoding="utf-8")
            r = hygiene.profile_hygiene(root, "hermes")
            self.assertTrue(any("carbon" in i for i in r["issues"]))

    def test_missing_contract_and_bare_url_in_soul(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.build(tmp)
            soul = root / "SOUL.md"
            soul.write_text("plain prompt using http://127.0.0.1:8045/chat\n", encoding="utf-8")
            r = hygiene.profile_hygiene(root, "hermes")
            self.assertTrue(any("Roster" in i for i in r["issues"]))
            self.assertTrue(any("does not name" in i for i in r["issues"]))
            self.assertTrue(any("bare 127.0.0.1:8045" in i for i in r["issues"]))

    def test_delegation_default_must_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.build(tmp)
            cfg = root / "config.yaml"
            cfg.write_text(cfg.read_text().replace("default: ds-flash-free", "default: ghost-worker"),
                           encoding="utf-8")
            r = hygiene.profile_hygiene(root, "hermes")
            self.assertTrue(any("ghost-worker" in i for i in r["issues"]))


class HygieneDupPrimaryTests(unittest.TestCase):
    def test_primary_duplicated_as_fallback_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "SOUL.md").write_text(SOUL.format(h="hermes"), encoding="utf-8")
            (root / "config.yaml").write_text(ROOT_CFG.replace(
                "model: deepseek/deepseek-v4.1-flash-1017-free",
                "model: deepseek/deepseek-v4.1-flash-1214-free"), encoding="utf-8")
            r = hygiene.profile_hygiene(root, "hermes")
            self.assertTrue(any("duplicated in fallback_providers" in i for i in r["issues"]), r["issues"])


class HygieneYamlFallbackTests(unittest.TestCase):
    def test_stdlib_parser_handles_config_without_pyyaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "SOUL.md").write_text(SOUL.format(h="hermes"), encoding="utf-8")
            (root / "config.yaml").write_text(
                ROOT_CFG + "platform_toolsets:\n  cli:\n    - augmentor\n    - project_flow\n"
                "inline: {enabled: true, names: [a, b]}\n", encoding="utf-8")
            with mock.patch.dict(sys.modules, {"yaml": None}):
                r = hygiene.profile_hygiene(root, "hermes")
                parsed = hygiene._load_yaml(root / "config.yaml")
            self.assertTrue(r["ok"], r["issues"])
            self.assertEqual(r["fallbacks"], ["tokenrouter/deepseek/deepseek-v4.1-flash-1017-free"])
            self.assertEqual(r["delegation_default"], "ds-flash-free")
            self.assertEqual(parsed["platform_toolsets"]["cli"], ["augmentor", "project_flow"])
            self.assertEqual(parsed["inline"], {"enabled": True, "names": ["a", "b"]})

    def test_stdlib_parser_still_flags_issues(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "SOUL.md").write_text(SOUL.format(h="hermes"), encoding="utf-8")
            (root / "config.yaml").write_text(ROOT_CFG.replace(
                "model: deepseek/deepseek-v4.1-flash-1017-free",
                "model: gemini-4-carbon-xhigh").replace(
                "default: ds-flash-free", "default: ghost-worker"), encoding="utf-8")
            with mock.patch.dict(sys.modules, {"yaml": None}):
                r = hygiene.profile_hygiene(root, "hermes")
            self.assertFalse(r["ok"])
            self.assertTrue(any("carbon" in i for i in r["issues"]), r["issues"])
            self.assertTrue(any("ghost-worker" in i for i in r["issues"]), r["issues"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
