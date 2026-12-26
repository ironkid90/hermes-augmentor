# Verification record · 26 December 2026

**Scope:** one Windows 11 x64 PC, Hermes Desktop **2026.8478.2506.0**, Hermes Agent **1.0.8 stable**
(`install-stamp.json` ref `a6a705983d77be85fa50121eb5f7768f4f6c321d`), managed Python 3.14.9 and
SQLite 3.53.1 with FTS5. The registered package was confirmed with
`Get-AppxPackage -Name '*Hermes*'` (Status `Ok`). [Versions](../windows/versions.json) records the
baseline, source revision and component digests. Reproduce using the [test guide](TESTING.md). No
live provider dispatch, paid call or human workflow acceptance is claimed.

| Check | Observed |
| --- | --- |
| Host baseline | The registered 1.0.8 package was rehearsed on a disposable copy of the active `dot-staging` profile before moving the strict launcher pin: isolated `health` exited 0 with the exact banner and no warning, `start` passed all gates with the final chat intercepted, and the previous 1.0.6 pin still refused `start`. All four pinned 1.0.0 plugins validate (15 checks each, no warnings) and pass Plugin Doctor. `REHEARSED_AGENT`, `versions.json`, independent tests, docs and both launcher hashes were updated together. `health`/`compat` still warn and `start` still refuses other releases. After the Desktop plugin update, installed launcher pins were synchronized and live `health`/`compat` both exited 0 against the updated plugin trees. |
| Installed plugins | All four pinned 1.0.0 plugins plus Augmentor 2.0.0 validate and doctor with no warnings on live `default`, `dot-staging` (Desktop active) and `agent2`; ACP check OK. Live `health` exited 0 on the active profile: `Hermes Agent v1.0.8 - stable`, profile `dot-staging` (Desktop active), `augmentor-playbook skill: installed`, four enabled plugins with matching file pins, CLI toolsets OK, `approvals.mode: manual`, boards idle. `compat` exited 0. Approvals policy and gateway state were not changed; live profile updates are listed in the Desktop row. |
| Portable suites | `tools/test-windows.ps1`: Context 27, Flow 32, Red-team Ops 7, Hermes+++ 6 — all pass on the 1.0.8 host; disposable Context demo indexed, searched and restored cleanly. Unified Augmentor v2 suite: 56 tests OK (3 live-proxy checks skipped because the local gateway returned 429 `[Gateway Scheduling Limited]`); `modes` and `redteam` suites also pass under simulated worker-context environment markers. |
| Offline launcher/tooling | `windows/test_baseline.py` 10/10 (rehearsed start preloads `project-flow:guide` + `augmentor-playbook`; refuses missing playbook, the previous 1.0.6 and neighboring 1.0.7/1.0.9 releases, nightly/rc builds, workers, unsafe approvals and mismatched boards); `tools/test_stage.py` 6/6; `tools/test_host_copy.py` 2/2; `tools/test_install_skill.py` 3/3; `tools/release_check.py` passes and `SHA256SUMS.txt` is LF and complete. |
| Native integrations | `tools/test-windows.ps1 -IncludeNative` passed on the 1.0.8 host: Red-team Ops hooks/commands/permits/redacted evidence, Hermes+++ hook/`/mode`/MoA panel/Shannon 3.5 director/SWE roles (including the Desktop gateway-key alias, `gui` platform policy and `/mode auto` resume block), and Flow native tool/slash/skill/lost-reply recovery/parallel processes/failure/restart/retry/3-of-3 reviewed join plus fresh-copy 32 portable tests. No live model call. |
| Desktop plugin and auto mode | `augmentor.plugin_installer install` updated live `augmentor` in `default`, `dot-staging` and `agent2`, enabled it, and added `augmentor` to existing `platform_toolsets.cli` and `known_plugin_toolsets.cli` lists in `default`/`agent2` (`dot-staging` already listed it) without changing unrelated toolsets. Updated `hermes-plus-plus` payload matches source in all three profiles; retired Orca free-alias fallbacks were removed from `default`/`agent2` settings (`dot-staging` was already clean). Pre-change backups are under each profile's `backups/augmentor-desktop-auto-20261226-095126`; installer/config backups were also written. No gateway or Desktop restart was performed and `state.db` was opened read-only. Offline coverage: `modes/tests/test_modes.py` 6/6 (legacy Desktop full-key adoption, `/mode shannon`, `gui` platform policy, full-key tool call, `/mode auto` resume, `desktop`/`gui` surfaces); hygiene passes with the pinned Python without PyYAML. |
| Windows kit | The host-specific `check_lifecycle.py` reference-machine kit was not rerun for this pin move; its last full 21/21 record (17 December 2026, Agent 1.0.6) is retained below. Live `health`/`compat` and the isolated start rehearsal were run directly on 1.0.8. |
| Skills | `augmentor-playbook` is installed in the active `dot-staging` profile (live health reports it installed and `start` preloads it with `project-flow:guide`). Its `requires_toolsets: [project_flow, project_context]` condition offers it only when the Augmentor toolsets are enabled. |

