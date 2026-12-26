"""Backward-compatible CLI wrapper for :mod:`augmentor.plugin_installer`."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .plugin_installer import enable_in_config_text, enable_toolset_in_config_text, install as _install


def install(home: str | os.PathLike, enable: bool = True, dry_run: bool = False) -> dict:
    return _install(home, enable=enable, dry_run=dry_run)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="augmentor.install")
    parser.add_argument("--home", default=os.environ.get("HERMES_HOME") or str(Path.home() / ".hermes"))
    parser.add_argument("--no-enable", dest="enable", action="store_false", default=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--repair", action="store_true")
    args = parser.parse_args(argv)
    print(json.dumps(_install(args.home, enable=args.enable, dry_run=args.dry_run, repair=args.repair), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
