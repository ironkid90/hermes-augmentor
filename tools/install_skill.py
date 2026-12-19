"""Install or update Hermes Augmentor skills in a Hermes profile's skills directory.

Copies only repository skills under skills/<name>/ (for example augmentor-playbook) into
<profile>/skills/<name>/SKILL.md. Existing copies are left alone when identical, and are only
overwritten with --replace. Never copies profile data, credentials or plugin payloads.

Usage:
    python -IB -X utf8 tools/install_skill.py
    python -IB -X utf8 tools/install_skill.py augmentor-playbook --profile-home PATH --replace
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class InstallError(Exception):
    pass


def default_home() -> Path:
    if os.environ.get("HERMES_HOME"):
        return Path(os.environ["HERMES_HOME"]).expanduser()
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "hermes"
    return Path.home() / ".hermes"


def source_files(source: Path) -> dict[str, Path]:
    if not source.is_dir() or source.resolve() != source:
        raise InstallError(f"skill source missing or redirected: {source}")
    files = {}
    for path in sorted(source.rglob("*")):
        if "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo"):
            continue
        if path.is_symlink() or path.resolve() != path:
            raise InstallError(f"unexpected link in skill source: {path}")
        if path.is_file():
            files[path.relative_to(source).as_posix()] = path
        elif not path.is_dir():
            raise InstallError(f"unexpected entry in skill source: {path}")
    if "SKILL.md" not in files:
        raise InstallError(f"skill source lacks SKILL.md: {source}")
    content = files["SKILL.md"].read_text(encoding="utf-8")
    match = re.match(r"^---\r?\n(.*?)\r?\n---", content, re.S)
    if not match or f"name: {source.name}" not in match.group(1):
        raise InstallError(f"SKILL.md frontmatter name does not match {source.name}")
    return files


def safe_dir(path: Path, label: str) -> Path:
    if not path.is_dir() or path.is_symlink() or path.resolve() != path:
        raise InstallError(f"{label} is not a real directory: {path}")
    return path


def find_existing(skills_dir: Path, name: str) -> Path | None:
    direct = skills_dir / name
    if direct.is_dir() and (direct / "SKILL.md").is_file():
        return safe_dir(direct, "installed skill")
    found = []
    for child in skills_dir.iterdir():
        if child.is_dir() and not child.is_symlink() and (child / name / "SKILL.md").is_file():
            found.append(safe_dir(child / name, "installed skill"))
    if len(found) > 1:
        raise InstallError(f"multiple installed copies of {name}; resolve manually: {found}")
    if direct.exists() and not direct.is_dir():
        raise InstallError(f"installed skill path is not a directory: {direct}")
    return found[0] if found else None


def same_tree(files: dict[str, Path], target: Path) -> bool:
    existing = {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()}
    if existing != set(files):
        return False
    for rel, src in files.items():
        if hashlib.sha256(src.read_bytes()).digest() != hashlib.sha256((target / rel).read_bytes()).digest():
            return False
    return True


def copy_tree(files: dict[str, Path], target: Path) -> None:
    for rel, src in files.items():
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.is_symlink() or (dst.exists() and dst.resolve() != dst):
            raise InstallError(f"refusing linked destination: {dst}")
        shutil.copyfile(src, dst)


def install(name: str, home: Path, replace: bool) -> tuple[str, Path]:
    if not NAME_RE.fullmatch(name):
        raise InstallError(f"invalid skill name: {name!r}")
    source = ROOT / "skills" / name
    files = source_files(source)
    home = safe_dir(home, "profile home")
    skills_dir = home / "skills"
    if skills_dir.exists():
        safe_dir(skills_dir, "skills directory")
    else:
        skills_dir.mkdir()
    existing = find_existing(skills_dir, name)
    if existing is not None:
        if same_tree(files, existing):
            return "unchanged", existing
        if not replace:
            raise InstallError(f"{name} already exists at {existing}; review it or pass --replace")
        copy_tree(files, existing)
        return "updated", existing
    target = skills_dir / name
    if target.exists():
        raise InstallError(f"target exists without SKILL.md: {target}")
    target.mkdir()
    copy_tree(files, target)
    return "installed", target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skills", nargs="*", help="skill names (default: all repository skills)")
    parser.add_argument("--profile-home", type=Path, default=None,
                        help="Hermes profile home (default: HERMES_HOME or %%LOCALAPPDATA%%/hermes)")
    parser.add_argument("--replace", action="store_true", help="overwrite a changed installed copy")
    args = parser.parse_args(argv)
    names = args.skills or sorted(
        p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")
    )
    if not names:
        print("No repository skills found.", file=sys.stderr)
        return 1
    home = (args.profile_home or default_home()).expanduser().absolute()
    try:
        for name in names:
            action, target = install(name, home, args.replace)
            print(f"{action}: {name} -> {target}")
    except (InstallError, OSError) as exc:
        print(f"INSTALL FAILED: {exc}", file=sys.stderr)
        return 1
    print("Skills are discovered by Hermes automatically; open a new session to refresh the offer list.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
