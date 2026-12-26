# Changelog

## 2026-12-26 · Windows Agent 1.0.8 baseline

- Rehearse and move the Windows launcher baseline to Hermes Agent 1.0.8 stable / Desktop 2026.8478.2506.0 (ref `a6a7059`): all four pinned 1.0.0 plugins validate and pass Plugin Doctor on the registered package; the isolated disposable-copy rehearsal accepted `health` and `start`, while the previous 1.0.6 pin still refused. `REHEARSED_AGENT`, `versions.json`, independent tests, lifecycle docs and both launcher hashes are synchronized.
- Keep the strict host gate and approval guards unchanged; other Agent releases still warn on `health`/`compat` and refuse `start`.

## 2026-12-26 · Desktop plugin and auto-mode parity

- Make Hermes+++ work from Hermes Desktop operator chats: accept the `desktop`/`gui` session surfaces, map `gui` onto the configured `desktop` network policy, and canonicalize Desktop gateway keys (`agent:<profile>:local:dm:local-…`) and durable `local-…` ids to one state row (legacy full-key rows are adopted on first use).
- Ensure the Augmentor plugin installer adds `augmentor` to existing `platform_toolsets.cli` and `known_plugin_toolsets.cli` lists so Hermes Desktop and CLI load its tools in auto mode without rewriting unrelated toolsets. Add a stdlib YAML fallback so `augmentor.hygiene` works with the pinned launcher Python without PyYAML, close proxy HTTP error responses, and skip live-proxy assertions cleanly when the gateway is scheduling-limited.
- Add regression coverage for Desktop `/mode`, auto-mode resume, `gui` network policy, installer toolset lists, and hygiene parsing without PyYAML.

## 2026-12-22 · DeepSeek Harness (DSH) plugin bundle

- Add the native DeepSeek Harness bundle (`dsh-bundle/hermes-augmentor/`, `@local/hermes-augmentor`, `engines.dsh: "^0.3.0-rc.4"`) bringing Hermes Augmentor orchestration directly into DSH Desktop/Web profiles without external npm runtime dependencies.
- Register four Host tools (`augmentor_context`, `augmentor_flow`, `augmentor_mode`, `augmentor_facts`), two operator-only slash commands (`/pflow`, `/mode`), four bundled skills (`augmentor-playbook`, `augmentor-flow`, `augmentor-modes`, `augmentor-cua-browser`), a `conversation.composer.dock` Web UI pill (`client.js`), custom SVG icon/detail artwork, and an on-demand Playwright MCP server row (`@playwright/mcp@latest --browser chrome`).
- Harden the DSH bundle after independent UX review: enforce `proj.phase === 'running'` and `!proj.paused` on `/pflow retry`, allow short explicit SWE triggers (`"use the team"`), and check delegated subagent identity through `ctx.sessions.get(agent.id)`.
- Add Node.js unit tests (`dsh-bundle/hermes-augmentor/tests/augmentor.test.js`), CI coverage (`.github/workflows/test.yml`), and comprehensive documentation ([docs/DSH-PLUGIN.md](docs/DSH-PLUGIN.md), README, Architecture, Configuration, Install, Testing, Verification, and Security).

## 2026-12-21 · Hermes Augmentor v2 hardening

- Add the unified `augmentor/` Desktop and CLI plugin with atomic lifecycle operations, context checkpoints, profile memory boundaries, tool/schema guards, strict model-echo validation, transient-provider retries, corruption quarantine, stale gateway detection and fail-closed approval timeouts.
- Add 50-test top-level regression coverage, including empty HTTP 200 responses, 429/502/503 retry behavior, corrupt JSON/SQLite recovery, Windows/MSYS paths, stale locks and cross-profile memory writes.
- Add [v2 readiness evidence](docs/V2-READINESS.md) and keep the existing Project Context, Project Flow, Red-team Ops and Hermes+++ payloads unchanged.

## 2026-12-17 · Lessons baked in, Hermes+++ packaged, Agent 1.0.6 baseline

