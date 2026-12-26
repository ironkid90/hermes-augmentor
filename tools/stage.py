"""Create a fresh installation layout offline. Never register plugins or edit a profile."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {
    "project-context": ("flow/upstream/project_context", "cbba086232f7d4409c5633448137ff385477dc2c3715b63b9063359f4edd1eab"),
    "project-flow": ("flow/project_flow", "e120a145ca250e4bfb9533689056fc50695f4c10575a60d46d85f0542089248c"),
    "redteam-ops": ("redteam/redteam_ops", "8d95f3b12e1b4c4a0988550094f1de378a6b74b3c121108c588a43338baa3bb6"),
    "hermes-plus-plus": ("modes/hermes_plus_plus", "a4904b379852b12f9a3ba27838fdcee64c51478afa09d3c2caaa9c8cdc878c72"),
}
SKILLS = ("augmentor-playbook", "augmentor-launcher-selftests")


def verify(package, expected):
    entries = []
    for path in package.iterdir():
        if path.name == "__pycache__" or path.suffix == ".pyc":
            continue
        if not path.is_file() or path.resolve() != path or path.stat().st_nlink != 1:
            raise ValueError(f"Unexpected file, directory or link: {path.name}")
        entries.append(path.name + ":" + hashlib.sha256(path.read_bytes()).hexdigest())
    if hashlib.sha256("\n".join(sorted(entries)).encode()).hexdigest() != expected:
        raise ValueError(f"Release mismatch: {package.name}")


def check_destination(out):
    # Check before mkdir: creating a child of a payload would change its own input.
    if (not out.is_absolute() or '..' in out.parts or out.is_symlink()
            or out.parent.resolve(strict=True) != out.parent or not out.parent.is_dir()):
        raise ValueError("Choose a new directory on a real, existing local path")
    if os.name == 'nt' and (out.drive.startswith('\\\\') or ':' in out.name or out.name.endswith((' ', '.'))):
        raise ValueError("Choose a plain local directory name")
    home = Path.home()
    protected = [ROOT, home / '.hermes', home / 'augmentor-acceptance']
    if os.environ.get('LOCALAPPDATA'):
        local = Path(os.environ['LOCALAPPDATA'])
        protected.extend((local / 'hermes', local / 'HermesAugmentor', local / 'HermesAugmentor-Rollback'))
    for key in ('HERMES_HOME', 'HERMES_KANBAN_HOME'):
        if os.environ.get(key):
            protected.append(Path(os.environ[key]).expanduser())
    if any(out.is_relative_to(path.resolve()) for path in protected):
        raise ValueError("Choose a destination outside the checkout, Hermes homes, launcher and sample")
    if out.exists():
        raise FileExistsError("Output directory already exists")


def stage(out):
    # Nothing is merged, deleted or enabled. The caller must supply a new directory.
    check_destination(out)
    for rel, pin in PACKAGES.values():
        verify(ROOT / rel, pin)
    for name in SKILLS:
        skill = ROOT / "skills" / name
        if not (skill / "SKILL.md").is_file() or skill.resolve() != skill:
            raise ValueError(f"Required skill missing: {name}")
    windows = ROOT / "windows"
    versions = json.loads((windows / "versions.json").read_bytes())
    for name in ("augmentor.cmd", "augmentor_lifecycle.py"):
        if hashlib.sha256((windows / name).read_bytes()).hexdigest() != versions["launcher_sha256"][name]:
            raise ValueError(f"Launcher mismatch: {name}")
    out.mkdir(mode=0o700)
    sample = Path.home() / "augmentor-acceptance"
    board = "augmentor-acceptance"
    settings = {}
    for name, (rel, pin) in PACKAGES.items():
        plugin = out / "profile/plugins" / name
        shutil.copytree(ROOT / rel, plugin, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        verify(plugin, pin)
        config = json.loads((ROOT / rel).with_name("settings.example.json").read_bytes())
        if name not in ("redteam-ops", "hermes-plus-plus"):
            shop = config["projects"]["shop"]
            shop.update(root=(sample / "shop").as_posix(), board=board)
            if name == "project-context":
                shop.update(files=["spec.txt"], tools="read", tasks={})
            else:
                shop.update(stage=(sample / "shop-staging").as_posix(), context=True,
                            parallel=1, tries=2, seconds=900, advice=False, controls={})
        settings[name] = config
    for name, config in settings.items():
        data = out / "profile/plugin-data" / name
        data.mkdir(parents=True)
        (data / "settings.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf8")
    for name in SKILLS:
        shutil.copytree(ROOT / "skills" / name, out / "profile/skills" / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    launch = out / "HermesAugmentor"
    launch.mkdir()
    for name in ("augmentor.cmd", "augmentor_lifecycle.py", "versions.json", "LIFECYCLE.md"):
        shutil.copyfile(windows / name, launch / name)
    demo = out / "augmentor-acceptance"
    (demo / "shop").mkdir(parents=True)
    (demo / "shop-staging").mkdir()
    (demo / "shop/spec.txt").write_text(
        "Convert whole dollars to integer cents. Tax is five percent rounded up to a cent.\n",
        encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New private folder outside the checkout and profile")
    args = parser.parse_args()
    try:
        stage(args.output.absolute())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"Staging refused or incomplete; do not install: {exc}")
    print("Prepared only. Inspect the files and follow docs/INSTALL.md before enabling anything.")
