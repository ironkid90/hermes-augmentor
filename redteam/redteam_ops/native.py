"""Local-operator adapter for explicitly authorized security assessments."""

import json
import os
import sqlite3
from pathlib import Path

from .engine import Engine
from .policy import Refusal

NAME = "redteam-ops"


def location():
    from plugins.plugin_storage import plugin_data_dir

    return plugin_data_dir(NAME)


def wire(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def schema():
    string = {"type": "string"}
    return {
        "name": "redteam_ops",
        "description": (
            "Authorized, bounded pentest probes. Read redteam-ops:guide. status and plan expose engagement limits; "
            "run performs only configured non-destructive tcp/http/tls/sqli/xss checks against an exact allowed target; "
            "report retrieves redacted evidence. Non-loopback runs require a one-use permit from /redteam ENGAGEMENT authorize. "
            "Never infer authorization, broaden scope, brute force credentials, exfiltrate data, persist, evade or cause damage."
        ),
        "parameters": {
            "type": "object",
            "required": ["op", "engagement"],
            "additionalProperties": False,
            "properties": {
                "op": {"type": "string", "enum": ["status", "plan", "run", "report"]},
                "engagement": string,
                "permit": string,
                "module": {"type": "string", "enum": ["tcp", "http", "tls", "sqli", "xss"]},
                "target": string,
                "port": {"type": "integer", "minimum": 1, "maximum": 65535},
                "path": string,
                "parameter": string,
                "scheme": {"type": "string", "enum": ["http", "https"]},
                "run_id": string,
            },
        },
    }


def register(ctx):
    def ready():
        return all(callable(getattr(ctx, name, None)) for name in (
            "session_surface", "in_delegated_child", "register_tool", "register_command"
        ))

    def local_operator():
        return (
            ready()
            and ctx.session_surface() in ("cli", "tui", "desktop", "local", "")
            and not ctx.in_delegated_child(include_subprocesses=False)
            and not any(os.getenv(key) for key in (
                "HERMES_KANBAN_TASK", "HERMES_KANBAN_WORKSPACE", "HERMES_DELEGATED_CHILD_CONTEXT"
            ))
        )

    def invoke(value, operator=False):
        engine = None
        try:
            if not local_operator():
                raise Refusal("local_operator_only")
            if operator:
                parts = value.strip().split()
                if len(parts) != 2 or parts[1] not in ("status", "authorize", "revoke"):
                    raise Refusal("command_syntax")
                engagement, op = parts
                request = {}
            else:
                if not isinstance(value, dict):
                    raise Refusal("invalid_request")
                request = dict(value)
                engagement = request.pop("engagement", None)
                op = request.pop("op", None)
            engine = Engine(location())
            if op in ("authorize", "revoke") and not operator:
                raise Refusal("operator_command_required")
            if op in ("status", "plan"):
                if request:
                    raise Refusal("invalid_request")
                result = engine.summary(engagement)
            elif op == "authorize":
                if request:
                    raise Refusal("invalid_request")
                result = engine.authorize(engagement)
            elif op == "revoke":
                if request:
                    raise Refusal("invalid_request")
                result = engine.revoke(engagement)
            elif op == "run":
                allowed = {"permit", "module", "target", "port", "path", "parameter", "scheme"}
                if not request.keys() <= allowed or not {"module", "target"} <= request.keys():
                    raise Refusal("invalid_request")
                result = engine.run(engagement, **request)
            elif op == "report":
                if request.keys() != {"run_id"}:
                    raise Refusal("invalid_request")
                result = engine.report(engagement, request["run_id"])
            else:
                raise Refusal("operator_command_required")
            return wire({"ok": True, **result})
        except Refusal as exc:
            return wire({"ok": False, "error": str(exc)})
        except sqlite3.Error:
            return wire({"ok": False, "error": "storage_busy_or_unavailable"})
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            return wire({"ok": False, "error": "configuration_or_request_unavailable"})
        finally:
            if engine is not None:
                engine.close()

    def handle(args, **kwargs):
        return invoke(args)

    def command(raw_args, **kwargs):
        return invoke(raw_args, True)

    ctx.register_tool(name="redteam_ops", toolset="redteam_ops", schema=schema(), handler=handle, check_fn=ready)
    ctx.register_command(
        "redteam", command,
        description="Authorize or inspect bounded local red-team engagements",
        args_hint="<engagement> status|authorize|revoke",
    )
    ctx.register_skill(
        "guide", Path(__file__).with_name("SKILL.md"),
        description="Run an explicitly authorized, bounded pentest and preserve redacted evidence.",
    )
    return True
