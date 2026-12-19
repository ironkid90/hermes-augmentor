"""Offline package contract; never invoke the installed Hermes CLI here."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class Staging(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.out = self.base / "stage with spaces"
        # Exercise only synthetic profile locations, even under a managed test runner.
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.base), "USERPROFILE": str(self.base),
            "HERMES_HOME": str(self.base / "custom"),
            "HERMES_KANBAN_HOME": str(self.base / "board-home"),
            "LOCALAPPDATA": str(self.base / "local"),
        }))

    def stage(self):
        return subprocess.run([sys.executable, "-IB", str(ROOT / "tools/stage.py"), str(self.out)],
                              cwd=self.base, text=True, capture_output=True, timeout=30)

    def test_fresh_layout(self):
        result = self.stage()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({p.name for p in self.out.iterdir()},
                         {"HermesAugmentor", "profile", "augmentor-acceptance"})
        profile = self.out / "profile"
        self.assertFalse((profile / "config.yaml").exists())
        self.assertTrue((self.out / "augmentor-acceptance/shop/spec.txt").is_file())
        self.assertTrue((self.out / "augmentor-acceptance/shop-staging").is_dir())
        for name, package in [("project-flow", "flow/project_flow"),
                              ("project-context", "flow/upstream/project_context"),
                              ("redteam-ops", "redteam/redteam_ops"),
                              ("hermes-plus-plus", "modes/hermes_plus_plus")]:
            dest = profile / "plugins" / name
            source = ROOT / package
            self.assertEqual({p.name: p.read_bytes() for p in dest.iterdir()},
                             {p.name: p.read_bytes() for p in source.iterdir() if p.is_file() and p.suffix != ".pyc"})
            settings = json.loads((profile / "plugin-data" / name / "settings.json").read_bytes())
            if name == "redteam-ops":
                self.assertTrue(settings["engagements"]["local-lab"]["auto_probe"])
                self.assertFalse(settings["engagements"]["external-example-disabled"]["authorized"])
                continue
            if name == "hermes-plus-plus":
                self.assertEqual(settings["default_mode"], "moa")
                self.assertEqual(settings["modes"]["shannon"]["director"]["model"], "shannon-3.5")
                self.assertEqual(settings["modes"]["swe"]["roles"][0]["route"], "astra-ceo")
                continue
            shop = settings["projects"]["shop"]
            self.assertEqual(shop["board"], "augmentor-acceptance")
            self.assertEqual(Path(shop["root"]), Path.home() / "augmentor-acceptance/shop")
            if name == "project-flow":
                self.assertEqual(shop["controls"], {})
                self.assertFalse(shop["advice"])
                self.assertEqual({r["engine"] for r in shop["routes"].values()}, {"hermes"})
            else:
                self.assertEqual(shop["tools"], "read")
                self.assertEqual(shop["files"], ["spec.txt"])
        for skill in ("augmentor-playbook", "augmentor-launcher-selftests"):
            dest = profile / "skills" / skill / "SKILL.md"
            self.assertTrue(dest.is_file())
            self.assertEqual(dest.read_bytes(), (ROOT / "skills" / skill / "SKILL.md").read_bytes())
        launcher = self.out / "HermesAugmentor"
        for name, expected in json.loads((launcher / "versions.json").read_bytes())["launcher_sha256"].items():
            self.assertEqual(hashlib.sha256((launcher / name).read_bytes()).hexdigest(), expected)

    def test_no_merge(self):
        self.out.mkdir()
        (self.out / "mine").touch()
        self.assertNotEqual(self.stage().returncode, 0)
        self.assertEqual([p.name for p in self.out.iterdir()], ["mine"])

    def test_checkout_and_nested_package_refused_before_copy(self):
        stage = runpy.run_path(str(ROOT / "tools/stage.py"))["stage"]
        checkout = self.base / "checkout"
        for name in ("flow/project_flow", "flow/upstream/project_context", "redteam", "modes", "skills", "windows"):
            shutil.copytree(ROOT / name, checkout / name, ignore=shutil.ignore_patterns("__pycache__"))
        # Refuse even the first copy if the path check regresses; never recurse.
        with patch.dict(stage.__globals__, ROOT=checkout), patch.object(shutil, "copytree") as copier:
            copier.side_effect = AssertionError("destination check was too late")
            for parent in (checkout, checkout / "flow/project_flow", checkout / "flow/upstream/project_context"):
                with self.subTest(parent=parent), self.assertRaisesRegex(ValueError, "outside"):
                    stage(parent / "nested")
                self.assertFalse((parent / "nested").exists())
            copier.assert_not_called()

    def test_protected_roots(self):
        for name in ("custom", "board-home", "local/hermes", ".hermes", "local/HermesAugmentor",
                     "local/HermesAugmentor-Rollback", "augmentor-acceptance"):
            with self.subTest(name=name):
                self.out = self.base / name / "child" / "nested"
                self.out.parent.mkdir(parents=True)
                result = self.stage()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("outside", result.stderr)
                self.assertFalse(self.out.exists())

    def test_linked_parent(self):
        target, link = self.base / "target", self.base / "alias"
        target.mkdir()
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            link.symlink_to(target, target_is_directory=True)
        self.out = link / "new"
        self.assertNotEqual(self.stage().returncode, 0)
        self.assertEqual(list(target.iterdir()), [])

    def test_modified_release(self):
        stage = runpy.run_path(str(ROOT / "tools/stage.py"))["stage"]
        checkout = self.base / "checkout"
        for name in ("flow/project_flow", "flow/upstream/project_context", "redteam", "modes", "skills", "windows"):
            shutil.copytree(ROOT / name, checkout / name, ignore=shutil.ignore_patterns("__pycache__"))
        with patch.dict(stage.__globals__, ROOT=checkout):
            for rel in ("flow/project_flow/engine.py", "flow/upstream/project_context/core.py", "redteam/redteam_ops/engine.py", "modes/hermes_plus_plus/native.py", "windows/augmentor.cmd"):
                with self.subTest(rel=rel):
                    file = checkout / rel
                    original = file.read_bytes()
                    file.write_bytes(original + b"\n")
                    with self.assertRaisesRegex(ValueError, "mismatch"):
                        stage(self.out)
                    self.assertFalse(self.out.exists())
                    file.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
