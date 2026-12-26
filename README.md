# Hermes Augmentor

**Plan work in a local Hermes conversation, run approved jobs on Kanban, and recover project context without handing every worker your whole checkout.**

Hermes Augmentor pairs four pinned local plugins (Project Context, Project Flow, Red-team Ops and the Hermes+++ mode orchestrator) with permanent skills and an optional Windows launcher. It does not patch Hermes, replace its memory provider or start another dispatcher. The plugins use Python’s standard library. Hermes and any optional model services are separate installations.

| Component | What it does | Start here |
| --- | --- | --- |
| Project Context 1.0.0 | Searches explicitly listed files and notes. Saves checkpoints for authorized, bound workers. | [Guide](flow/upstream/README.md) · [API](flow/upstream/API.md) |
| Project Flow 1.0.0 | Turns a reviewed plan into dependent Kanban jobs with distinct work folders. A human inspects and accepts outputs before successors run. | [Guide](flow/README.md) · [Operations](flow/OPERATIONS.md) |
| Red-team Ops 1.0.0 | Runs bounded, non-destructive recon and web checks only inside an operator-owned, expiring engagement. Loopback lab enabled; external targets need a one-use permit. | [Guide](redteam/README.md) |
| Hermes+++ 1.0.0 | Local-operator MoA, Shannon cyber and SWE role routing with a pre-LLM panel, explicit fallback chains and a guide skill (`hermes-plus-plus`). Worker/delegated/cron/messaging contexts are refused. | [Settings](modes/settings.example.json) · [Guide skill](modes/hermes_plus_plus/SKILL.md) |
| Permanent skills | `augmentor-playbook` (auto-offered with the Augmentor toolsets and preloaded by `start`) and `augmentor-launcher-selftests` encode operator, Kanban and release lessons. | [Lessons learned](docs/LESSONS-LEARNED.md) · [Skills](skills/augmentor-playbook/SKILL.md) |
| Windows launcher | Checks the active Desktop or explicitly selected profile, opens local shop chat and provides maintenance commands. | [Lifecycle](windows/LIFECYCLE.md) · [Version manifest](windows/versions.json) |
| DeepSeek Harness bundle 1.0.0 | Native DSH (`^0.3.0-rc.4`) plugin bundle (`@local/hermes-augmentor`) adding `augmentor_context`, `augmentor_flow` + `/pflow`, `augmentor_mode`/`augmentor_facts` + `/mode`, four bundled skills, a composer badge, and on-demand Playwright MCP. | [DSH guide](docs/DSH-PLUGIN.md) · [Bundle README](dsh-bundle/hermes-augmentor/README.md) |

**Compatibility:** Windows 11 x64, Hermes Agent 1.0.8 stable (commit `a6a7059`), Desktop 2026.8478.2506.0 and managed Python 3.14.9 for the launcher. Portable plugin tests require Python 3.11+ and SQLite 3.24+. FTS5 is optional. Other host versions need their own rehearsal. [What was verified](docs/VERIFICATION.md) distinguishes offline tests from live acceptance.