- Add [curated lessons learned](docs/LESSONS-LEARNED.md), the auto-discovered `augmentor-playbook` skill (offered when `project_flow` + `project_context` toolsets are enabled and preloaded by `start` with `project-flow:guide`), and the `augmentor-launcher-selftests` skill. `augmentor.cmd start` requires and preloads the playbook; health reports its status.
- Add permanent tooling: `tools/release_check.py` (source/plugin tree pins, launcher gate and hashes, retired model aliases, documentation coverage, skills and LF `SHA256SUMS.txt`), `tools/install_skill.py` (safe skill install/update) and tests. Staging now includes both skills.
- Package Hermes+++ 1.0.0 (`hermes-plus-plus`) across README, SECURITY, architecture/configuration/install/testing/verification/operator docs and the Windows lifecycle guide; fix the stale `modes/settings.example.json` retired Orca aliases and re-home `ds-worker-2` to the TokenRouter pair so fresh staging cannot re-seed dead routes.
- Rehearse and move the Windows launcher baseline to Hermes Agent 1.0.6 stable / Desktop 2026.8397.2045.0 (ref `bfc3c81`): full portable suites, native host integrations and the Windows kit pass on the registered package; manifest, independent tests, docs and launcher hashes are synchronized.
- Fix worker-context test hygiene (D5): mode and red-team unit tests clear inherited `HERMES_KANBAN_*`, delegated-child and cron-worker markers in `setUp` and restore them, so the same suites pass in a clean shell and inside a Kanban worker.
- Add `tools/release_check.py` to CI and the Windows test runner, plus `tools/test_install_skill.py`.

## 2026-12-16 · Windows Agent 1.0.4, active-profile safety and Red-team Ops

- Rehearse the pinned Windows launcher against Hermes Agent 1.0.4 stable and Desktop 2026.8340.2061.0; the Flow native integration passed and all 32 portable tests remained green.
- Make launcher health, compatibility, start, status, backup and restore profile-aware: follow `%APPDATA%\Hermes\active-profile.json`, support `--profile NAME`, verify the CLI's reported config path, and refuse cross-profile snapshot restore. `agent2` plugin data, toolsets and shop settings can now be checked independently.
- Refuse `approvals.mode: off` in health, compatibility and start; remove the old warning-only behavior. Diagnostics records a nonzero `hermes doctor` result without aborting the diagnostic bundle.
- Add Red-team Ops 1.0.0: `/redteam` operator status/authorize/revoke, `redteam_ops` status/plan/run/report, and a guide skill. Loopback lab only by default; exact target/path/port/parameter scope, expiry, rate/request caps, serialized runs, policy-bound one-use permits for non-loopback targets, redacted local evidence and delegated/messaging/worker refusals.
- Add seven red-team unit tests, a native Hermes host integration using an ephemeral loopback server, and a native PowerShell test runner (`tools/test-windows.ps1 -IncludeNative`) so Git Bash is not required.
- Update staging, Windows fixture contracts, manifests, checksums and documentation to three pinned plugin payloads.

## 2026-12-14 · Windows Agent 1.0.3 baseline

- Package the original Project Context and Project Flow 1.0.0 payloads with their examples, tests, provenance and notices. No plugin schema or payload change.
- Move the Windows launcher's reviewed Agent gate from 1.0.2 to 1.0.3 stable after operator authorization. Centralize the exact banner and retain refusal of other releases. Update version metadata, fingerprints and independent tests.
- Include the self-provisioning Windows fixture and failure-path tests. Isolate Flow's fresh-copy verification so the harness no longer deletes a caller's `verify` directory.
- Resolve the demo subprocess from its component directory so checkpoint recovery works from the repository root.
- Reject staging inside the checkout or known Hermes homes before creating output. Exercise board-only mismatches, version warnings, tampering, linked parents and caller-file preservation.
- Add offline staging, portable CI configuration, deployment, operations, recovery, configuration, security and publication guides, and a blank human acceptance worksheet.

See [verification and limits](docs/VERIFICATION.md). This source snapshot is not an upstream Hermes release or a replacement for either original component update ZIP.
