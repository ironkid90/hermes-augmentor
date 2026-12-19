"""Test-only adapter. Run as a separate interpreter with Hermes on PYTHONPATH."""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

if not __debug__:
    raise RuntimeError("Requires assertions; do not run with -O")


def host(home):
    # Clear inherited board/profile pins BEFORE importing any host code.
    assert home.resolve().is_relative_to(Path.cwd().resolve()) and not home.exists()
    home.mkdir()
    for k in list(os.environ):
        if k.startswith(("HERMES_", "KANBAN_")):
            del os.environ[k]

    def fence(event, args):
        if event == "sqlite3.connect" and str(args[0]) not in ("", ":memory:"):
            if not Path(args[0]).resolve().is_relative_to(home.parent):
                raise PermissionError("non-disposable database")

    sys.addaudithook(fence)
    os.environ.update(
        HERMES_HOME=str(home),
        HERMES_KANBAN_HOME=str(home),
        HERMES_KANBAN_DB=str(home / "kanban.db"),
        HERMES_KANBAN_BOARD="default",
        HERMES_OFFLINE="1",
    )
    from hermes_constants import get_hermes_home

    assert get_hermes_home().resolve() == home.resolve()
    import tools.kanban_tools  # noqa: F401 - real tool registration only
    from hermes_cli.plugins import PluginManager
    from hermes_cli.plugins_context import PluginContext
    from hermes_cli.plugins_manifest import PluginManifest
    from tools.kanban_toolset_context import scoped_kanban_toolset_selection

    scope = scoped_kanban_toolset_selection(["kanban"])
    scope.__enter__()
    manager = PluginManager(str(home), home)
    manager._cli_ref = SimpleNamespace(agent=None)  # fixture: no model or gateway
    ctx = PluginContext(PluginManifest(name="project-flow"), manager)
    return ctx, PluginContext(PluginManifest(name="project-context"), manager), manager


