"""Aggregate doctor for the Hermes Augmentor plugin.

Usage:
  python -m augmentor.doctor --profile <profile dir> [--live] [--fix] [--json]
Exit code 0 when every error-severity check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .health import HealthBook
from .routing import (
    CANONICAL_AGY_BASE, apply_fix, audit_profile, canonicalize, gateway_status, join_endpoint, probe,
)


def _active_base(audit: dict) -> str:
    for url in audit["sources"]["config.yaml"]["values"] + audit["sources"]["auth.json"]["values"] + audit["sources"][".env"]["values"]:
        if url:
            return canonicalize(url)
    return CANONICAL_AGY_BASE


def run_doctor(profile_dir, model: str = "gemini-4-neon", live: bool = True,
               timeout: float = 30.0, health_path=None) -> dict:
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str = "", severity: str = "error") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail), "severity": severity})

    base = canonicalize("http://127.0.0.1:8045")
    joined = join_endpoint(base, "/v1/chat/completions")
    add("url.canonicalize",
        base == CANONICAL_AGY_BASE and joined == CANONICAL_AGY_BASE + "/chat/completions" and "/v1/v1" not in joined,
        f"{base} + /v1/chat/completions -> {joined}")

    audit = audit_profile(profile_dir)
    if audit.get("applicable"):
        add("config.consistency", audit["consistent"], "; ".join(audit["issues"]) or "all sources canonical")
    else:
        add("config.consistency", True,
            f"profile does not route through the Antigravity proxy (provider={audit.get('provider') or 'unset'}); skipped",
            severity="info")

    gw = gateway_status(profile_dir)
    if gw["exists"]:
        if gw.get("stale"):
            add("gateway.stale_lock", False, f"gateway.lock PID {gw['pid']} is not running; restart/reconcile before trusting config", severity="warn")
        elif gw["drift"]:
            add("gateway.drift", False,
                f"changed after gateway start: {', '.join(gw['newer_files'])} (pid {gw['pid']}, started {gw['started_at']})",
                severity="warn")
        else:
            add("gateway.drift", True, f"pid {gw['pid']} started {gw['started_at']}")

    if live and not audit.get("applicable"):
        add("proxy.live", True,
            f"no Antigravity route configured (provider={audit.get('provider') or 'unset'}); proxy probe skipped",
            severity="info")
    if live and audit.get("applicable"):
        result = probe(_active_base(audit), model=model, timeout=timeout)
        c = result["checks"]
        add("proxy.models", c["models"]["ok"], f"HTTP {c['models']['status']} {c['models']['detail']}")
        add("proxy.chat", c["chat"]["ok"],
            f"HTTP {c['chat']['status']} returned={c['chat']['returned_model'] or '-'} matches={c['chat']['matches']}")
        add("proxy.stream", c["stream"]["ok"], f"HTTP {c['stream']['status']} {c['stream']['detail']}")
        add("proxy.tools", c["tools"]["ok"], f"HTTP {c['tools']['status']} calls={c['tools']['tool_calls'] or '-'} {c['tools']['detail']}")

    if health_path:
        hb = HealthBook(health_path)
        add("health.available", hb.available(model), f"model={model}")

    ok = all(c["ok"] for c in checks if c["severity"] == "error")
    return {"profile": str(profile_dir), "model": model, "live": bool(live), "checks": checks, "ok": ok}


def _default_profile() -> str:
    return os.environ.get("HERMES_HOME") or str(Path.home() / ".hermes")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="augmentor.doctor")
    parser.add_argument("--profile", default=_default_profile(), help="Hermes profile directory (HERMES_HOME)")
    parser.add_argument("--model", default="gemini-4-neon")
    parser.add_argument("--live", dest="live", action="store_true", default=True)
    parser.add_argument("--no-live", dest="live", action="store_false")
    parser.add_argument("--fix", action="store_true", help="operator only: rewrite URLs to canonical /v1")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.fix:
        changes = apply_fix(args.profile)
        for ch in changes:
            print(f"FIXED {ch['file']}: {ch['old']} -> {ch['new']}")
            print(f"backup: {ch['backup']}")
            print(ch["diff"].rstrip())
        if not changes:
            print("no URL changes needed")

    health_path = Path(args.profile) / "runtime" / "augmentor_health.json"
    report = run_doctor(args.profile, model=args.model, live=args.live, health_path=health_path)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for c in report["checks"]:
            mark = "PASS" if c["ok"] else ("WARN" if c["severity"] == "warn" else "FAIL")
            print(f"[{mark}] {c['name']}: {c['detail']}")
        print("RESULT:", "OK" if report["ok"] else "FAILED")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
