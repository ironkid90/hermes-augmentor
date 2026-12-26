"""Profile-scoped, atomic Hermes Desktop/CLI plugin lifecycle operations."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from .resilience import atomic_write, backup, normalize_path

PLUGIN_NAME = "augmentor"
VERSION = "2.0.0"
SRC = Path(__file__).resolve().parent
STALE_CACHE_NAMES = {"local_endpoint_probes.json", "context_length_cache.yaml"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _safe_home(home: str | os.PathLike) -> Path:
    path = normalize_path(home).resolve()
    if path.name.lower() == "plugins":
        raise ValueError("home must be a Hermes profile directory, not its plugins directory")
    return path


def _config_enabled(text: str, name: str = PLUGIN_NAME) -> bool:
    return any(line.strip().lstrip("- ").strip("\"'") == name for line in text.splitlines())


def enable_in_config_text(text: str, name: str = PLUGIN_NAME) -> tuple[str, bool]:
    """Insert one enabled entry without reformatting unrelated YAML."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if line.strip() == "plugins:"), None)
    if start is None:
        sep = "" if not text or text.endswith("\n") else "\n"
        return text + sep + f"plugins:\n  enabled:\n    - {name}\n", True
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or lines[end][:1] in (" ", "\t")):
        end += 1
    for i in range(start + 1, end):
        if lines[i].strip().startswith("enabled:"):
            if lines[i].split(":", 1)[1].strip() == "[]":
                lines[i] = lines[i].split("enabled:", 1)[0] + "enabled:\n"
            j = i + 1
            while j < end and lines[j].lstrip().startswith("-"):
                if lines[j].strip().lstrip("-").strip(" \"'") == name:
                    return text, False
                j += 1
            lines.insert(j, f"    - {name}\n")
            return "".join(lines), True
    lines.insert(start + 1, f"  enabled:\n    - {name}\n")
    return "".join(lines), True


def _config_section_bounds(lines: list[str], section: str) -> tuple[int, int] | None:
    for index, line in enumerate(lines):
        if line[:1] in (" ", "\t"):
            continue
        if line.split("#", 1)[0].strip() == f"{section}:":
            end = index + 1
            while end < len(lines):
                text = lines[end]
                stripped = text.strip()
                if stripped and text[:1] not in (" ", "\t"):
                    break
                end += 1
            return index, end
    return None


def _ensure_section_list_entry(lines: list[str], section: str, key: str,
                               name: str) -> tuple[list[str], bool, bool]:
    """Add name to an existing YAML block/inline list without creating standalone lists."""
    bounds = _config_section_bounds(lines, section)
    if bounds is None:
        return lines, False, False
    start, end = bounds
    key_line = None
    key_indent = 0
    for index in range(start + 1, end):
        stripped = lines[index].strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not stripped.split("#", 1)[0].strip().startswith(f"{key}:"):
            continue
        key_line = index
        key_indent = len(lines[index]) - len(lines[index].lstrip(" \t"))
        break
    if key_line is None:
        return lines, False, False
    line = lines[key_line]
    indent = line[: key_indent]
    newline = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "\n")
    code = line.split("#", 1)[0]
    after = code.split(":", 1)[1].strip()
    if after.startswith("[") and after.endswith("]"):
        items = [item.strip() for item in after[1:-1].split(",") if item.strip()]
        if any(item.strip(" \"'") == name for item in items):
            return lines, False, True
        items.append(name)
        replacement = f"{indent}{key}: [{', '.join(items)}]{newline}"
        return lines[:key_line] + [replacement] + lines[key_line + 1:], True, True
    if after:
        return lines, False, False
    last_item = None
    item_indent = " " * (key_indent + 2)
    for index in range(key_line + 1, end):
        stripped = lines[index].strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent_size = len(lines[index]) - len(lines[index].lstrip(" \t"))
        if indent_size <= key_indent:
            break
        if not stripped.startswith("-"):
            break
        if stripped[1:].strip().strip(" \"'") == name:
            return lines, False, True
        last_item = index
        item_indent = lines[index][:indent_size]
    if last_item is None:
        return lines, False, False
    return lines[: last_item + 1] + [f"{item_indent}- {name}{newline}"] + lines[last_item + 1:], True, True


