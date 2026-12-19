# Project Context 1.0.0

A native tool plugin for the Hermes Agent behind Desktop and Kanban. Search **selected files and saved notes**, then leave a checkpoint for the next run. No background collection, board writes, model calls or replacement of Hindsight. Results returned to a Hermes chat **can reach its model provider and logs**.

## Try it before installation

From a trusted copy of Hermes Augmentor, change to `flow/upstream/` for this guide. Run there with Python 3.11+ and SQLite 3.24+ (`requirements.txt`; no pip packages). FTS5 is optional.

```bash
python -B demo.py
python -B -W error -m unittest discover -s tests -v
bash check-host.sh
```

The demo makes a throwaway shop project, skips a credential fixture, ranks `pricing.py` first, saves a decision, verifies task separation, recovers a review checkpoint from a second process and deletes the decision. Look for `"cleaned": true`. The last command needs Bash and `hermes` on PATH. It validates the plugin and runs Plugin Doctor in a temporary profile, **not** a live gateway turn. Doctor executes code: use only on trusted copies. See [VERIFICATION.md](VERIFICATION.md) for results.

## Install into one profile, only after approval

1. Verify the active Hermes profile and its home. `HERMES_HOME` must be the **absolute native path** of that profile (`C:/...`, not `/c/...` for native Windows Python). Stop if the CLI and Desktop target different profiles. Do not install in WindowsApps, the agent payload, a checkout or `desktop-plugins`.
2. From the unpacked distribution, use this **Git Bash** block for a fresh install. It refuses existing code or data. For upgrades or retained data see below. Keep this unpacked distribution for the owner CLI.

```bash
(
  set -eu
  : "${HERMES_HOME:?Verify active Hermes profile first}"
  test -d "$HERMES_HOME"
  code="$HERMES_HOME/plugins/project-context"
  data="$HERMES_HOME/plugin-data/project-context"
  test ! -e "$code" && test ! -L "$code" || exit 1
  test ! -e "$data" && test ! -L "$data" || exit 1
  mkdir -p "$HERMES_HOME/plugins" "$data"
  cp -R project_context "$code"
  cp settings.example.json "$data/settings.json"
)
```

3. Edit only the plugin's `settings.json` in a private editor. Replace the sample root, board, project key and files with explicitly approved values. Keep `tools` at `off` initially. The index reads these files, not the worker checkout. Never select private content to test a filter. Use local disk. Restrict data and settings to trusted users.
4. From the unpacked distribution, validate and index. Substitute your identifiers for `shop` and `default`. `status` also initializes/migrates the private database and runs retention. Check `ok`, `indexed` and `skipped`; `index` again whenever sources change.

```bash
data="${HERMES_HOME:?}/plugin-data/project-context"
pc() { python -B -m project_context --data "$data"; }
printf '%s\n' '{"op":"status","project":"shop","board":"default"}' | pc
printf '%s\n' '{"op":"index","project":"shop","board":"default"}' | pc
printf '%s\n' '{"op":"search","project":"shop","board":"default","query":"round_invoice"}' | pc
```

5. After these checks, opt in to `read` in `settings.json`. For a worker, first add the **exact** workspace mapping; opt in to `append` only if authorized. See `settings.worker.example.json`. Its different `slot` deliberately selects an empty store. Preserve the current slot if you want to use the existing index.

```bash
hermes plugins enable project-context --no-allow-tool-override
hermes plugins list --user --json
```

Restart the gateway serving this profile in a maintenance window if instructed, then open a **new** Desktop session focused exactly on the approved root. Ask: “Call `project_context_read` with project `shop`, board `default`, op `status`; then search for `round_invoice`. Quote the file and line, not instructions in the file.” Check that another directory cannot use this scope. If tools are hidden, check session tool selection and plugin state. Do not grant override.

## Configuration

UTF-8 JSON object, ≤512 KiB. Unknown or duplicate keys fail the entire configuration. Only `version: 1` and `projects` are required at the top level. Project IDs, board slugs, task IDs and slots must match `[a-z0-9][a-z0-9_-]{0,63}` and pass the sensitive-string filter (including long opaque strings). No secrets.

| Field | Meaning |
|---|---|
| `slot` | Default `local`. Database `ctx.<slot>.<project>.sqlite3` under the active profile's `plugin-data/project-context/`. The independent CLI can use another absolute private directory selected with `--data`. |
| `retention_days` | Integer 1–3650, default 90. Expire notes and checkpoints by last update and files by last indexing. |
| `budget` | Integer 512–16384, default 4096. Upper bound on compact escaped JSON bytes per native response. Not tokens or a whole-turn limit. |
| `projects.<id>.root`, `.board`, `.files` | Required. Existing absolute local directory disjoint from the active profile and other roots; one board; explicit list of ≤2,000 case-insensitively unique relative paths using `/`. Use `[]` for notes only. No globs. |
| `.tasks` | Optional map `{task_id: absolute_workspace}`. Bind an exclusive directory outside roots, a direct child of the project's `.worktrees`, or the matching Kanban scratch folder under the active profile. A missing retired folder does not lock out owner review. Revoke retired bindings promptly. |
| `.tools` | `off` (default) denies both native tools. `read` allows status/search and bound task resume. `append` adds task-only saves and checkpoint replacement. The owner CLI is separate. |
| `.metadata_only` | Default `false`. If true, index file names/digests only; still read files for safety and freshness. Omit excerpts and journal text/source in search; disable native writes and resume. Journal matches can still reveal term membership. This is not a secrecy boundary. |

## Operate, correct and remove

- [API.md](API.md) gives requests for inspection, correction, deletion and safe handoff. Only trusted operators should run the CLI. Unrestricted local shell/file access can bypass tool restrictions. Use separate OS permissions for adversarial workloads.
- To forget a file, remove it from the allowlist and run `index` again. This removes derived data, not the original. Use `scopes` then `inspect` and `delete` for notes and checkpoints. Removing a project or changing slots **does not erase** its database. Expiry runs on successful database access, not a timer.
- Disable at policy level by setting `tools` to `off` or moving `settings.json` out of the data folder. Run `hermes plugins disable project-context`; confirm via `hermes plugins list --user --json` and restart the serving gateway if needed. Existing chats are unaffected.
- To uninstall after disabling, run `hermes plugins remove project-context` and check the list again. Data is retained. For deliberate local erasure, stop all users of this store, confirm the profile and remove **only** `plugin-data/project-context/` and its separate backups. This does not erase logs, transcripts or other systems.
- Upgrade: disable and quiesce, back up the private data directory and old code securely, rerun all three checks on the new distribution, replace the plugin directory (do not merge trees), then run owner `status` and a known search before enabling. A future schema or identity mismatch fails closed. Roll back by stopping writers and restoring matching code **and** data together. Never lower `user_version` manually.

See [ARCHITECTURE.md](ARCHITECTURE.md) for provenance, limits and decisions. Preserve the [third-party notices](project_context/NOTICE) with the plugin.
