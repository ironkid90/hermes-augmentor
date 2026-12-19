#!/usr/bin/env bash
# Run in Git Bash / bash from this distribution root. No live profile setup.
set -euo pipefail
here=$(python -B -c 'from pathlib import Path;print(Path.cwd().as_posix(),end="")')
work=$(mktemp -d ./host-check.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
export HERMES_HOME="$here/${work#./}/profile" PYTHONDONTWRITEBYTECODE=1
export TMPDIR="$here/${work#./}" TMP="$here/${work#./}" TEMP="$here/${work#./}"
mkdir -p "$work/profile"
export HERMES_KANBAN_HOME="$HERMES_HOME"
unset HERMES_KANBAN_DB HERMES_KANBAN_TASK HERMES_KANBAN_WORKSPACE HERMES_KANBAN_BOARD
hermes plugins validate "$here/project_flow" --json | python -B -c '
import json, sys
result = json.load(sys.stdin)
checks = result.get("checks", [])
if (not checks or not result.get("ok") or result.get("warnings") or
        not all(c.get("ok") for c in checks) or not result.get("isolation", {}).get("host_ready")):
    sys.exit(str(result))
print("Passed", len(checks), "checks; no warnings; host ready.")'
hermes plugins doctor "$here/project_flow" --ci