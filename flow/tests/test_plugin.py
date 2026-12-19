import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_board import Board


class Plugin(Board):
    def attach(self):
        import project_flow

        self.assertTrue(hasattr(project_flow, "register"), "plugin not registered")
        tools = {}
        commands = {}
        self.hooks = {}
        ctx = SimpleNamespace(
            session_surface=lambda: "desktop",
            session_cwd=lambda: str(self.root),
            in_delegated_child=lambda **kw: False,
            dispatch_tool=self.dispatch,
            register_hook=lambda n, h: self.hooks.update({n: h}),
            register_tool=lambda **kw: tools.update({kw["name"]: kw["handler"]}),
            register_command=lambda n, h, **kw: commands.update({n: h}),
            register_skill=lambda n, p, **kw: self.assertTrue(Path(p).is_file()),
        )
        project_flow.register(ctx)
        p = patch("project_flow.native.location", return_value=self.data)
        p.start()
        self.addCleanup(p.stop)
        q = patch.dict(
            "os.environ",
            {"HERMES_KANBAN_TASK": "", "HERMES_KANBAN_WORKSPACE": "", "HERMES_KANBAN_BOARD": ""},
        )
        q.start()
        self.addCleanup(q.stop)
        self.ask = lambda op, **kw: json.loads(
            tools["project_flow"](dict(project="shop", op=op, **kw))
        )
        self.raw = lambda s: commands["pflow"]("shop " + s, session_id="test")
        self.cmd = lambda s: json.loads(self.raw(s))
        return ctx

    def test_operator_not_model_controls_board(self):
        ctx = self.attach()
        first = self.ask("draft", goal="Build a ledger", tasks=self.steps, revision=0)
        token = first["digest"]
        self.assertFalse(self.ask("approve", token=token)["ok"])
        self.assertFalse(
            self.ask("draft", goal="Leak", tasks=self.steps, revision=1, secret="bad")["ok"]
        )
        ctx.session_surface = lambda: "telegram"
        self.assertFalse(self.cmd("approve " + token)["ok"])
        ctx.session_surface = lambda: "cli"
        ctx.in_delegated_child = lambda **kw: True
        self.assertFalse(self.cmd("approve " + token)["ok"])
        self.assertFalse(self.calls)
        ctx.in_delegated_child = lambda **kw: False
        self.assertEqual(self.cmd("approve " + token)["state"], "active")
        self.assertEqual(self.cmd("advance")["tasks"][0]["board"], "ready")
        self.assertEqual(self.cmd("pause")["state"], "paused")
        self.assertEqual(self.ask("status")["state"], "paused")
        ctx.session_cwd = lambda: str(self.stage)
        self.assertFalse(self.ask("plan")["ok"])

    def test_advice_requires_permit_and_has_no_completion_rights(self):
        self.policy["advice"] = True
        self.save()
        ctx = self.attach()
        token = self.draft()["digest"]
        calls = []

        def advice(name, args, **kw):
            self.assertEqual(name, "delegate_task")
            calls.append(args)
            return {"results": [{"summary": "Consider boundaries"}]}

        ctx.dispatch_tool = advice
        self.assertFalse(self.ask("consult")["ok"])
        self.assertTrue(self.cmd("advise core " + token)["ok"])
        self.assertTrue(self.ask("consult")["ok"])
        self.assertFalse(self.ask("consult")["ok"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(calls[0]["tasks"]), 1)
        self.assertFalse(self.cards)

    def test_context_and_checkpoint(self):
        from upstream import project_context
        from upstream.project_context import native as pc

        self.policy["context"] = True
        self.save()
        directory = self.base / "ctx"
        directory.mkdir()
        config = {"root": str(self.root), "board": "default", "files": ["spec.txt"], "tools": "read"}
        (directory / "settings.json").write_text(
            json.dumps(dict(version=1, projects={"shop": config}))
        )
        out = project_context.run(directory, dict(op="index", project="shop", board="default"))
        self.assertEqual(out["indexed"], 1)
        ctx = self.attach()
        old = ctx.dispatch_tool
        ctx.dispatch_tool = (
            lambda n, a: pc.invoke(a, False) if n == "project_context_read" else old(n, a)
        )
        with patch.object(pc, "host", return_value=(directory, self.root, None, None)):
            plan = self.ask("draft", goal="Calculate", revision=0, tasks=self.steps, query="cents")
        self.assertIn("integer cents", str(plan["reference"]))
        self.cmd("approve " + plan["digest"])
        self.assertIn("integer cents", next(iter(self.cards.values()))["task"]["body"])
        self.assertIn("integer cents", str(self.ask("plan")["reference"]))

    def screen(self):
        self.policy["controls"] = {
            "history": {
                "app": "Calculator",
                "window": "Calculator",
                "role": "Button",
                "label": "History",
            }
        }
        self.save()
        ctx = self.attach()
        self.park()
        calls = []
        node = dict(index=2, role="Button", app="Calculator", label="History", bounds=[1, 2, 3, 4])

        def tool(n, a, **kw):
            if n != "computer_use":
                return self.dispatch(n, a)
            self.assertEqual(kw.get("session_id"), "test")
            calls.append(a)
            if a["action"] == "capture":
                return dict(mode="ax", app="Calculator", window_title="Calculator", elements=[node])
            return dict(verdict={"effect": "confirmed"})

        ctx.dispatch_tool = tool
        return calls, node

    def test_capture_confirmation_and_audit(self):
        calls, node = self.screen()
        self.assertFalse(self.ask("preview", key="history")["ok"])
        self.assertFalse(self.cmd("click invalid")["ok"])
        self.assertFalse(calls)
        ticket = self.cmd("preview history")["token"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.cmd("click " + ticket)["effect"], "confirmed")
        self.assertFalse(self.cmd("click " + ticket)["ok"])
        self.assertEqual([x["action"] for x in calls], ["capture", "capture", "click", "capture"])
        self.assertEqual(calls[2], dict(action="click", element=2, delivery_mode="background"))
        self.assertIn("click_intent", str(self.cmd("audit")))
        self.assertNotIn("Calculator", str(self.cmd("audit")))

    def test_refuse_if_window_changes_or_sensitive(self):
        calls, node = self.screen()
        ticket = self.cmd("preview history")["token"]
        node["bounds"] = [5, 5, 5, 5]
        self.assertFalse(self.cmd("click " + ticket)["ok"])
        node["label"] = "Allow password sharing"
        self.assertFalse(self.cmd("preview history")["ok"])
        self.assertFalse(self.cmd("preview bank")["ok"])
        self.assertFalse(any(x["action"] == "click" for x in calls))

    def test_no_click_after_pause_or_expiry(self):
        calls, node = self.screen()
        ticket = self.cmd("preview history")["token"]
        with patch("time.time", return_value=10**11):
            self.assertFalse(self.cmd("click " + ticket)["ok"])
        new = self.cmd("preview history")["token"]
        self.cmd("pause")
        self.cmd("resume")
        self.assertFalse(self.cmd("click " + new)["ok"])
        self.assertFalse(any(x["action"] == "click" for x in calls))

    def test_scope_worker_guard(self):
        ctx = self.attach()
        self.park()
        self.assertIn("pre_tool_call", self.hooks)
        hook = self.hooks["pre_tool_call"]
        self.assertIsNone(hook("kanban_create", {}))
        ctx.session_cwd = lambda: next(iter(self.cards.values()))["task"]["workspace_path"]
        for tool in [
            "kanban_create",
            "kanban_link",
            "delegate_task",
            "computer_use",
            "kanban_complete",
            "cronjob",
        ]:
            self.assertEqual(hook(tool, {})["action"], "block")
        self.assertIsNone(hook("kanban_show", {}))
        self.assertIsNone(
            hook("kanban_complete", dict(metadata={"verification": "Python tests passed"}))
        )
        self.assertEqual(
            hook("kanban_complete", dict(metadata={"verification": "token=example"}))["action"],
            "block",
        )
        ctx.session_cwd = lambda: str(self.root)
        self.assertIsNone(hook("kanban_complete", {}))

    def test_summary_and_human_control(self):
        self.attach()
        self.park()
        status = self.ask("status")
        self.assertIn("advance", status["next"])
        self.assertFalse(self.cmd("new " + self.token)["ok"])
        self.cmd("cancel " + self.token)
        self.assertTrue(self.cmd("new " + self.token)["ok"])
        self.assertEqual(self.ask("plan")["state"], "empty")
        self.assertNotEqual(self.draft(1)["digest"], self.token)
        self.assertFalse(self.cmd("approve " + self.token)["ok"])

    def test_human_readable_plan_and_progress(self):
        self.attach()
        draft = self.draft()
        proposal = self.raw("review")
        self.assertIn("core.py", proposal)
        self.assertIn("Verify integer cents", proposal)
        self.assertIn("/pflow shop approve " + draft["digest"], proposal)
        self.cmd("approve " + draft["digest"])
        self.cmd("advance")
        brief = self.raw("brief")
        self.assertIn("0/2 accepted", brief)
        self.assertIn("ready", brief)
