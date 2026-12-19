import json
import tempfile
import unittest
from pathlib import Path


def task(key="math", deps=None, files=None, route="build"):
    return dict(
        key=key,
        needs=deps or [],
        writes=files or [],
        route=route,
        goal="Implement " + key,
        check="Verify integer cents and run tests",
    )


class Fixture(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(t.cleanup)
        self.base = Path(t.name).resolve()
        self.data, self.root, self.stage = [self.base / k for k in ("data", "repo", "runs")]
        for p in self.data, self.root, self.stage:
            p.mkdir()
        self.policy = dict(
            root=str(self.root),
            stage=str(self.stage),
            board="default",
            routes={"build": {"profile": "default", "engine": "hermes"}},
            parallel=2,
            tries=2,
            seconds=120,
            seed=["spec.txt"],
        )
        (self.root / "spec.txt").write_text("integer cents", encoding="utf8")
        self.save()
        self.steps = [task("core", files=["core.py"]), task("qa", ["core"])]
        self.calls = []

    def save(self):
        (self.data / "settings.json").write_text(
            json.dumps(dict(version=1, projects={"shop": self.policy})), encoding="utf8"
        )

    def dispatch(self, name, args):
        self.calls.append((name, args))
        self.fail("unexpected side effect: " + name)

    def run_flow(self, op, **kwargs):
        from project_flow.engine import Flow

        return Flow(self.data, self.root, self.dispatch, "shop").execute(op, **kwargs)

    def draft(self, revision=0, **kw):
        return self.run_flow(
            "draft", goal="Build a pricing library", tasks=self.steps, revision=revision, **kw
        )


class Plan(Fixture):
    def test_revise_review_and_resume_without_dispatch(self):
        from importlib.util import find_spec

        self.assertIsNotNone(find_spec("project_flow"), "project workflow missing")
        first = self.draft()
        self.assertEqual(first["revision"], 1)
        self.steps[0]["check"] = "Verify negative inputs too"
        next_plan = self.draft(1)
        self.assertNotEqual(first["digest"], next_plan["digest"])
        self.assertEqual(self.run_flow("plan")["tasks"], self.steps)
        with self.assertRaisesRegex(ValueError, "stale"):
            self.draft(1)
        with self.assertRaisesRegex(ValueError, "stale"):
            self.run_flow("approve", token=first["digest"])
        self.assertFalse(self.calls)

    def test_reject_unsafe_plan(self):
        for steps in [
            [task("a", ["a"])],
            [task("a", ["unknown"])],
            [task("a"), task("b")],
            [task("a"), task("a")],
            [task("a", route="missing")],
            [task("a", files=["../outside"])],
            [task("a", files=["A.py", "a.py"])],
            [task("a", files=[".env"])],
            [task("a", files=["a.py"]), task("b", ["a"], ["A.py"])],
            [task("a", files=["NUL.txt"])],
            [task("a", files=["ok/x", "OK"])],
            [dict(task("a"), goal="password=unsafe")],
            [task("a")] * 25,
        ]:
            self.steps = steps
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                self.draft()
        self.assertFalse(self.calls)

    def test_approval_checks_approved_files(self):
        plan = self.draft()
        (self.root / "spec.txt").write_text("replaced")
        with self.assertRaisesRegex(ValueError, "seed_changed"):
            self.run_flow("approve", token=plan["digest"])
