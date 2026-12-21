"""Doctor #9 -- three-agent profile hygiene: model, base URL, fallbacks, memory, prompt contract.

Usage:
  python -m augmentor.hygiene --root <HERMES_HOME>
  python -m augmentor.hygiene --profile <dir> --handle <name> [--profile ... --handle ...]
Exit code 0 when every profile is clean, 1 otherwise.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from .routing import CANONICAL_AGY_BASE, GEMINI_PROVIDERS, canonicalize

CONTRACT_MARK = "Roster & operating contract"
_BARE_AGY = re.compile(r"127\.0\.0\.1:8045(?!/v1)")

DEFAULT_PROFILES = (("hermes", "", "hermes"), ("dot-staging", "profiles/dot-staging", "dot-staging"),
                    ("agent2", "profiles/agent2", "agent2"))


def _load_yaml(path: Path) -> dict:
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(path.read_text(encoding="utf-8", errors="replace")) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _delegation_default(delegation: dict) -> tuple[str, list[str]]:
    """Return (default worker route, known option names) for either backend shape."""
    backends = (delegation or {}).get("backends") if isinstance(delegation, dict) else None
    backends = backends if isinstance(backends, dict) else {}
    mm = backends.get("model_map") if isinstance(backends.get("model_map"), dict) else {}
    pr = backends.get("profile_routes") if isinstance(backends.get("profile_routes"), dict) else {}
    if mm:
        names = [str(o.get("name")) for o in (mm.get("options") or []) if isinstance(o, dict)]
        return str(mm.get("default") or ""), names
    if pr:
        names = [str(p.get("name")) for p in (pr.get("profiles") or []) if isinstance(p, dict)]
        return str(pr.get("default") or ""), names
    return str((delegation or {}).get("default") or ""), []


def profile_hygiene(profile_dir: str | Path, handle: str) -> dict:
    p = Path(profile_dir)
    cfg = _load_yaml(p / "config.yaml")
    model = cfg.get("model") if isinstance(cfg.get("model"), dict) else {}
    provider = str(model.get("provider") or "").strip().lower()
    model_name = str(model.get("default") or "").strip()
    base_url = str(model.get("base_url") or "").strip()
    issues: list[str] = []

    if provider in GEMINI_PROVIDERS:
        if canonicalize(base_url) != CANONICAL_AGY_BASE or base_url != CANONICAL_AGY_BASE:
            issues.append(f"gemini base_url must be {CANONICAL_AGY_BASE} (got {base_url or '<empty>'})")

    fallbacks = [f"{f.get('provider')}/{f.get('model')}" for f in (cfg.get("fallback_providers") or [])
                 if isinstance(f, dict)]
    if not fallbacks:
        issues.append("no fallback_providers configured (fallbacks must be visible, not absent)")
    primary_key = f"{provider}/{model_name}".lower()
    if any(str(f).lower() == primary_key for f in fallbacks):
        issues.append("primary model is duplicated in fallback_providers (wastes the first fallback slot)")
    for needle in [model_name] + fallbacks:
        if "carbon" in str(needle).lower():
            issues.append(f"gemini-4-carbon* must not be a primary/fallback route: {needle}")

    memory = cfg.get("memory") if isinstance(cfg.get("memory"), dict) else {}
    memory_provider = str(memory.get("provider") or "").strip()

    delegation = cfg.get("delegation") if isinstance(cfg.get("delegation"), dict) else {}
    default_worker, worker_names = _delegation_default(delegation)
    if not default_worker:
        issues.append("delegation default worker route is missing")
    elif worker_names and default_worker not in worker_names:
        issues.append(f"delegation default {default_worker!r} is not among its options")

    soul_path = p / "SOUL.md"
    soul = soul_path.read_text(encoding="utf-8", errors="replace") if soul_path.exists() else ""
    if not soul.strip():
        issues.append("SOUL.md is missing or empty")
    else:
        if CONTRACT_MARK not in soul:
            issues.append("SOUL.md has no 'Roster & operating contract' block")
        if f"@{handle}" not in soul:
            issues.append(f"SOUL.md does not name @{handle}")
        if _BARE_AGY.search(soul):
            issues.append("SOUL.md contains a bare 127.0.0.1:8045 URL without /v1")

    return {
        "handle": handle, "profile": str(p), "provider": provider, "model": model_name,
        "base_url": base_url, "fallbacks": fallbacks, "memory_provider": memory_provider or "(none)",
        "delegation_default": default_worker, "delegation_backend": str(delegation.get("backend") or ""),
        "soul_exists": bool(soul.strip()), "issues": issues, "ok": not issues,
    }


def run_hygiene(root: str | Path, profiles=None) -> dict:
    root_path = Path(root)
    rows = []
    for handle, rel, _name in (profiles or DEFAULT_PROFILES):
        target = root_path / rel if rel else root_path
        rows.append(profile_hygiene(target, handle))
    return {"root": str(root_path), "profiles": rows, "ok": all(r["ok"] for r in rows)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="augmentor.hygiene")
    parser.add_argument("--root", default=None, help="Hermes home (contains profiles/)")
    parser.add_argument("--profile", action="append", default=[], help="explicit profile dir")
    parser.add_argument("--handle", action="append", default=[], help="handle for the matching --profile")
    args = parser.parse_args(argv)

    if args.profile:
        rows = [profile_hygiene(p, args.handle[i] if i < len(args.handle) else p)
                for i, p in enumerate(args.profile)]
        report = {"root": "(explicit)", "profiles": rows, "ok": all(r["ok"] for r in rows)}
    else:
        report = run_hygiene(args.root or ".")

    for r in report["profiles"]:
        print(f"== @{r['handle']}  ok={r['ok']}")
        print(f"   model={r['provider']}/{r['model']} base={r['base_url']}")
        print(f"   fallbacks={r['fallbacks'][:1]} (+{max(0, len(r['fallbacks']) - 1)} more) "
              f"memory={r['memory_provider']} delegation={r['delegation_backend']}:{r['delegation_default']}")
        for issue in r["issues"]:
            print(f"   ISSUE: {issue}")
    print("RESULT:", "OK" if report["ok"] else "ISSUES FOUND")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