## Findings and limits

- **Profile-specific approvals:** the active Desktop profile `dot-staging` has `approvals.mode: manual`. The separate `default` profile still has `approvals.mode: off` and was not changed; `augmentor.cmd --profile default health` refuses until that profile is deliberately set to `manual`/`smart` in Hermes. The launcher reports but does not change approval policy.
- **Host pin moved after rehearsal:** the launcher baseline moved from 1.0.4 to 1.0.6 (17 December 2026) and from 1.0.6 to 1.0.8 (26 December 2026) only after rehearsal on the registered package; other versions still warn on `health`/`compat` and fail `start`. This does **not** approve future host upgrades.
- **No live acceptance claim:** offline, mocked, native-disposable-home, isolated-rehearsal and read-only live checks do not prove real provider spending, a live Desktop chat turn, optional Codex/advice/computer-use lanes or end-to-end operator dispatch. The host harness emitted a non-fatal Requests character-detection warning; no vendor dependency was installed or changed. No hosted GitHub Actions run is claimed at the time of this local record.
- **Security boundaries unchanged:** local storage is not tenant isolation; plugin guards do not sandbox a shell or same-account process. Keep `approvals.mode` at `manual`/`smart`, keep backups private, treat outputs and retrieved text as untrusted. See [Security](../SECURITY.md) and [Lessons learned](LESSONS-LEARNED.md).

## DeepSeek Harness (DSH) bundle verification · 22 December 2026

**Scope:** Windows 11 x64, DeepSeek Harness `0.3.0-rc.4` (`desktop` profile), Node.js `v26.15.0`, `@playwright/mcp` `0.0.88` with local Google Chrome.

| Check | Observed |
| --- | --- |
| Bundle syntax & unit suite | All 8 JS files pass `node --check`; `node --test dsh-bundle/hermes-augmentor/tests/augmentor.test.js` passes 3/3 suites (Context indexing/staleness/CAS/secret filter, Flow disjoint writes/single sink/human-gated lifecycle/cancelled-retry refusal, Mode classification/short explicit SWE trigger/fact ledger/subagent `ctx.sessions` guard). |
| Live DSH profile install | Installed via `plugin_manager` `install_bundle` (`application: applied`, zero warnings) with `engines.dsh: "^0.3.0-rc.4"`. |
| Live Cordis & tool checks | Verified `include:hermes-augmentor`, `include:mcp-server-playwright`, all 4 tools (`augmentor_context`, `augmentor_flow`, `augmentor_mode`, `augmentor_facts`), 4 bundled skills, live `conversation.composer.dock` occupant (`hermes-augmentor-badge`), and on-demand Playwright MCP tool loading (`browser_tabs` + `browser_close`). |
| Independent UX review | Subagent review verified theme tokens, self-contained SVGs, and flow clarity; caught 3 issues (retry on cancelled flow, short explicit SWE prompt length gate, `ctx.sessions` lookup for subagent guard) which were fixed, recomposed, and re-verified. Rendered visual layout in the authenticated Web GUI remains to be visually confirmed by the operator. |

# Historical verification · 17 December 2026 (Agent 1.0.6)

**Scope:** one Windows 11 x64 PC, Hermes Desktop **2026.8397.2045.0**, Hermes Agent **1.0.6 stable**
(`install-stamp.json` ref `bfc3c81caa2837c53baa6930c3c9a458b1c0acc0`), managed Python 3.14.9 and
SQLite 3.53.1 with FTS5. The registered package was confirmed with
`Get-AppxPackage -Name '*Hermes*'` (Status `Ok`). [Versions](../windows/versions.json) records the
baseline, source revision and component digests. Reproduce using the [test guide](TESTING.md). No
live provider dispatch, paid call or human workflow acceptance is claimed.

