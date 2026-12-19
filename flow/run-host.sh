#!/usr/bin/env bash
# From the distribution root. Does not start Hermes or a dispatcher.
set -euo pipefail
: "${FLOW_AGENT_SRC:?absolute native path to Hermes source tree}"
: "${FLOW_AGENT_SITE:?absolute native path to matching site-packages}"
sep=$(python -B -c 'import os;print(os.pathsep,end="")')
export PYTHONPATH=".${sep}upstream${sep}${FLOW_AGENT_SRC}${sep}${FLOW_AGENT_SITE}"
export PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE
python -B tests/host.py
