"""Doctor #9 -- three-agent profile hygiene: model, base URL, fallbacks, memory, prompt contract.

Usage:
  python -m augmentor.hygiene --root <HERMES_HOME>
  python -m augmentor.hygiene --profile <dir> --handle <name> [--profile ... --handle ...]
Exit code 0 when every profile is clean, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .routing import CANONICAL_AGY_BASE, GEMINI_PROVIDERS, canonicalize

CONTRACT_MARK = "Roster & operating contract"
_BARE_AGY = re.compile(r"127\.0\.0\.1:8045(?!/v1)")
_INT_RE = re.compile(r"[-+]?\d+$")
_FLOAT_RE = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+)(?:[eE][-+]?\d+)?$")
_NULLS = {"", "~", "null", "Null", "NULL"}
_BLOCK_SCALARS = {"|", ">", "|-", ">-", "|+", ">+"}

DEFAULT_PROFILES = (("hermes", "", "hermes"), ("dot-staging", "profiles/dot-staging", "dot-staging"),
                    ("agent2", "profiles/agent2", "agent2"))


def _strip_yaml_comment(line: str) -> str:
    quote = ""
    escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
            continue
        if quote:
            if char == "\\" and quote == '"':
                escaped = True
            elif char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == "#" and (index == 0 or line[index - 1].isspace()):
            return line[:index].rstrip()
    return line.rstrip()


def _split_yaml_key(text: str):
    quote = ""
    escaped = False
    for index, char in enumerate(text):
        if escaped:
            escaped = False
            continue
        if quote:
            if char == "\\" and quote == '"':
                escaped = True
            elif char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == ":" and (index + 1 == len(text) or text[index + 1].isspace()):
            return _yaml_scalar(text[:index].strip(), keys=True), text[index + 1:].strip()
    return None


def _split_yaml_inline(text: str) -> list[str]:
    items, current, quote, escaped, depth = [], [], "", False, 0
    for char in text:
        if escaped:
            current.append(char)
            escaped = False
            continue
        if quote:
            current.append(char)
            if char == "\\" and quote == '"':
                escaped = True
            elif char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
            current.append(char)
        elif char in "[{":
            depth += 1
            current.append(char)
        elif char in "]}":
            depth -= 1
            current.append(char)
        elif char == "," and depth == 0:
            items.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    if "".join(current).strip():
        items.append("".join(current).strip())
    return items


def _yaml_scalar(text: str, keys: bool = False):
    text = text.strip()
    if not text:
        return None if keys else ""
    if text in _NULLS:
        return None
    if text in ("[]", "{}"):
        return [] if text == "[]" else {}
    if len(text) >= 2 and text[0] == text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if len(text) >= 2 and text[0] == text[-1] == '"':
        try:
            return json.loads(text)
        except Exception:
            return text[1:-1]
    if text.startswith("[") and text.endswith("]"):
        return [_yaml_scalar(item) for item in _split_yaml_inline(text[1:-1])]
    if text.startswith("{") and text.endswith("}"):
        mapping = {}
        for item in _split_yaml_inline(text[1:-1]):
            pair = _split_yaml_key(item)
            if pair is not None:
                mapping[pair[0]] = _yaml_scalar(pair[1])
        return mapping
    if keys:
        return text
    lowered = text.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if _INT_RE.match(text):
        return int(text)
    if _FLOAT_RE.match(text):
        return float(text)
    return text


def _parse_yaml_fallback(text: str) -> dict:
    lines = []
    for raw in text.splitlines():
        if raw.strip() in ("---", "..."):
            continue
        cleaned = _strip_yaml_comment(raw.expandtabs(2))
        if not cleaned.strip():
            continue
        lines.append((len(cleaned) - len(cleaned.lstrip(" ")), cleaned.strip()))
    pos = 0

    def parse_block(indent):
        nonlocal pos
        if pos >= len(lines):
            return None
        if lines[pos][1] == "-" or lines[pos][1].startswith("- "):
            return parse_list(lines[pos][0])
        return parse_map(lines[pos][0])

    def parse_scalar_block(key, rest, indent):
        nonlocal pos
        if rest in _BLOCK_SCALARS:
            chunks = []
            while pos < len(lines) and lines[pos][0] > indent:
                chunks.append(lines[pos][1])
                pos += 1
            return (" " if rest.startswith(">") else "\n").join(chunks)
        if rest:
            return _yaml_scalar(rest)
        if pos < len(lines) and lines[pos][0] > indent:
            return parse_block(lines[pos][0])
        return None

    def parse_map(indent):
        nonlocal pos
        mapping = {}
        while pos < len(lines):
            line_indent, content = lines[pos]
            if line_indent < indent:
                break
            if line_indent > indent:
                pos += 1
                continue
            if content == "-" or content.startswith("- "):
                break
            pair = _split_yaml_key(content)
            if pair is None:
                pos += 1
                continue
            key, rest = pair
            pos += 1
            mapping[key] = parse_scalar_block(key, rest, indent)
        return mapping

    def parse_list(indent):
        nonlocal pos
        items = []
        while pos < len(lines):
            line_indent, content = lines[pos]
            if line_indent != indent or not (content == "-" or content.startswith("- ")):
                break
            rest = content[1:].strip()
            pos += 1
            if not rest:
                items.append(parse_block(lines[pos][0]) if pos < len(lines) and lines[pos][0] > indent else None)
                continue
            pair = _split_yaml_key(rest)
            if pair is None:
                items.append(_yaml_scalar(rest))
                continue
            key, value = pair
            item = {}
            item[key] = parse_scalar_block(key, value, indent)
            while pos < len(lines) and lines[pos][0] > indent:
                if lines[pos][1] == "-" or lines[pos][1].startswith("- "):
                    break
                child_indent = lines[pos][0]
                extra = parse_map(child_indent)
                if isinstance(extra, dict):
                    item.update(extra)
                if pos < len(lines) and lines[pos][0] >= child_indent:
                    break
            items.append(item)
        return items

    data = parse_block(0)
    return data if isinstance(data, dict) else {}


def _load_yaml(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return {}
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text) or {}
        if isinstance(data, dict):
            return data
    except ImportError:
        pass
    except Exception:
        pass
    try:
        return _parse_yaml_fallback(text)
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