For the complete offline plus native-host check on Windows without Git Bash:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\test-windows.ps1 -IncludeNative
```

## Try it without installing

Run from a trusted, extracted copy. No API key, account, provider, `pip install`, or live Kanban board is required for these commands. Use `python` for a local Python 3.11+ interpreter.

```sh
python -B flow/upstream/demo.py
python -IB tools/test_stage.py
python -IB windows/test_baseline.py
```

The demo shows a file hit, checkpoint recovery and cleanup. The last two tests use temporary directories; the chat launch is intercepted. For the complete suites see [Testing](docs/TESTING.md).

## Install or use

1. **New machine:** [Stage and install on Windows](docs/INSTALL.md). Copy only the four reviewed plugin packages and the repository skills into the confirmed profile. The repository root is **not** a single installable plugin.
2. **Already installed:** run the check below. Do not reinstall over an existing profile or reset its settings.
3. **Before dispatch:** review [permissions and data sharing](SECURITY.md), then follow the [operator walkthrough](docs/OPERATOR.md). No dispatch, merge, external upload or paid work is implicit.

```powershell
& "$env:LOCALAPPDATA\HermesAugmentor\augmentor.cmd" health
```

Example brief for a configured, approved local `shop` session:

> Use Project Flow for shop. Draft a cents converter and a tax calculator as independent jobs, then a final integration check. Show input files, proposed writes, routes, data sharing and limits. Do not approve, dispatch or publish.

The model proposes. The human reviews the current digest, decides whether to park cards, and explicitly releases a wave. `done` on a card is not acceptance of its files. [Example plan](flow/example-plan.json) · [More prompts](flow/prompt-examples.txt)

## Repository map

- [Architecture and trust boundaries](docs/ARCHITECTURE.md) · [Configuration](docs/CONFIGURATION.md) · [Troubleshooting](docs/TROUBLESHOOTING.md)
- [DeepSeek Harness (DSH) bundle guide](docs/DSH-PLUGIN.md) · [DSH bundle source](dsh-bundle/hermes-augmentor/README.md)
- [Curated lessons learned](docs/LESSONS-LEARNED.md) · [Permanent playbook skill](skills/augmentor-playbook/SKILL.md) · [Launcher self-test skill](skills/augmentor-launcher-selftests/SKILL.md)
- [Recovery and maintenance](windows/LIFECYCLE.md) · [Acceptance plan](docs/ACCEPTANCE.md) · [Blank results sheet](acceptance/results.example.csv)
- [Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md) · [Publication checklist](docs/PUBLISHING.md)

`flow/project_flow/`, `flow/upstream/project_context/`, `redteam/redteam_ops/` and `modes/hermes_plus_plus/` are the four installation payloads. `skills/` holds the auto-discovered Hermes skills; `tools/install_skill.py` installs or updates them and `tools/release_check.py` verifies the release contract. The `upstream` directory preserves the companion layout used by the integration tests. `windows/tests/` is a host-specific regression kit, not CI code. `tools/stage.py` prepares reviewed files in a **new** directory without modifying Hermes. `tools/test-windows.ps1` is the native PowerShell runner; `flow/run-host.sh` remains available for Git Bash users.

## Hermes Augmentor v2 native plugin

The repository also contains the unified, stdlib-only `augmentor/` package for
Hermes Desktop and CLI integration. It provides atomic profile-scoped install,
upgrade, uninstall and repair operations, context checkpoints and handoffs,
Option-A memory boundaries, tool/schema preflight, strict model-echo checks,
transient-provider retries, corruption quarantine and fail-closed approvals.

Install or update one profile with:

```powershell
python -B -m augmentor.plugin_installer install --home "$env:LOCALAPPDATA\hermes"
```

Repeat with `--home "$env:LOCALAPPDATA\hermes\profiles\<name>"` for each additional profile
(for example `dot-staging`). The installer copies the plugin, enables `plugins.enabled`, and adds
`augmentor` to existing `platform_toolsets.cli` and `known_plugin_toolsets.cli` lists so Hermes
Desktop and CLI load its tools automatically. Use `--repair` only when you also intend to remove
known disposable endpoint/context caches. Start a fresh Desktop or CLI session after install/upgrade.

Hermes+++ runs as a native plugin on Hermes Desktop (`desktop`/`gui` surfaces) and CLI/TUI.
`/mode [status|auto|moa|shannon|swe|preview TEXT]` is operator-only; Desktop gateway session keys
and durable `local-…` ids share one state row, so an override or `/mode auto` applies to the next
pre-LLM hook without restarting. Messaging, worker, delegated and cron contexts remain refused.

Run the unified regression suite with:

```powershell
python -B -m unittest discover -s tests
```

The v2 readiness record is in [docs/V2-READINESS.md](docs/V2-READINESS.md).

## DeepSeek Harness (DSH) plugin bundle

For DeepSeek Harness (`^0.3.0-rc.4`), install the local bundle at `dsh-bundle/hermes-augmentor/` via **Plugins → Add plugin** or `plugin_manager` (`install_bundle`). It exposes `augmentor_context`, `augmentor_flow` + `/pflow`, `augmentor_mode` + `augmentor_facts` + `/mode`, four bundled skills, an ambient composer dock badge, and an on-demand Playwright browser MCP server (`playwright`).

Run the DSH bundle unit test suite with Node.js 20+:

```powershell
node --test dsh-bundle/hermes-augmentor/tests/augmentor.test.js
```

See [docs/DSH-PLUGIN.md](docs/DSH-PLUGIN.md) for installation, configuration, role routing, trust boundaries, and daily upgrade-compatibility checks.

## License

Original work: [MIT](LICENSE). Retain [third-party notices](THIRD_PARTY_NOTICES.md), including the two MIT attributions in [Project Context](flow/upstream/project_context/NOTICE). Independent community project; not an official Hermes release.
