"""Local preflight only; never starts a turn, signs in or prints auth details."""

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

from project_flow import codex

parser = argparse.ArgumentParser()
parser.add_argument("binary", type=Path)
parser.add_argument("sha256", help="expected SHA-256 from a trusted source")
args = parser.parse_args()
with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
    base = Path(directory)
    codex.verify(args.binary, args.sha256, base, base)
    env = {
        k: os.environ[k]
        for k in (
            "SystemRoot",
            "WINDIR",
            "USERPROFILE",
            "HOME",
            "LOCALAPPDATA",
            "APPDATA",
            "TEMP",
            "TMP",
            "TMPDIR",
            "PATH",
            "LANG",
        )
        if k in os.environ
    }

    def check(argv):
        return subprocess.run(
            argv, cwd=base, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=20
        )

    argv = codex.argv(args.binary, base / "schema.json", base / "answer.json")
    version = check([str(args.binary), "--version"])
    options = check(argv + ["--help"])
    login = check([str(args.binary), "login", "status"])
    flags = [flag for flag in argv if flag.startswith("--")]
    verified = options.returncode == 0 and all(flag.encode() in options.stdout for flag in flags)
    status = (
        "signed_in"
        if login.returncode == 0
        else (
            "not_signed_in" if b"not logged in" in (login.stdout + login.stderr).lower() else "unknown"
        )
    )
    print(
        json.dumps(
            dict(
                version=version.stdout.decode(errors="replace").strip()[:70],
                exec_flags=verified,
                auth=status,
                model_run=False,
            )
        )
    )
    raise SystemExit(2 if not verified or version.returncode else 3 if status != "signed_in" else 0)
