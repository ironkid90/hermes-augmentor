"""Offline tests for tools/install_skill.py; uses only temporary directories."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "install_skill.py"
SOURCE = ROOT / "skills" / "augmentor-playbook" / "SKILL.md"


class InstallSkill(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "hermes"
        (self.home / "skills").mkdir(parents=True)
        self.env = dict(os.environ, HERMES_HOME=str(self.home), PYTHONUTF8="1")

    def run_tool(self, *args):
        return subprocess.run([sys.executable, "-IB", "-X", "utf8", str(TOOL), *args],
                              cwd=self.home, env=self.env, text=True, capture_output=True, timeout=30)

    def test_install_idempotent_and_replace_refusal(self):
        result = self.run_tool("augmentor-playbook")
        self.assertEqual(result.returncode, 0, result.stderr)
        target = self.home / "skills" / "augmentor-playbook" / "SKILL.md"
        self.assertEqual(target.read_bytes(), SOURCE.read_bytes())

        again = self.run_tool("augmentor-playbook")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("unchanged: augmentor-playbook", again.stdout)

        target.write_text("modified", encoding="utf-8")
        refused = self.run_tool("augmentor-playbook")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("--replace", refused.stderr)
        self.assertEqual(target.read_text(encoding="utf-8"), "modified")

        replaced = self.run_tool("augmentor-playbook", "--replace")
        self.assertEqual(replaced.returncode, 0, replaced.stderr)
        self.assertEqual(target.read_bytes(), SOURCE.read_bytes())

    def test_existing_categorized_skill_is_updated_in_place(self):
        target = self.home / "skills" / "devops" / "augmentor-playbook"
        (target / "SKILL.md").parent.mkdir(parents=True)
        shutil.copyfile(SOURCE, target / "SKILL.md")
        (target / "SKILL.md").write_text("stale", encoding="utf-8")
        result = self.run_tool("augmentor-playbook", "--replace")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((target / "SKILL.md").read_bytes(), SOURCE.read_bytes())
        self.assertFalse((self.home / "skills" / "augmentor-playbook").exists())

    def test_bad_name_refused(self):
        result = self.run_tool("../escape")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid skill name", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
