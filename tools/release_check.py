"""Offline release gate for Hermes Augmentor.

Checks the repository against its own release contract without touching a live profile:
plugin tree pins, launcher constants and hashes, pinned Agent baseline, retired model aliases,
documentation coverage, permanent skills and the SHA256SUMS.txt inventory.

Usage:
    python -IB -X utf8 tools/release_check.py
    python -IB -X utf8 tools/release_check.py --write   # regenerate SHA256SUMS.txt (LF)
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
from fnmatch import fnmatch

PLUGIN_NAMES = ("project-context", "project-flow", "redteam-ops", "hermes-plus-plus")
DOCS_REQUIRING_HERMES_PLUS_PLUS = (
    "README.md",
    "CHANGELOG.md",
    "SECURITY.md",
    "docs/ARCHITECTURE.md",
    "docs/CONFIGURATION.md",
    "docs/INSTALL.md",
    "docs/TESTING.md",
    "docs/VERIFICATION.md",
    "docs/OPERATOR.md",
    "windows/LIFECYCLE.md",
)
REQUIRED_SKILLS = ("augmentor-playbook", "augmentor-launcher-selftests")
RETIRED_MODEL_ALIASES = (
    "deepseek/deepseek-v4.1-flash-free",
    "deepseek/deepseek-v4-flash-free",
)
FORBIDDEN_SUFFIXES = (".pyc", ".pyo", ".pyd", ".sqlite", ".sqlite3", ".db", ".zip", ".tar", ".gz",
                      ".log", ".exe", ".dll", ".bak", ".tmp")
FORBIDDEN_NAMES = {"config.yaml", "settings.json", "auth.json", "gateway_state.json", ".env"}
FORBIDDEN_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "plugin-data",
                   "backups", "diagnostics", "staging", "trial-lifecycle", "node_modules"}
RAW_PINNED_FILES = {"windows/augmentor_lifecycle.py", "windows/versions.json"}
SUM_RE = re.compile(r"^([0-9a-f]{64})  (.+)$")


class ReleaseError(Exception):
    """A release-contract check failed."""


def sha256_file(path: Path) -> str:
    with path.open("rb") as reader:
        return hashlib.file_digest(reader, "sha256").hexdigest()


def tree_digest(directory: Path) -> tuple[str, int]:
    if not directory.is_dir():
        raise ReleaseError(f"missing package directory: {directory}")
    entries = []
    for path in sorted(directory.iterdir()):
        if path.name == "__pycache__" or path.suffix == ".pyc":
            continue
        if not path.is_file() or path.resolve() != path or path.stat().st_nlink != 1:
            raise ReleaseError(f"unexpected file, directory or link in package: {path}")
        entries.append(path.name + ":" + sha256_file(path))
    if not entries:
        raise ReleaseError(f"empty package directory: {directory}")
    return hashlib.sha256("\n".join(sorted(entries)).encode()).hexdigest(), len(entries)


def load_pins(root: Path) -> tuple[dict[str, tuple[str, str]], dict]:
    stage = runpy.run_path(str(root / "tools" / "stage.py"))
    packages = stage.get("PACKAGES")
    if not isinstance(packages, dict):
        raise ReleaseError("tools/stage.py does not define PACKAGES")
    return packages, stage


def launcher_constants(root: Path) -> dict[str, object]:
    source = (root / "windows" / "augmentor_lifecycle.py").read_text(encoding="utf-8")
    values: dict[str, object] = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in ("PINS", "REHEARSED_AGENT"):
                values[node.targets[0].id] = ast.literal_eval(node.value)
    if set(values) != {"PINS", "REHEARSED_AGENT"}:
        raise ReleaseError("windows/augmentor_lifecycle.py is missing PINS or REHEARSED_AGENT")
    return values


def files_for_inventory(root: Path) -> list[str]:
    """Tracked plus untracked non-ignored files, relative POSIX paths."""
    if (root / ".git").exists():
        p = subprocess.run(
            ["git", "-c", "core.quotepath=false", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=root, capture_output=True, check=False,
        )
        if p.returncode == 0:
            names = [n for n in p.stdout.decode("utf-8").split("\0") if n]
            return sorted(set(names) - {"SHA256SUMS.txt"})
    ignored_dirs = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".venv", "node_modules"}
    names = []
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in ignored_dirs and not d.startswith(".venv-"))
        for name in sorted(files):
            path = Path(current) / name
            rel = path.relative_to(root).as_posix()
            if rel == "SHA256SUMS.txt" or name.endswith((".pyc", ".pyo", ".pyd")):
                continue
            names.append(rel)
    return sorted(names)


def check_inventory(root: Path, write: bool) -> list[str]:
    for rel in files_for_inventory(root):
        path = root / rel
        parts = set(Path(rel).parts)
        if parts & FORBIDDEN_PARTS:
            raise ReleaseError(f"runtime artifact would enter the repository: {rel}")
        if path.name in FORBIDDEN_NAMES or path.name.startswith(".env."):
            raise ReleaseError(f"runtime/private configuration would enter the repository: {rel}")
        if path.name == "config.yaml" or path.name.lower().endswith(FORBIDDEN_SUFFIXES):
            raise ReleaseError(f"runtime/binary artifact would enter the repository: {rel}")
        if rel not in RAW_PINNED_FILES and b"\r\n" in path.read_bytes():
            raise ReleaseError(f"CRLF line endings outside raw-pinned files would break checksums: {rel}")
    names = files_for_inventory(root)
    rows = [f"{sha256_file(root / rel)}  {rel}" for rel in names]
    content = "\n".join(rows) + "\n"
    manifest = root / "SHA256SUMS.txt"
    if write:
        manifest.write_bytes(content.encode("utf-8"))
        return [f"wrote SHA256SUMS.txt ({len(rows)} entries, LF)"]
    if not manifest.is_file():
        raise ReleaseError("SHA256SUMS.txt is missing; run tools/release_check.py --write")
    raw = manifest.read_bytes()
    if b"\r" in raw:
        raise ReleaseError("SHA256SUMS.txt must use LF newlines")
    entries = {}
    for line in raw.decode("utf-8").splitlines():
        match = SUM_RE.match(line)
        if not match:
            raise ReleaseError(f"malformed SHA256SUMS.txt line: {line!r}")
        entries[match.group(2)] = match.group(1)
    if set(entries) != set(names):
        missing = sorted(set(names) - set(entries))
        extra = sorted(set(entries) - set(names))
        raise ReleaseError(f"SHA256SUMS.txt inventory mismatch; missing={missing[:5]} extra={extra[:5]}")
    bad = [rel for rel in names if entries[rel] != sha256_file(root / rel)]
    if bad:
        raise ReleaseError(f"SHA256SUMS.txt hash mismatch: {bad[:5]}")
    return [f"SHA256SUMS.txt verified ({len(names)} files)"]


def check(root: Path, write: bool = False) -> list[str]:
    root = root.resolve()
    results: list[str] = []
    manifest_path = root / "windows" / "versions.json"
    if not manifest_path.is_file():
        raise ReleaseError("windows/versions.json is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    plugins = manifest.get("plugins")
    if not isinstance(plugins, dict) or set(plugins) != set(PLUGIN_NAMES):
        raise ReleaseError(f"versions.json plugins must be exactly {list(PLUGIN_NAMES)}")
    for name in PLUGIN_NAMES:
        if plugins[name].get("version") != "1.0.0":
            raise ReleaseError(f"{name} version must be 1.0.0 in versions.json")
    if not re.fullmatch(r"\d+\.\d+\.\d+ stable", str(manifest.get("agent", ""))):
        raise ReleaseError("versions.json agent must be '<x.y.z> stable'")
    if not str(manifest.get("desktop", "")).strip() or not str(manifest.get("checked_local_date", "")).strip():
        raise ReleaseError("versions.json desktop/checked_local_date missing")
    if not str(manifest.get("agent_ref_from_baseline") or "").strip():
        raise ReleaseError("versions.json agent_ref_from_baseline is not recorded")
    results.append(f"manifest baseline: Agent {manifest['agent']} / Desktop {manifest['desktop']}")

    stage_packages, _ = load_pins(root)
    if set(stage_packages) != set(PLUGIN_NAMES):
        raise ReleaseError(f"stage.py PACKAGES must cover exactly {list(PLUGIN_NAMES)}")
    pins = {name: stage_packages[name][1] for name in PLUGIN_NAMES}
    for name in PLUGIN_NAMES:
        rel, expected = stage_packages[name]
        digest, count = tree_digest(root / rel)
        if digest != expected:
            raise ReleaseError(f"{name} source tree mismatch: {digest} != {expected}")
        recorded = plugins[name].get("tree_sha256")
        if recorded is not None and recorded != expected:
            raise ReleaseError(f"{name} versions.json tree_sha256 disagrees with stage.py")
        results.append(f"{name}: {count}-file tree pin OK")

    constants = launcher_constants(root)
    if constants["PINS"] != pins:
        raise ReleaseError("launcher PINS disagree with stage.py package pins")
    expected_banner = "Hermes Agent v" + manifest["agent"].replace(" stable", " - stable")
    if constants["REHEARSED_AGENT"] != expected_banner:
        raise ReleaseError(f"launcher REHEARSED_AGENT {constants['REHEARSED_AGENT']!r} != {expected_banner!r}")
    results.append(f"launcher gate: {constants['REHEARSED_AGENT']}")

    hashes = manifest.get("launcher_sha256")
    if not isinstance(hashes, dict) or set(hashes) != {"augmentor.cmd", "augmentor_lifecycle.py"}:
        raise ReleaseError("versions.json launcher_sha256 must cover augmentor.cmd and augmentor_lifecycle.py")
    for rel, expected in hashes.items():
        actual = sha256_file(root / "windows" / rel)
        if actual != expected:
            raise ReleaseError(f"launcher hash mismatch for {rel}: {actual} != {expected}")
    results.append("launcher hashes OK")

    for path in sorted(root.rglob("*settings*.json")):
        if not path.is_file() or ".git" in path.parts:
            continue
        text = path.read_text(encoding="utf-8-sig")
        json.loads(text)
        for alias in RETIRED_MODEL_ALIASES:
            if alias in text:
                raise ReleaseError(f"retired model alias {alias!r} found in {path.relative_to(root)}")
    results.append("settings examples: valid JSON, no retired model aliases")

    for rel in DOCS_REQUIRING_HERMES_PLUS_PLUS:
        path = root / rel
        if not path.is_file() or "hermes-plus-plus" not in path.read_text(encoding="utf-8"):
            raise ReleaseError(f"documentation gate failed: {rel} lacks a hermes-plus-plus reference")
    results.append(f"documentation coverage OK ({len(DOCS_REQUIRING_HERMES_PLUS_PLUS)} files)")

    lessons = root / "docs" / "LESSONS-LEARNED.md"
    if not lessons.is_file() or "release_check.py" not in lessons.read_text(encoding="utf-8"):
        raise ReleaseError("docs/LESSONS-LEARNED.md is missing or does not reference tools/release_check.py")
    for skill in REQUIRED_SKILLS:
        skill_path = root / "skills" / skill / "SKILL.md"
        if not skill_path.is_file():
            raise ReleaseError(f"required skill missing: skills/{skill}/SKILL.md")
        content = skill_path.read_text(encoding="utf-8")
        if not content.startswith("---\n") or f"name: {skill}" not in content.split("---", 2)[1]:
            raise ReleaseError(f"invalid skill frontmatter: skills/{skill}/SKILL.md")
    playbook = (root / "skills" / "augmentor-playbook" / "SKILL.md").read_text(encoding="utf-8")
    if "requires_toolsets: [project_flow, project_context]" not in playbook:
        raise ReleaseError("augmentor-playbook must declare requires_toolsets for the augmentor toolsets")
    results.append("permanent lessons and skills present")

    results.extend(check_inventory(root, write))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--write", action="store_true", help="regenerate SHA256SUMS.txt from tracked files")
    args = parser.parse_args(argv)
    try:
        lines = check(args.root, write=args.write)
    except (ReleaseError, OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"RELEASE CHECK FAILED: {exc}", file=sys.stderr)
        return 1
    for line in lines:
        print("OK: " + line)
    print("Release check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