| Check | Observed |
| --- | --- |
| Host baseline | The registered 1.0.6 package was rehearsed before moving the strict launcher pin: the portable suites and native host integrations passed, then `REHEARSED_AGENT`, `versions.json`, independent tests, docs and both launcher hashes were updated together. `start` still refuses other releases. |
| Installed plugins | All four (`project-context`, `project-flow`, `redteam-ops`, `hermes-plus-plus`) validate and doctor with no warnings; ACP check OK. Live `health` exited 0: `Hermes Agent v1.0.6 - stable`, profile `default`, `augmentor-playbook skill: installed`, four enabled plugins with matching file pins, CLI toolsets OK, `approvals.mode: manual`, boards idle. |
| Portable suites | Context 27, Flow 32, Red-team Ops 7, Hermes+++ 5 — all pass. The mode and red-team suites also pass with simulated `HERMES_KANBAN_TASK`/`HERMES_KANBAN_WORKSPACE`/`HERMES_DELEGATED_CHILD_CONTEXT` worker markers (D5 hermetic-test fix). |
| Offline launcher/tooling | `windows/test_baseline.py` 10/10 (rehearsed start now preloads `project-flow:guide` + `augmentor-playbook`, refuses missing playbook/other versions/workers/unsafe approvals/mismatched board); `tools/test_stage.py` 6/6 (four plugin trees + two skills); `tools/test_host_copy.py` 2/2; `tools/test_install_skill.py` 3/3; `tools/release_check.py` passes and `SHA256SUMS.txt` is LF and complete. |
| Native integrations | `tools/test-windows.ps1 -IncludeNative` passed on the 1.0.6 host: Red-team Ops hooks/commands/permits/redacted evidence, Hermes+++ hook/`/mode`/MoA panel/Shannon 3.5 director/SWE roles, and Flow native tool/slash/skill/lost-reply recovery/parallel processes/failure/restart/retry/3-of-3 reviewed join plus fresh-copy 32 portable tests. No live model call. |
| Windows kit | On the updated live launcher: `check_lifecycle.py` 21/21, `test_fixture_contract.py` 10/10, `test_fixture_invocations.py` 12/12. The kit self-provisioned and cleaned its private `.lifecycle-*` homes; live calls stayed read-only. |
| Skills | `augmentor-playbook` and updated `augmentor-launcher-selftests` were installed into the default and `agent2` profiles via `tools/install_skill.py`. Hermes discovers `augmentor-playbook` as a local enabled skill; its `requires_toolsets: [project_flow, project_context]` condition offers it only when the Augmentor toolsets are enabled. |

## Historical findings and limits

- **D1 fixed in source:** `modes/settings.example.json` no longer contains the retired Orca free
  aliases and `ds-worker-2` is re-homed to `tokenrouter:deepseek/deepseek-v4.1-flash-1017-free`.
  Staging a fresh install can no longer re-seed those dead routes. Live profile routing patches
  (01–04, including optional guardrail numbers) remain a separate operator decision and were not
  applied to `config.yaml` by this repository work.
- **D5 fixed:** mode and red-team unit tests previously passed in a clean shell but failed inside a
  Kanban worker because the native operator gate correctly refuses worker contexts. Tests now
  clear and restore inherited worker/delegated/cron markers in `setUp`; production guards are
  unchanged and covered by explicit denial tests.
- **Packaging gate closed:** README, SECURITY, architecture/configuration/install/testing/
  verification/operator docs, the Windows lifecycle guide and changelog now cover
  `hermes-plus-plus`; `tools/release_check.py` enforces that coverage plus pins, launcher hashes,
  baseline, retired-alias scan, permanent skills and the checksum manifest in CI.
- **Host pin moved after rehearsal:** the initial launcher was pinned to 1.0.4 while the registered
  host had moved to 1.0.6. The baseline was updated only after the full rehearsal above; other
  versions still warn on `health`/`compat` and fail `start`. This does **not** approve future host
  upgrades.
