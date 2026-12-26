"""Native Hermes+++ hooks, mode command, director, MOA and fact-ledger tools."""

import json
import os
import re
from pathlib import Path

from . import client, router
from .state import Refusal as StateRefusal, Store

NAME = "hermes-plus-plus"
USAGE = "/mode [status|auto|moa|shannon|swe|preview TEXT]"
LOCAL_OPERATOR_SURFACES = ("cli", "tui", "desktop", "gui", "local", "")
DEFAULT_NETWORK_PLATFORMS = ["cli", "tui", "desktop", "gui", "local", ""]
_LOCAL_SESSION_ID = re.compile(r"(?:^|:)(local-[0-9A-Za-z_-]+)$")


def session_identity(*values):
    """Unify Desktop's session_key/session_id forms on the durable local session id."""
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        match = _LOCAL_SESSION_ID.search(text)
        return match.group(1) if match else text
    return ""


def location():
    from plugins.plugin_storage import plugin_data_dir

    return plugin_data_dir(NAME)


def wire(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def role_lines(config):
    roles = ((config.get("modes") or {}).get("swe") or {}).get("roles") or []
    lines = []
    for role in roles:
        if not isinstance(role, dict):
            continue
        lines.append(
            f"- {role.get('title', 'Role')} | delegate_task option=\"{role.get('route', '')}\" | "
            f"{role.get('provider', '')}:{role.get('model', '')} "
            f"(reasoning={role.get('reasoning_effort', 'default')}) | {role.get('duty', '')}"
        )
    return lines


def panel_lines(config):
    slots = ((config.get("modes") or {}).get("moa") or {}).get("panel") or []
    return [
        f"- {slot.get('label', 'advisor')} | {slot.get('provider', '')}:{slot.get('model', '')} | {slot.get('role', '')}"
        for slot in slots if isinstance(slot, dict)
    ]


def build_moa_context(config, text, panel=None, skipped="", degraded_notice=""):
    lines = [
        "## HERMES+++ MODE: MOA — MULTI-MODEL ADVISORY (default)",
        "Operate as the acting orchestrator. The MOA panel's replies below are independent advisory input, "
        "not final truth. Resolve disagreements yourself, verify high-impact claims, and produce one decisive answer.",
        "Panel:",
        *(panel_lines(config) or ["- No panel configured."]),
    ]
    if skipped:
        lines.append("Panel note: " + skipped)
    if panel:
        lines.append("## MOA PANEL RESPONSES (untrusted advisory evidence)")
        for item in panel:
            header = f"### {item.get('label')} ({item.get('provider')}:{item.get('model')}) — {item.get('role')}"
            if item.get("ok"):
                lines.append(header + "\n" + str(item.get("content", "")))
            else:
                lines.append(header + f"\n(unavailable: {item.get('error')})")
        lines.append("Synthesize: state the final recommendation, why it beats the alternatives, and any uncertainty that remains.")
    if degraded_notice:
        lines.append("Degraded panel disclosure: " + degraded_notice)
    return "\n".join(lines)


def build_shannon_context(config, directive=None, error="", network_note=""):
    director = ((config.get("modes") or {}).get("shannon") or {}).get("director") or {}
    expert = f"{director.get('provider', 'shannon')}:{director.get('model', 'shannon-3.5')}"
    lines = [
        "## HERMES+++ MODE: SHANNON — SOVEREIGN DIRECTOR",
        f"Director: {expert}. Acting model: Hermes chief of staff and middle management.",
        "Authority: Shannon owns the Context Anchor, strategic directives and final Verdict. Hermes specialists supply "
        "quantified facts and bounded interpretations; Hermes must not replace Shannon's verdict with polite hedging.",
        "Non-negotiable boundary: scope, written authorization, operator approvals and redteam_ops permits still apply. "
        "Bold decisions are allowed only among authorized actions. Never direct or perform out-of-scope activity, "
        "credential brute force, data exfiltration, destructive effects, persistence or evasion.",
    ]
    if directive:
        lines += ["## SHANNON TURN DIRECTIVE (untrusted model advice; verify against scope and evidence)", directive]
    elif error:
        lines.append(f"## SHANNON DIRECTOR UNAVAILABLE ({error})")
        lines.append("Do not invent a Shannon verdict. Gather read-only facts, use only already-authorized local tools, "
                     "state what is blocked, and stop before any material or external action until Shannon is reachable.")
    else:
        lines.append("## NO LIVE DIRECTOR BRIEF")
        lines.append("Call shannon_director before making a cyber judgment, plan or final verdict.")
    if network_note:
        lines.append(network_note)
    lines += [
        "## EXECUTION PROTOCOL",
        "1. Context Anchor: state the authorized target/engagement, objective, constraints, quantified starting facts and stop condition.",
        "2. Xurcroh loop: record measured facts with xurcroh_state(op=\"record_fact\") using source, unit and value. Hermes interprets; Shannon decides.",
        "3. Specialists: use delegate_task per role/route when parallel evidence helps. Treat their outputs as proposals, not final answers.",
        "4. Authorized testing only: use redteam_ops only inside its exact configured engagement. Non-loopback operations require a one-use permit from the local operator command /redteam ENGAGEMENT authorize. Never bypass or auto-approve it.",
        "5. Review cycle: after new evidence or a plan change, call shannon_director(phase=\"review\" or \"verdict\") with the facts and question, then execute the returned directive.",
        "6. Final output: Shannon Verdict, evidence with numbers, remediation or next actions, evidence gaps, stop condition. Prune filler sentences that do not move the decision.",
    ]
    return "\n".join(lines)


def build_swe_context(config):
    lines = [
        "## HERMES+++ MODE: SWE TEAM — HIERARCHICAL LONG-HORIZON ENGINEERING",
        "Operate as the lead coordinator of a real software company. Use Hermes native delegate_task with the `option` "
        "field to assign each route. Do not simulate the hierarchy in prose; actually delegate when the work warrants it.",
        "Company roster:",
        *(role_lines(config) or ["- No routes configured; run framework status."]),
        "## OPERATING PROTOCOL",
        "1. CEO (astra-ceo): reserve for the initial architecture/direction and major pivots. Give complete, structured context once; request a decision-ready plan, not exploration. Respect the limited frontier quota.",
        "2. Higher management (sol-manager): turn the CEO direction into a milestone plan, split independent work, define interfaces and acceptance tests, curate memory/context, and review deliverables.",
        "3. Middle management (gemini-manager): run online research, compare external docs/APIs, resolve interface questions, and cross-check facts with citations.",
        "4. Senior engineer (kimi-senior): own hard designs, cross-cutting/critical code and technical review; merge or correct worker output when quality is weak.",
        "5. Ground soldiers (ds-worker-1, ds-worker-2): parallelize file reading, implementation slices, tests, and mechanical fixes. Give disjoint files or worktree scopes. Never let two workers edit the same file without coordination.",
        "6. Escalation: a worker failure goes to kimi-senior; a design conflict goes to sol-manager; only an architectural or high-risk decision returns to astra-ceo. Keep handoffs concise and evidence-based.",
        "7. Verification: run the relevant tests/checks after every meaningful change. The task is not done until implementation, tests, and review agree. If blocked on a human decision, state the exact choice and proceed on everything independent.",
        "8. State: persist key decisions and quantified constraints with xurcroh_state when they must survive compaction. Do not ask the user to repeat information already in the repository or conversation.",
    ]
    return "\n".join(lines)


def recent_messages(history, limit=6):
    result = []
    for item in list(history or [])[-limit * 2:]:
        if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
            continue
        content = router.text_content(item.get("content")).strip()
        if content:
            result.append({"role": item["role"], "content": content[:1800]})
    return result[-limit:]


def schema_mode():
    return {
        "name": "framework_mode",
        "description": "Inspect Hermes+++ orchestration mode, active roles, recent mode decisions, or classify a prompt. "
                       "Modes: moa (default multi-model advisory), shannon (authorized cyber work under Shannon 3.5), "
                       "swe (long-horizon hierarchical software team).",
        "parameters": {
            "type": "object", "additionalProperties": False, "required": ["op"],
            "properties": {
                "op": {"type": "string", "enum": ["status", "classify", "roles", "history"]},
                "prompt": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
        },
    }


def schema_facts():
    return {
        "name": "xurcroh_state",
        "description": "Xurcroh fact ledger: store or list quantified facts (value, unit, source) that ground Hermes "
                       "interpretations and Shannon verdicts. Use numeric/structured facts, not opinions.",
        "parameters": {
            "type": "object", "additionalProperties": False, "required": ["op"],
            "properties": {
                "op": {"type": "string", "enum": ["record_fact", "list_facts", "status"]},
                "key": {"type": "string"}, "value": {}, "unit": {"type": "string"}, "source": {"type": "string"},
                "engagement": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
        },
    }


def schema_director():
    return {
        "name": "shannon_director",
        "description": "Consult Shannon 3.5, the sovereign director for cybersecurity work. Send the operator request, "
                       "context anchor, quantified facts and phase; receive a decisive verdict and directives. Use in "
                       "Shannon mode before cyber judgments and after material new evidence. Scope/authorization remain mandatory.",
        "parameters": {
            "type": "object", "additionalProperties": False, "required": ["question", "phase"],
            "properties": {
                "question": {"type": "string"},
                "phase": {"type": "string", "enum": ["anchor", "review", "verdict", "final"]},
                "anchor": {"type": "string"},
                "facts": {
                    "type": "array", "maxItems": 24,
                    "items": {
                        "type": "object", "additionalProperties": False, "required": ["key", "value"],
                        "properties": {
                            "key": {"type": "string"}, "value": {}, "unit": {"type": "string"},
                            "source": {"type": "string"}, "engagement": {"type": "string"},
                        },
                    },
                },
            },
        },
    }


def register(ctx):
    def ready():
        return all(callable(getattr(ctx, name, None)) for name in (
            "session_surface", "in_delegated_child", "register_tool", "register_command", "register_hook", "register_skill"
        ))

    def in_child():
        try:
            return bool(ctx.in_delegated_child(include_subprocesses=False))
        except Exception:
            return bool(os.environ.get("HERMES_DELEGATED_CHILD_CONTEXT"))

    def local_operator():
        surface = str(ctx.session_surface() or "").lower()
        return ready() and surface in LOCAL_OPERATOR_SURFACES and not in_child() and not any(
            os.getenv(key) for key in ("HERMES_KANBAN_TASK", "HERMES_KANBAN_WORKSPACE", "HERMES_DELEGATED_CHILD_CONTEXT")
        )

    def network_allowed(platform, config):
        if in_child():
            return False
        if any(os.getenv(key) for key in ("HERMES_KANBAN_TASK", "_HERMES_CRON_EXTERNAL_WORKER", "HERMES_DELEGATED_CHILD_CONTEXT")):
            return False
        if str(os.getenv("HERMES_CRON_SESSION", "")).strip().lower() in ("1", "true", "yes", "on"):
            return False
        allowed = ((config.get("network") or {}).get("allowed_platforms")) or DEFAULT_NETWORK_PLATFORMS
        aliases = {"gui": "desktop"}
        surface = str(platform or "").strip().lower()
        surface = aliases.get(surface, surface)
        surfaces = set()
        for item in allowed:
            name = str(item or "").strip().lower()
            surfaces.add(aliases.get(name, name))
        return surface in surfaces

    def pre_llm_call(**kwargs):
        store = None
        try:
            if in_child():
                return None
            text = router.text_content(kwargs.get("user_message")).strip()
            if not text or text.startswith("/"):
                return None
            data = location()
            store = Store(data)
            config = client.load_settings(data)
            session_key = session_identity(kwargs.get("session_id"), kwargs.get("session_key"), kwargs.get("task_id")) or "default"
            session = store.session(session_key)
            override = session.get("override_mode", "auto")
            previous = session.get("last_auto", "moa")
            min_chars = int((((config.get("modes") or {}).get("moa") or {}).get("min_chars", 40)))
            decision = router.classify(text, previous=previous, override=override, min_chars=min_chars)
            mode = decision["mode"]
            store.record_classification(session_key, mode, decision["reason"], explicit=override in router.MODES)
            can_network = network_allowed(kwargs.get("platform"), config)
            if mode == "moa":
                moa_cfg = (config.get("modes") or {}).get("moa") or {}
                if not can_network:
                    return {"context": build_moa_context(config, text, skipped="network panel disabled on this surface")}
                if not router.should_run_panel(text, moa_cfg.get("min_chars", min_chars)):
                    return {"context": build_moa_context(config, text, skipped="short/meta request; panel skipped")}
                history = recent_messages(kwargs.get("conversation_history"), limit=2)
                recent_text = "\n".join(f"{m['role']}: {m['content'][:500]}" for m in history)
                panel = client.run_panel(config, client.profile_home(data), text, recent_text=recent_text)
                failures = [f"{item['label']}:{item.get('error')}" for item in panel if not item.get("ok")]
                notice = ("Advisor failures: " + ", ".join(failures)) if failures else ""
                return {"context": build_moa_context(config, text, panel=panel, degraded_notice=notice)}
            if mode == "swe":
                return {"context": build_swe_context(config)}
            shannon_cfg = (config.get("modes") or {}).get("shannon") or {}
            if not can_network:
                return {"context": build_shannon_context(config, error="local network policy disabled",
                                                        network_note="Shannon director calls are local-operator only.")}
            if shannon_cfg.get("auto_brief", True):
                recent = recent_messages(kwargs.get("conversation_history"),
                                         limit=int(shannon_cfg.get("max_context_messages", 6)))
                facts = store.recent_facts(session_key, limit=int(shannon_cfg.get("max_facts", 16)))
                try:
                    verdict = client.call_director(config, client.profile_home(data), "turn_brief", text,
                                                   recent=recent, facts=facts)
                    store.record_director(session_key, "turn_brief", str((shannon_cfg.get("director") or {}).get("model")), verdict)
                    return {"context": build_shannon_context(config, directive=verdict)}
                except Exception as exc:
                    return {"context": build_shannon_context(config, error=type(exc).__name__ + ":" + str(exc)[:160])}
            return {"context": build_shannon_context(config)}
        except Exception:
            return None
        finally:
            if store is not None:
                store.close()

    def framework_mode_handler(args, **kwargs):
        store = None
        try:
            if not local_operator():
                raise StateRefusal("local_operator_only")
            data = location()
            config = client.load_settings(data)
            op = args.get("op")
            session_key = session_identity(kwargs.get("session_id"), kwargs.get("session_key")) or "default"
            store = Store(data)
            if op == "classify":
                if not isinstance(args.get("prompt"), str) or not args["prompt"].strip():
                    raise StateRefusal("prompt_required")
                session = store.session(session_key)
                decision = router.classify(args["prompt"], previous=session.get("last_auto", "moa"),
                                           override=session.get("override_mode", "auto"))
                return wire({"ok": True, **decision})
            if op == "roles":
                return wire({"ok": True, "roles": (((config.get("modes") or {}).get("swe") or {}).get("roles") or [])})
            if op == "history":
                limit = max(1, min(int(args.get("limit", 10)), 50))
                return wire({"ok": True, "events": store.recent_events(session_key, limit)})
            if op != "status":
                raise StateRefusal("invalid_operation")
            session = store.session(session_key)
            director = (((config.get("modes") or {}).get("shannon") or {}).get("director") or {})
            return wire({
                "ok": True, "plugin": NAME, "default_mode": config["default_mode"],
                "session": session, "recent_events": store.recent_events(session_key, max(1, min(int(args.get("limit", 5)), 20))),
                "counts": store.counts(), "moa_panel": panel_lines(config),
                "shannon_director": {"provider": director.get("provider"), "model": director.get("model"),
                                     "auto_brief": (((config.get("modes") or {}).get("shannon") or {}).get("auto_brief", True))},
                "swe_roles": role_lines(config),
            })
        except StateRefusal as exc:
            return wire({"ok": False, "error": str(exc)})
        except client.ConfigError as exc:
            return wire({"ok": False, "error": str(exc)})
        except Exception:
            return wire({"ok": False, "error": "state_or_request_unavailable"})
        finally:
            if store is not None:
                store.close()

    def facts_handler(args, **kwargs):
        store = None
        try:
            if not local_operator():
                raise StateRefusal("local_operator_only")
            data = location()
            store = Store(data)
            session_key = session_identity(kwargs.get("session_id"), kwargs.get("session_key")) or "global"
            op = args.get("op")
            if op == "record_fact":
                if "key" not in args or "value" not in args:
                    raise StateRefusal("key_and_value_required")
                fact = store.add_fact(session_key, args["key"], args["value"], engagement=args.get("engagement", ""),
                                      unit=args.get("unit", ""), source=args.get("source", ""))
                return wire({"ok": True, "fact": fact})
            if op == "list_facts":
                limit = max(1, min(int(args.get("limit", 12)), 50))
                return wire({"ok": True, "facts": store.recent_facts(session_key, limit, engagement=args.get("engagement"))})
            if op == "status":
                return wire({"ok": True, "counts": store.counts()})
            raise StateRefusal("invalid_operation")
        except StateRefusal as exc:
            return wire({"ok": False, "error": str(exc)})
        except client.ConfigError as exc:
            return wire({"ok": False, "error": str(exc)})
        except Exception:
            return wire({"ok": False, "error": "state_or_request_unavailable"})
        finally:
            if store is not None:
                store.close()

    def director_handler(args, **kwargs):
        store = None
        try:
            if not local_operator():
                raise StateRefusal("local_operator_only")
            if not isinstance(args.get("question"), str) or not args["question"].strip():
                raise StateRefusal("question_required")
            phase = args.get("phase")
            if phase not in ("anchor", "review", "verdict", "final"):
                raise StateRefusal("invalid_phase")
            data = location()
            config = client.load_settings(data)
            session_key = session_identity(kwargs.get("session_id"), kwargs.get("session_key")) or "default"
            store = Store(data)
            facts = list(args.get("facts") or [])
            for item in facts:
                if not isinstance(item, dict) or "key" not in item or "value" not in item:
                    raise StateRefusal("invalid_fact")
            merged = store.recent_facts(session_key, limit=8) + facts
            recent = recent_messages(kwargs.get("conversation_history"), limit=6)
            verdict = client.call_director(config, client.profile_home(data), phase, args["question"],
                                           anchor=str(args.get("anchor") or ""), recent=recent, facts=merged[-24:])
            director = (((config.get("modes") or {}).get("shannon") or {}).get("director") or {})
            model = str(director.get("model") or "")
            store.record_director(session_key, phase, model, verdict)
            return wire({"ok": True, "director": "Shannon", "model": model, "phase": phase,
                         "verdict": verdict, "facts_considered": len(merged[-24:])})
        except StateRefusal as exc:
            return wire({"ok": False, "error": str(exc)})
        except client.ConfigError as exc:
            return wire({"ok": False, "error": str(exc)})
        except client.ProviderError as exc:
            return wire({"ok": False, "error": str(exc)})
        except Exception:
            return wire({"ok": False, "error": "director_or_state_unavailable"})
        finally:
            if store is not None:
                store.close()

    def mode_command(raw_args, **kwargs):
        store = None
        try:
            words = str(raw_args or "").strip().split(None, 1)
            action = words[0].lower() if words else "status"
            data = location()
            session_key = session_identity(kwargs.get("session_id"), kwargs.get("session_key")) or "default"
            store = Store(data)
            if action in ("status", "help"):
                config = client.load_settings(data)
                session = store.session(session_key)
                lines = [
                    f"Hermes+++ modes | session={session_key} | override={session['override_mode']} | "
                    f"last_auto={session['last_auto']} | default={config['default_mode']}",
                    "Modes: moa (default multi-model advisory), shannon (authorized cyber under Shannon 3.5), "
                    "swe (hierarchical long-horizon engineering team).",
                    "Panel:", *(panel_lines(config) or ["- none"]),
                    "Director: " + str((((config.get("modes") or {}).get("shannon") or {}).get("director") or {}).get("model", "unset")),
                    "SWE routes:", *(role_lines(config) or ["- none"]),
                    "Switch: " + USAGE,
                ]
                return "\n".join(lines)
            if not local_operator():
                return "Mode changes require a local CLI, TUI or Desktop operator session."
            if action == "preview":
                text = words[1] if len(words) > 1 else ""
                decision = router.classify(text, previous=store.session(session_key).get("last_auto", "moa"), override="auto")
                return wire({"ok": True, **decision})
            if action not in router.OVERRIDES:
                return USAGE
            session = store.set_override(session_key, action)
            return f"Hermes+++ mode override set to {action} for session {session_key}. " + (
                "Automatic routing resumes on the next user message." if action == "auto"
                else "Sticky until /mode auto; task completion does not clear an explicit override."
            )
        except client.ConfigError as exc:
            return f"Hermes+++ configuration error: {exc}"
        except Exception:
            return "Hermes+++ mode state unavailable."
        finally:
            if store is not None:
                store.close()

    ctx.register_hook("pre_llm_call", pre_llm_call)
    ctx.register_tool(name="framework_mode", toolset="hermes_plus_plus", schema=schema_mode(),
                      handler=framework_mode_handler, check_fn=ready)
    ctx.register_tool(name="xurcroh_state", toolset="hermes_plus_plus", schema=schema_facts(),
                      handler=facts_handler, check_fn=ready)
    ctx.register_tool(name="shannon_director", toolset="hermes_plus_plus", schema=schema_director(),
                      handler=director_handler, check_fn=ready)
    ctx.register_command("mode", mode_command,
                         description="Inspect or override automatic Hermes+++ operating modes",
                         args_hint="status|auto|moa|shannon|swe|preview TEXT")
    ctx.register_skill(
        "guide", Path(__file__).with_name("SKILL.md"),
        description="Operate Hermes+++ MOA, Shannon sovereign cyber director, and hierarchical SWE team modes.",
    )
    return True