def copy_for_verification(tmp):
    """Copy into a new leaf of the harness's temporary root, never caller verify/."""
    extraction = tmp / 'verify'
    extraction.mkdir()
    for name in ('README.md', 'OPERATIONS.md', 'FLOW-VERIFICATION.md', 'settings.example.json',
                 'example-plan.json', 'check-host.sh', 'run-host.sh', 'codex-check.py',
                 'requirements.txt', 'prompt-examples.txt'):
        shutil.copy2(Path.cwd() / name, extraction / name)
    for folder in ('tests', 'project_flow', 'upstream'):
        shutil.copytree(Path.cwd() / folder, extraction / folder,
                        ignore=shutil.ignore_patterns('__pycache__', 'host-check.*', '*.pyc'))
    return extraction


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
        home = Path(tmp) / "profile"
        ctx, context, manager = host(home)
        raw = ctx.dispatch_tool("kanban_list", {"board": "default"})
        assert (home / "kanban.db").exists() and json.loads(raw)["tasks"] == []
        from test_flow import Fixture, task

        case = Fixture()
        case.base = home.parent
        case.data = home / "plugin-data" / "project-flow"
        case.stage, case.root = home.parent / "stage", home.parent / "root"
        for folder in case.data, case.stage, case.root:
            folder.mkdir(parents=True)
        case.policy = dict(
            root=str(case.root),
            stage=str(case.stage),
            board="default",
            routes={"build": dict(profile="default", engine="hermes")},
            parallel=2,
            tries=2,
            seconds=120,
            seed=["spec.txt"],
            context=True,
        )
        (case.root / "spec.txt").write_text("Integer cents")
        case.save()
        case.steps = [
            task("price", files=["price.py"]),
            task("tax", files=["tax.py"]),
            task("test", ["price", "tax"], ["test_total.py"]),
        ]
        import project_context

        import project_flow

        pc = home / "plugin-data" / "project-context"
        pc.mkdir()
        spec = dict(root=str(case.root), board="default", files=["spec.txt"], tools="read")
        (pc / "settings.json").write_text(json.dumps(dict(version=1, projects={"shop": spec})))
        assert (
            project_context.run(pc, dict(op="index", project="shop", board="default"))["indexed"] == 1
        )
        project_context.register(context)
        project_flow.register(ctx)
        assert "project-flow:guide" in manager._plugin_skills
        command = manager._plugin_commands["pflow"]["handler"]
        os.environ["TERMINAL_CWD"] = str(case.root)

        def go(op, **kw):
            # Exercise concrete registered handlers, not a fake authority.
            with __import__("contextlib").chdir(case.root):
                if op in ("plan", "draft", "status"):
                    raw = ctx.dispatch_tool("project_flow", dict(op=op, project="shop", **kw))
                else:
                    raw = command(" ".join(["shop", op, *kw.values()]), session_id="disposable")
            result = json.loads(raw)
            assert result["ok"], (op, result)
            return result

        plan = go(
            "draft",
            goal="Create a small pricing calculator",
            revision=0,
            tasks=case.steps,
            query="cents",
        )
        assert "Integer cents" in str(plan["reference"]), plan
        print("Native model tool, slash handler, skill, Project Context retrieval OK")
        # Simulate one lost acknowledgement *after* the native handler commits.
        real = ctx.dispatch_tool

        def lose_once(name, args, **kw):
            result = real(name, args, **kw)
            if name == "kanban_create":
                ctx.dispatch_tool = real
                raise OSError("lost response in test")
            return result

        ctx.dispatch_tool = lose_once
        with __import__("contextlib").chdir(case.root):
            first = json.loads(command("shop approve " + plan["digest"], session_id="disposable"))
            assert not first["ok"] and "uncertain" in first["error"]
        assert json.loads(real("kanban_list", dict(board="default")))["count"] == 1
        parked = go("approve", token=plan["digest"])
        assert json.loads(real("kanban_list", dict(board="default")))["count"] == 3
        print("Lost native create reply recovered without duplicate card")
        assert [t["board"] for t in parked["tasks"]] == ["blocked"] * 3, parked
        ready = go("advance")
        assert [t["board"] for t in ready["tasks"]] == ["ready", "ready", "blocked"], ready
        assert go("advance")["tasks"] == ready["tasks"]
        tasks = ready["tasks"]

        def show(t):
            return json.loads(ctx.dispatch_tool("kanban_show", dict(task_id=t["id"], board="default")))

        assert "Integer cents" in show(tasks[0])["task"]["body"]
        assert set(show(tasks[-1])["parents"]) == {t["id"] for t in tasks[:2]}
        assert len({show(t)["task"]["workspace_path"] for t in tasks}) == 3
        print("3 native Kanban cards, explicit dependencies and distinct workspaces, replay safe")

        import subprocess
        import threading
        from concurrent.futures import ThreadPoolExecutor

        barrier = threading.Barrier(2, timeout=10)

        def worker(t):
            w = Path(show(t)["task"]["workspace_path"])
            assert (w / "spec.txt").read_text() == "Integer cents"
            barrier.wait()
            if t["key"] == "price":
                (w / "price.py").write_text("def cents(n): return n * 100")
                command = "from price import cents; assert cents(2)==200"
            else:
                (w / "tax.py").write_text("def tax(n): return n // 20")
                command = "from tax import tax; assert tax(200)==10"
            subprocess.run(
                [sys.executable, "-B", "-S", "-E", "-c", command], cwd=w, check=True, timeout=10
            )

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(worker, tasks[:2]))

        def board(op, t, **kwargs):
            r = json.loads(
                ctx.dispatch_tool("kanban_" + op, dict(board="default", task_id=t["id"], **kwargs))
            )
            assert r["ok"], r

        def finish(t):
            board(
                "complete",
                t,
                summary="Integer checks passed",
                metadata={"verification": "Python assertions passed"},
            )
            assert show(t)["task"]["status"] == "done"

        def accept(t):
            info = go("inspect", key=t["key"])
            return go("accept", key=t["key"], token=info["token"])

        finish(tasks[0])
        bad = tasks[1]
        w = Path(show(bad)["task"]["workspace_path"])
        failed = subprocess.run(
            [sys.executable, "-B", "-S", "-E", "-c", "from tax import tax; assert tax(201)==11"],
            cwd=w,
            capture_output=True,
            timeout=10,
        )
        assert failed.returncode != 0 and b"AssertionError" in failed.stderr
        board("block", bad, reason="Tax rounding acceptance failed; which rule?", kind="needs_input")
        assert show(bad)["task"]["status"] == "blocked"
        assert go("pause")["state"] == "paused"
        # A fresh interpreter reopens the controller journal, without access to any board tools.
        code = (
            "import sys,json;from project_flow.engine import Flow;"
            's=Flow(sys.argv[1],sys.argv[2],None,"shop").execute("plan");'
            'assert s["state"]=="paused" and s["tasks"][1]["key"]=="tax" and s["reference"][0]["excerpt"]=="Integer cents";print(s["digest"])'
        )
        assert (
            subprocess.check_output(
                [sys.executable, "-B", "-c", code, str(case.data), str(case.root)],
                timeout=10,
                text=True,
            ).strip()
            == plan["digest"]
        )
        go("resume")
        accept(tasks[0])
        assert go("advance")["tasks"][2]["board"] == "blocked"
        go("retry", key="tax", reason="Round fractional tax up to the next cent")
        assert "fractional tax" in show(bad)["comments"][-1]["body"]
        (w / "tax.py").write_text("def tax(n): return (n + 19) // 20")
        subprocess.run(failed.args, cwd=w, check=True, timeout=10)
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-S",
                "-E",
                "-c",
                "from tax import tax; assert (tax(0),tax(200),tax(201))==(0,10,11)",
            ],
            cwd=w,
            check=True,
            timeout=10,
        )
        finish(bad)
        accept(bad)
        assert go("advance")["tasks"][2]["board"] == "ready"
        test = tasks[-1]
        final = Path(show(test)["task"]["workspace_path"])
        (final / "test_total.py").write_text(
            "from price import cents\nfrom tax import tax\nassert cents(2)+tax(201)==211"
        )
        subprocess.run(
            [sys.executable, "-B", "-S", "-E", "test_total.py"], cwd=final, check=True, timeout=10
        )
        finish(test)
        assert go("status")["state"] != "complete"
        assert accept(test)["state"] == "complete"
        report = go("status")
        assert report["accepted"] == report["total"] == 3 and report["tasks"][1]["attempts"] == 2
        assert not (case.root / "price.py").exists()
        print(
            "PASS: parallel processes; failing test; pause, restart, correction, retry; final integration passed; 3/3 reviewed"
        )

        extraction = copy_for_verification(Path(tmp))
        checks=subprocess.run([sys.executable,'-B','-W','error','-m','unittest','discover','-s','tests'],
                              cwd=extraction,capture_output=True,text=True,timeout=600)
        # unittest reports to stderr; accept either stream, but exactly one summary line.
        assert checks.returncode==0 and (checks.stdout+checks.stderr).count('Ran 32 tests')==1, (checks.stdout[-500:], checks.stderr[-500:])
        print('Fresh extraction: 32 portable tests OK')
        # The parent TemporaryDirectory owns teardown, including on failure.
