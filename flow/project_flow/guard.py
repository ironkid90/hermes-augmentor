"""Additional hook for workers where this plugin and stage list are enabled.
Not an OS sandbox. Never change policy in ordinary Hermes workspaces.
"""

import json
import os
import re
from pathlib import Path

from .safety import ordinary, text, unique

BLOCKED = {
    "kanban_create",
    "kanban_link",
    "kanban_unblock",
    "kanban_schedule",
    "kanban_request_review",
    "kanban_request_changes",
    "kanban_attach",
    "kanban_attach_url",
    "delegate_task",
    "computer_use",
    "browser_exec",
    "browser_vault",
    "cronjob",
    "cronjob_manage",
    "send_message",
    "project_flow",
    "manage_connections",
    "skill_manage",
    "memory",
}


def hook(ctx, location):
    def guard(tool_name="", args=None, **kw):
        if tool_name not in BLOCKED and tool_name not in ("kanban_complete", "terminal"):
            return None
        try:
            candidates = [os.getenv("HERMES_KANBAN_WORKSPACE")]
            try:
                candidates.append(ctx.session_cwd())
            except Exception:
                pass
            stages = set()
            for raw in candidates:
                if not raw:
                    continue
                p = Path(raw)
                for part in (p, *p.parents):
                    if part.name.startswith("job-") and re.fullmatch(
                        "flow-[0-9a-f]{12}", part.parent.name
                    ):
                        stages.add(part.parent.parent)
            if not stages:
                return None
            src = location() / "settings.json"
            if not src.exists() or ordinary(src).st_size > 131072:
                return None
            settings = json.loads(src.read_text("utf-8-sig"), object_pairs_hook=unique)
            allowed = {Path(p["stage"]) for p in settings["projects"].values()}
            if settings.get("version") != 1 or not allowed.intersection(stages):
                return None
        except Exception:
            return None
        if (
            tool_name == "terminal"
            and isinstance(args, dict)
            and not any(args.get(k) for k in ("persist_on_release", "background"))
        ):
            return None
        if tool_name == "kanban_complete":
            try:
                text(args["metadata"]["verification"], 512)
                if not args.get("artifacts") and not args.get("created_cards"):
                    return None
            except (ValueError, TypeError, KeyError):
                pass
            return {
                "action": "block",
                "message": "Provide short, non-sensitive metadata.verification evidence; no attachments or child cards.",
            }
        return {
            "action": "block",
            "message": "Not permitted in a managed Project Flow job. Block the card if operator input is needed.",
        }

    return guard