- **No live acceptance claim:** offline, mocked, native-disposable-home and read-only live checks do
  not prove real provider spending, Desktop parity, optional Codex/advice/computer-use lanes or
  end-to-end operator dispatch. The host harness emitted a non-fatal Requests character-detection
  warning; no vendor dependency was installed or changed. No hosted GitHub Actions run is claimed
  at the time of this local record.
- **Security boundaries unchanged:** local storage is not tenant isolation; plugin guards do not
  sandbox a shell or same-account process. Keep `approvals.mode` at `manual`/`smart`, keep backups
  private, treat outputs and retrieved text as untrusted. See [Security](../SECURITY.md) and
  [Lessons learned](LESSONS-LEARNED.md).

## Distinct end-to-end acceptance record

The earlier **isolated-only** 35-item assessment reported **8 PASS, 0 FAIL, 24 BLOCKED, 3 NOT TESTED**.
Passed: O1, O2, O3, B1, B2, L2, L5, S2. Not tested: H3, U2, S1. Other rows were blocked. These
historical rows have not been promoted by later launcher tests. A fresh
[operator assessment](ACCEPTANCE.md) is required for supervised dispatch, real provider costs and
concurrency, Desktop parity, optional integrations and end-to-end recovery.

## Historical verification · 14 December 2026 (Agent 1.0.3)

**Scope:** one Windows 11 x64 PC, Hermes Desktop 2026.8299.1770.0, Agent 1.0.3 stable, Python 3.14.9
and SQLite 3.53.1 with FTS5. No live workflow acceptance or paid dispatch is claimed.

| Check | Observed |
| --- | --- |
| Original releases | Both component ZIPs matched their recorded SHA-256. The Flow archive's 53 checksum entries verified; its embedded Context distribution matched all 25 files of the companion. Both installed payloads matched the trusted trees (14 Context, 12 Flow files, excluding generated caches). |
| Installed CLI | `health` and `compat` each exited 0 on the new stable baseline. CLI toolsets and ACP passed. Both plugins enabled; validation 15 checks each, no warnings. Doctor registered two Context tools and one Flow tool plus one hook. |
| Context | 27 tests passed. The disposable demo indexed two files, skipped one, returned `pricing.py` at line 1, resumed a review checkpoint in another process and cleaned up. |
| Flow | 32 tests passed. The native integration also exercised registration, lost-reply recovery, scripted parallel processes, failure, pause, restart, correction and a reviewed three-job join. A caller-owned `verify` sentinel survived the corrected harness. Two additional regressions verified preservation on successful and failed copies. |
| Launcher entry | Six offline tests passed, including both version warning paths and refusal of other versions, worker sessions and a mismatched board. A negative control on a disposable copy confirmed the board-only test detects removal of the board check. The real pre-chat checks were exercised with the final interactive process intercepted. No model request or operator approval was part of that check. |
| Windows suite | 21/21 on a fresh fixture and 21/21 with a caller-owned fixture present. The existing file was unchanged. 10/10 fixture contracts and 12/12 process tests passed. No private lifecycle directories were left behind. The two 21-test runs repeat the same checks. |
| Staging | Six staging checks passed for a new layout, refusal to overwrite, nested source paths, protected destinations, linked parents and altered release files. No staged sample was applied over existing data. |

### Historical findings and limits

- The initial launcher was pinned to 1.0.2, not the installed 1.0.3. After backup and operator approval, the strict Agent check, independent test, host metadata and launcher hashes were updated together. Other versions still fail `start`. This does **not** approve future host upgrades.
- The original offline harness could delete an existing `verify` directory in its working directory. Reproduced on a disposable sentinel and corrected by keeping verification under its owned temporary root. Neither plugin needed a payload change.
- Review found that the staging helper could create output inside its own source package. It now checks the destination before creating any directory. The original board test also changed the root; it now changes only the board.
- **Shell approval prompts were off on the reference PC at that time.** This was a warning, not a recommendation. No approval policy, plugin settings or primary profile configuration was changed then. The 17 December 2026 check confirms `approvals.mode: manual` on the default profile.
- The host harness emitted a non-fatal Requests dependency warning about character detection. No vendor dependency was installed or changed. Registration and offline checks are not evidence of provider connectivity.
- Lifecycle checks cannot guarantee global idleness. Backups are private snapshots, not authenticated transactions. Treat staged files and model outputs as untrusted. See [Security](../SECURITY.md).
