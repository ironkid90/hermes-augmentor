# Testing Project Flow

Use an ordinary Python 3.11+ interpreter with SQLite, starting in `flow/`:

```sh
python -B -W error -m unittest discover -s tests -v
```

The portable suite covers policy checking, single-writer plans, operator-only changes, retries, review tokens, the worker hook, optional adapters with doubles and the example draft. Passing with a double says nothing about a live provider or desktop.

`bash check-host.sh` additionally uses a trusted local Hermes CLI. To exercise native Kanban, follow the [test guide](../docs/TESTING.md) and [host path instructions](README.md). The adapter in `tests/host.py` uses a temporary local profile, a database path fence and offline tool dispatch. It registers the real handlers, reads Context, exercises lost-reply recovery and uses a synthetic project to test parallel processes, a failing test, a pause, a restart, a correction and a final join. It checks a second copy of the portable suite before cleanup. It is test code, not an alternative approval path. Never install it as a plugin.

See [release evidence and exclusions](../docs/VERIFICATION.md) and the [human acceptance checklist](../docs/ACCEPTANCE.md).