def enable_toolset_in_config_text(text: str, name: str = PLUGIN_NAME,
                                  platform: str = "cli") -> tuple[str, bool, bool]:
    """Ensure existing cli/desktop toolset lists include the plugin without changing other tools."""
    lines = text.splitlines(keepends=True)
    lines, changed, listed = _ensure_section_list_entry(lines, "platform_toolsets", platform, name)
    if listed:
        lines, known_changed, _ = _ensure_section_list_entry(lines, "known_plugin_toolsets", platform, name)
        changed = changed or known_changed
    return "".join(lines), changed, listed


def disable_in_config_text(text: str, name: str = PLUGIN_NAME) -> tuple[str, bool]:
    """Remove only the named enabled entry and leave the surrounding YAML intact."""
    lines = text.splitlines(keepends=True)
    kept = []
    changed = False
    for line in lines:
        if line.strip().lstrip("-").strip(" \"'") == name and line.lstrip().startswith("-"):
            changed = True
            continue
        kept.append(line)
    return "".join(kept), changed


def cleanup_stale_caches(home: str | os.PathLike, *, remove_all: bool = False) -> list[dict]:
    """Remove only known disposable endpoint/context caches, with backups."""
    root = _safe_home(home)
    changes: list[dict] = []
    for name in STALE_CACHE_NAMES:
        candidates = [root / name, root / "cache" / name, root / "plugin-data" / PLUGIN_NAME / name]
        for path in candidates:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            stale = remove_all or not text.strip()
            if path.name == "local_endpoint_probes.json" and ("8045" in text and "/v1" not in text):
                stale = True
            if path.name == "context_length_cache.yaml" and ("8045" in text or "bare_endpoint" in text):
                stale = True
            if not stale:
                continue
            saved = backup(path)
            try:
                path.unlink()
            except OSError as exc:
                changes.append({"file": str(path), "ok": False, "error": f"{type(exc).__name__}: {exc}", "backup": str(saved) if saved else None})
            else:
                changes.append({"file": str(path), "ok": True, "backup": str(saved) if saved else None})
    return changes


