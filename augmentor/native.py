"""Hermes native entrypoint for the unified Augmentor plugin."""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import context_mgr, delegation, doctor, evidence, health, memory_guard, routing, state, tool_guard
from .plugin_installer import doctor as installer_doctor, install as installer_install

DEFAULT_MODEL = "gemini-4-neon"


def _profile_dir() -> Path:
    """Resolve the active profile even when the plugin host strips HERMES_HOME."""
    explicit = os.environ.get("HERMES_HOME")
    if explicit:
        candidate = Path(explicit).expanduser()
        if candidate.exists():
            return candidate
    # Hermes plugin hosts expose profile-scoped storage even when subprocess
    # environment variables are sanitized. Derive the profile from that path.
    try:
        from plugins.plugin_storage import plugin_data_dir  # type: ignore
        storage = Path(plugin_data_dir("augmentor")).expanduser().resolve()
        # plugin_data_dir always returns <profile>/plugin-data/augmentor.
        candidate = storage.parent.parent
        if storage.parent.name.lower() == "plugin-data" and candidate.exists():
            return candidate
    except Exception:
        pass
    try:
        from hermes_constants import get_process_hermes_home  # type: ignore
        process_home = Path(get_process_hermes_home()).expanduser()
        if process_home.exists():
            return process_home
    except Exception:
        pass
    return Path.home() / ".hermes"


def _effective_profile_dir() -> Path:
    """Prefer the profile encoded by Hermes plugin storage over a host fallback."""
    profile = _profile_dir()
    try:
        from plugins.plugin_storage import plugin_data_dir  # type: ignore
        storage = Path(plugin_data_dir("augmentor")).expanduser().resolve()
        # plugin_data_dir always returns <profile>/plugin-data/augmentor.
        candidate = storage.parent.parent
        if storage.parent.name.lower() == "plugin-data" and candidate.exists():
            return candidate
    except Exception:
        pass
    return profile


def _data_dir() -> Path:
    try:
        from plugins.plugin_storage import plugin_data_dir  # type: ignore

        return Path(plugin_data_dir("augmentor"))
    except Exception:
        return _profile_dir() / "plugin-data" / "augmentor"


def _health_path() -> Path:
    return _profile_dir() / "runtime" / "augmentor_health.json"


def _ledger() -> state.Ledger:
    return state.Ledger(_data_dir() / "ledger.db")


def _schema() -> dict:
    string = {"type": "string"}
    step = dict(
        title=string,
        scope={"type": "array", "items": string},
        needs={"type": "array", "items": {"type": "integer"}},
    )
    props = dict(
        op={"type": "string", "enum": [
            "audit", "doctor", "probe", "health", "plan", "next", "start",
            "complete", "fail", "snapshot", "brief",
            "context_compact", "context_checkpoint", "memory_status", "memory_write",
            "tool_preflight", "tool_assert", "plugin_doctor", "plugin_install",
        ]},
        model=string,
        live={"type": "boolean"},
        project=string,
        step_id={"type": "integer"},
        goal=string,
        steps={"type": "array", "items": {"type": "object", "required": ["title"], "properties": step}},
        evidence={"type": "array", "items": {"type": "object"}},
        note=string,
        brief={"type": "object"},
        messages={"type": "array"}, path=string, owner=string, next_action=string,
        available={"type": "object"}, required={"type": "array", "items": string}, calls={"type": "array"},
        response={"type": "object"}, text=string,
        value={}, metadata={"type": "object"}, budget={"type": "integer"}, reserve={"type": "integer"}, repair={"type": "boolean"},
    )
    return dict(
        name="augmentor",
        description=(
            "Hermes Augmentor operator. audit/doctor/probe check the Gemini -> Antigravity Tools proxy route "
            "(canonical /v1, no silent fallback, model health). plan/next/start/complete/fail drive a durable "
            "evidence-gated ledger for long-horizon coding. brief validates a worker brief. "
            "Read-only ops never edit config; URL repairs are an operator CLI action."
        ),
        parameters=dict(type="object", required=["op"], properties=props, additionalProperties=False),
    )


def _model(args: dict) -> str:
    return str(args.get("model") or DEFAULT_MODEL)


