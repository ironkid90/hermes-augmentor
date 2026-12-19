# Windows launcher · Hermes Augmentor

**Reviewed baseline, 17 December 2026:** Agent **1.0.6 stable** (ref `bfc3c81`) on Desktop **2026.8397.2045.0**, managed Python **3.14.9**, Project Context, Project Flow, Red-team Ops and Hermes+++ (`hermes-plus-plus`) **1.0.0**, plus the `augmentor-playbook` and `augmentor-launcher-selftests` skills. The helper follows the Desktop active local profile (`%APPDATA%\Hermes\active-profile.json`), or an explicit `--profile NAME` / `--profile default`, and targets the disposable `shop` example for project chat. It does not install Hermes or enable paid services. See the repository's `docs/INSTALL.md` for setup and `docs/OPERATOR.md` for the supervised trial.

## Check before use

From a local PowerShell, not a dispatched task:

```powershell
$A = Join-Path $env:LOCALAPPDATA 'HermesAugmentor'
$cmd = Join-Path $A 'augmentor.cmd'
& $cmd health
& $cmd compat
& $cmd status
& $cmd --profile default health
hermes config get approvals.mode
```

Check every exit code (`$LASTEXITCODE` immediately after each command). A zero health code can include unrehearsed-version warnings. All four 1.0.0 plugin trees must match, local `settings.json` must exist for the inspected profile, CLI toolsets and ACP must pass, and the Agent release must match. `health`, `compat` and `start` now **refuse** `approvals.mode: off`; set `manual` or `smart` via Hermes and open a new chat. This launcher reports but does not change approval policy. Check the real boards yourself; the idle indicator can miss unavailable databases, nonstandard locations or future work. Never paste raw status or logs into an issue.

| Verb | Behavior and boundary |
| --- | --- |
| `health` | Default. Checks the CLI/profile identity, pinned plugin files, local plugin data, toolsets, safe approval mode, ACP and a best-effort board summary. Use `--profile default` or `--profile agent2` to override Desktop discovery. |
| `status` | Private JSON including mode, profile, paths, gateway output and discovered board counts. |
| `compat` | Compares host version, checks files/settings, validates all four packages and runs Plugin Doctor. No upgrade. |
| `diagnose` | Executes trusted plugin and host probes, including gateway and computer-use diagnostics. Writes a **private**, partly redacted log under `diagnostics`. |
| `start` | Requires the exact rehearsed stable Agent, safe approvals, matching plugin pins, the `augmentor-playbook` skill and matching project `shop` settings for `augmentor-acceptance` in the selected profile. Opens local CLI chat for that profile in the sample root with `project-flow:guide` and `augmentor-playbook` preloaded. No automatic task approval. A new chat can contact providers. |
| `stop` | Checklist only. Type `/pflow shop pause` yourself, wait for existing jobs to stop and exit chat. Even with `--execute` the launcher waits for observed idleness; it does not pause work, kill workers or stop the gateway. |
| `codex-check` | Optional pinned native binary/version and login-status check; exit 3 means login not verified. Not a model call. The binary is **not** distributed here. |
| `backup` | Immediately writes a private copy of all four plugin trees, data, state and configuration for the selected profile under `backups`. `--full` additionally requests a live Hermes backup that can contain credentials. Never upload either. |
| `update` | Checks update metadata; not an automatic updater. Application requires a reviewed original component **ZIP**, its recorded SHA-256, matching tree pin, confirmation and `--execute --archive PATH`. This repository ZIP is not that input. |
| `disable` / `enable` | Preview by default. Explicit application changes all four plugin registrations and their CLI toolsets, not the whole profile. Verify all toolsets afterwards; a partial flag state can look enabled. |
| `uninstall` | Preview first; disable before removing code. Preserves plugin data, sample folders and boards. |
| `restore --source PATH` | Preview identifies a snapshot, not a complete validation. Applied restore overlays code and data; it does not delete extra files, revert config, or restore launcher files. |

## Private maintenance

**Close other sessions and stop writers first.** Confirm every relevant board is idle before backup, disable, enable, uninstall, update or restore. Scheduled work can restart. Snapshot copies are not transactional or encrypted. Do not run maintenance while a profile or plugin database is being updated. Keep a separate known-good private backup. Only trust snapshots you made locally and inspected; the manifest is not a signature. Check `state.json` mode, source, timestamp, every entry under `data`, and verify no extras or links. Do not mix isolated and live snapshots. Rehearse restoration in a separate disposable home before live recovery.

```powershell
& $cmd disable       # preview; no permission to apply
& $cmd uninstall     # preview only
& $cmd update        # check only
# Example of one deliberate change, after backup and idle checks:
# $env:AUGMENTOR_CONFIRM = 'REMOVE-AUGMENTOR'
# try { & $cmd disable --execute } finally { Remove-Item Env:AUGMENTOR_CONFIRM }
```

Use the same one-command confirmation pattern for a separately reviewed `enable`, `uninstall`, `update --archive PATH` or `restore --source PATH`, each with `--execute`. Do not combine dry-run and execute flags or leave confirmation set in a shell. On failure check both plugin rows and toolsets before retrying. A changed `config.yaml` is not overwritten by restore. Re-register with the installation instructions, start a new session and verify health. Never indiscriminately copy a profile backup over a current profile.

## Version changes and recovery

- `augmentor.cmd` chooses the specific user-managed Python below `%LOCALAPPDATA%\hermes\tools`, not PATH. The CLI comes from `%LOCALAPPDATA%\Microsoft\WindowsApps\hermes.exe`. If either moved, stop and review the installed package. Do not modify WindowsApps.
- `REHEARSED_AGENT` in `augmentor_lifecycle.py` is the single gate for health, compatibility and start. Only the banner separator is normalized. A different version warns on health/compat and refuses start. Editing `versions.json` alone cannot lift it. The current value is `Hermes Agent v1.0.6 - stable`, rehearsed against the registered MSIX payload (`install-stamp.json` ref `bfc3c81caa2837c53baa6930c3c9a458b1c0acc0`). Require an isolated rehearsal and an explicit operator decision for the next baseline. Update the constant, independent test expectations, host metadata, launcher hashes, tests and docs together. `start` also requires `skills/augmentor-playbook/SKILL.md` in the selected profile and preloads it with `project-flow:guide`; install it from `skills/` with `tools/install_skill.py` or the staged copy step.
- For launcher rollback, close the helper and restore its matching `augmentor.cmd`, `augmentor_lifecycle.py`, `versions.json` and guides from the **same verified private launcher backup**. Do not downgrade Hermes or overwrite plugins. If the old host pin differs, expect Start to refuse again.
- Exit 2 means stop and investigate the printed reason. Check version, CLI alias, profile, package integrity and paths before retrying. A worker or delegated child cannot start operator chat or change registrations. Never clear worker markers to bypass this.
- A separate test home needs both an absolute `HERMES_HOME` whose last component includes `trial`, `isolated` or `rehearsal` and `AUGMENTOR_ISOLATED=1`. This is not a sandbox. Never use an existing profile, symlink, junction or private configuration as a fixture. Use the test kit instead.