def _stage_plugin(dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{PLUGIN_NAME}-", dir=str(dest.parent)))
    try:
        for source in SRC.iterdir():
            if source.is_file() and source.suffix in {".py", ".yaml", ".md"}:
                shutil.copy2(source, staging / source.name)
        return staging
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def install(home: str | os.PathLike, *, enable: bool = True, dry_run: bool = False,
            repair: bool = False, cleanup: bool = True) -> dict:
    root = _safe_home(home)
    dest = root / "plugins" / PLUGIN_NAME
    result = {"home": str(root), "dest": str(dest), "version": VERSION, "files": [], "config_changed": False,
              "toolsets_enabled": False, "backups": [], "cache_cleanup": [], "atomic": True}
    if dry_run:
        result["files"] = sorted(p.name for p in SRC.iterdir() if p.is_file() and p.suffix in {".py", ".yaml", ".md"})
        return result
    staged = _stage_plugin(dest)
    old_backup = None
    try:
        if dest.exists():
            old_backup = dest.with_name(f"{dest.name}.bak-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}")
            index = 1
            while old_backup.exists():
                old_backup = dest.with_name(f"{dest.name}.bak-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{index}")
                index += 1
            os.replace(dest, old_backup)
            result["backups"].append(str(old_backup))
        os.replace(staged, dest)
    except Exception:
        if staged.exists():
            shutil.rmtree(staged, ignore_errors=True)
        if old_backup and old_backup.exists() and not dest.exists():
            try:
                os.replace(old_backup, dest)
            except OSError:
                result["rollback"] = "manual restore required"
        raise
    result["files"] = sorted(p.name for p in dest.iterdir() if p.is_file())
    cfg = root / "config.yaml"
    if enable:
        original = cfg.read_text(encoding="utf-8", errors="replace") if cfg.exists() else ""
        updated, changed = enable_in_config_text(original)
        updated, toolsets_changed, listed = enable_toolset_in_config_text(updated)
        result["config_enabled"] = _config_enabled(updated)
        result["toolsets_enabled"] = listed
        if changed or toolsets_changed:
            saved = backup(cfg)
            if saved:
                result["backups"].append(str(saved))
                result["backup"] = str(saved)
            atomic_write(cfg, updated)
            result["config_changed"] = True
    if cleanup or repair:
        result["cache_cleanup"] = cleanup_stale_caches(root, remove_all=repair)
    receipt = {"name": PLUGIN_NAME, "version": VERSION, "installed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "files": {f: _sha(dest / f) for f in result["files"]}, "config_enabled": result.get("config_enabled", False)}
    atomic_write(dest / "install_receipt.json", json.dumps(receipt, indent=2) + "\n")
    result["receipt"] = str(dest / "install_receipt.json")
    return result


def uninstall(home: str | os.PathLike, *, remove_data: bool = False, dry_run: bool = False) -> dict:
    root = _safe_home(home)
    dest = root / "plugins" / PLUGIN_NAME
    result = {"home": str(root), "removed": [], "dry_run": dry_run}
    if dest.exists():
        if dry_run:
            result["removed"].append(str(dest))
        else:
            saved = dest.with_name(f"{dest.name}.removed-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}")
            os.replace(dest, saved)
            result["removed"].append(str(saved))
    cfg = root / "config.yaml"
    if cfg.exists() and not dry_run:
        original = cfg.read_text(encoding="utf-8", errors="replace")
        updated, changed = disable_in_config_text(original)
        if changed:
            saved = backup(cfg)
            atomic_write(cfg, updated)
            result["config_backup"] = str(saved) if saved else None
            result["config_changed"] = True
    data = root / "plugin-data" / PLUGIN_NAME
    if remove_data and data.exists() and not dry_run:
        os.replace(data, data.with_name(f"{data.name}.removed-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}"))
    return result


def doctor(home: str | os.PathLike, *, repair: bool = False) -> dict:
    root = _safe_home(home)
    dest = root / "plugins" / PLUGIN_NAME
    cfg = root / "config.yaml"
    checks = {
        "profile_exists": root.is_dir(), "plugin_exists": dest.is_dir(),
        "manifest_exists": (dest / "plugin.yaml").is_file(),
        "config_enabled": _config_enabled(cfg.read_text(encoding="utf-8", errors="replace")) if cfg.exists() else False,
    }
    report = {"home": str(root), "checks": checks, "ok": all(checks.values()), "repair": None}
    if repair and not report["ok"]:
        report["repair"] = install(root, repair=True)
        report["checks"] = doctor(root)["checks"]
        report["ok"] = all(report["checks"].values())
    return report


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="augmentor.plugin_installer")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("install", "upgrade"):
        command = sub.add_parser(name)
        command.add_argument("--home", required=True)
        command.add_argument("--dry-run", action="store_true")
        command.add_argument("--repair", action="store_true")
    command = sub.add_parser("uninstall")
    command.add_argument("--home", required=True)
    command.add_argument("--remove-data", action="store_true")
    command.add_argument("--dry-run", action="store_true")
    command = sub.add_parser("doctor")
    command.add_argument("--home", required=True)
    command.add_argument("--repair", action="store_true")
    args = parser.parse_args(argv)
    if args.command in {"install", "upgrade"}:
        output = install(args.home, dry_run=args.dry_run, repair=args.repair)
    elif args.command == "uninstall":
        output = uninstall(args.home, remove_data=args.remove_data, dry_run=args.dry_run)
    else:
        output = doctor(args.home, repair=args.repair)
    print(json.dumps(output, indent=2))
    return 0 if output.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