def handle(args: dict, **kwargs) -> str:
    op = str((args or {}).get("op") or "")
    model = _model(args or {})
    try:
        if op == "audit":
            return json.dumps(routing.audit_profile(_profile_dir()), indent=2)
        if op == "doctor":
            return json.dumps(doctor.run_doctor(
                _profile_dir(), model=model, live=bool(args.get("live", False)), health_path=_health_path(),
            ), indent=2)
        if op == "probe":
            audit = routing.audit_profile(_profile_dir())
            base = ""
            for src in audit["sources"].values():
                if src["values"]:
                    base = src["values"][0]
                    break
            result = routing.probe(routing.canonicalize(base or routing.CANONICAL_AGY_BASE), model=model)
            book = health.HealthBook(_health_path())
            chat = result["checks"]["chat"]
            book.record(model, int(chat["status"]) if chat["matches"] else 0,
                        None if chat["matches"] else "fallback_or_mismatch")
            return json.dumps(result, indent=2)
        if op == "health":
            return json.dumps(health.HealthBook(_health_path()).snapshot(), indent=2)
        if op in {"context_compact", "context_checkpoint"}:
            manager = context_mgr.ContextManager(int(args.get("budget") or 8192), reserve=int(args.get("reserve") or 256))
            messages = args.get("messages") or []
            if op == "context_compact":
                return json.dumps(manager.compact(messages), ensure_ascii=False, indent=2)
            result = manager.checkpoint(args.get("path") or str(_data_dir() / "context-checkpoint.json"), messages=messages,
                                        metadata=args.get("metadata") or {})
            return json.dumps(result, indent=2)
        if op in {"memory_status", "memory_write"}:
            guard = memory_guard.MemoryGuard(_effective_profile_dir(), owner=args.get("owner"), ledger_path=_data_dir() / "ledger.db")
            if op == "memory_status":
                return json.dumps(guard.status(), indent=2)
            target = args.get("path") or str(_data_dir() / "memory.json")
            guard.write_json(target, args.get("value", args.get("text", "")))
            return json.dumps({"ok": True, "path": str(target)})
        if op == "tool_preflight":
            return json.dumps(tool_guard.ToolGuard(expected_model=args.get("model")).preflight(
                args.get("available") or {}, args.get("required") or [], args.get("calls") or []), indent=2)
        if op == "tool_assert":
            return json.dumps(tool_guard.ToolGuard(expected_model=args.get("model")).assert_response(
                args.get("response") or {}, requested_model=args.get("model")), indent=2)
        if op == "plugin_doctor":
            return json.dumps(installer_doctor(_profile_dir(), repair=bool(args.get("repair"))), indent=2)
        if op == "plugin_install":
            return json.dumps(installer_install(_profile_dir(), repair=bool(args.get("repair"))), indent=2)
        if op == "brief":
            brief = args.get("brief") or {}
            errors = delegation.validate_brief(brief)
            return json.dumps({"ok": not errors, "errors": errors,
                               "markdown": delegation.render_brief(brief) if not errors else ""}, indent=2)

        ledger = _ledger()
        try:
            project = str(args.get("project") or "")
            if op == "plan":
                steps = args.get("steps") or []
                errors = delegation.validate_plan(steps)
                if errors:
                    return json.dumps({"ok": False, "errors": errors})
                pid = ledger.create(str(args.get("goal") or ""), steps, root=str(_profile_dir()))
                return json.dumps({"ok": True, "project": pid, "steps": len(steps)})
            if op == "snapshot":
                return json.dumps(ledger.snapshot(project or None), indent=2)
            if op == "next":
                step = ledger.next_ready(project)
                return json.dumps({"ok": True, "next": step})
            if op == "start":
                return json.dumps({"ok": ledger.start(int(args.get("step_id") or 0))})
            if op == "complete":
                ok, reason = ledger.complete(int(args.get("step_id") or 0), args.get("evidence") or [])
                return json.dumps({"ok": ok, "reason": reason})
            if op == "fail":
                return json.dumps(ledger.fail(int(args.get("step_id") or 0), str(args.get("note") or "")))
            return json.dumps({"ok": False, "error": f"unknown op {op!r}"})
        finally:
            ledger.close()
    except Exception as exc:  # never leak tracebacks into the conversation
        return json.dumps({"ok": False, "error": evidence.redact(f"{type(exc).__name__}: {exc}")[:300]})


def register(ctx) -> None:
    def ready() -> bool:
        return callable(getattr(ctx, "register_tool", None))

    ctx.register_tool(name="augmentor", toolset="augmentor", schema=_schema(), handler=handle, check_fn=ready)
    skill = Path(__file__).with_name("SKILL.md")
    if skill.exists() and callable(getattr(ctx, "register_skill", None)):
        ctx.register_skill(
            "guide", skill,
            description="Use the unified Augmentor: routing doctor, evidence-gated ledger, delegation briefs.",
        )
