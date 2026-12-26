---
name: augmentor-launcher-selftests
description: Use when running augmentor launcher self-tests. Runbook.
version: 1.0.0
author: default
license: MIT
metadata:
  hermes:
    tags: [augmentor, launcher, self-tests, windows, kanban]
    related_skills: [sdlc-review, hermes-agent]
---

## When to Use
Running the augmentor launcher acceptance kit (`check_lifecycle.py` and its companions) on Windows, auditing what its 21 tests cover, or deciding anything about `versions.json` version pins or the launcher's Agent-version gates. Load before touching the shared suite, the installed launcher, or any pin.

# Augmentor launcher self-tests (Windows)

## Where things live
- Live launcher dir: `%LOCALAPPDATA%\HermesAugmentor\` (`augmentor.cmd` -> `augmentor_lifecycle.py`, `versions.json`).
- Live profile (never write): `%LOCALAPPDATA%\hermes`.
- Use the maintained checkout `%USERPROFILE%\source\hermes-augmentor` and `docs/TESTING.md`, not a disposable Kanban workspace. Materialize a private scratch kit from `windows/tests/*.py`, `flow/upstream/project_context` as `dist/ctx/project_context`, `flow/project_flow` as `dist/flow/project_flow`, `redteam/redteam_ops` as `dist/redteam/redteam_ops` and `modes/hermes_plus_plus` as `dist/modes/hermes_plus_plus`. Older `Augmentor-fixture-kit.zip` attachments can pin a different host. Never mix revisions.
- Also read `skills/augmentor-playbook/SKILL.md` and `docs/LESSONS-LEARNED.md`; run `python -IB -X utf8 tools/release_check.py` before committing or releasing.
- Pinned Python: `%LOCALAPPDATA%\hermes\tools\python-3.14.9+20261021-win32-x64\python.exe` (3.14.9).

## Run the acceptance kit (the suite self-provisions its fixture)
1. Build the matched kit in a fresh directory (or extract a verified matching kit ZIP); do NOT create `trial-lifecycle`. A complete `dist` is needed for invocation tests. Check the live toolset, host-specific approvals expectation and optional Codex binary prerequisite without changing local settings to fit.
2. `python -B check_lifecycle.py` (21 tests). Companions: `-B test_fixture_contract.py`, `-I -B test_fixture_invocations.py`.
3. Live read-only health: `cmd /c "%LOCALAPPDATA%\HermesAugmentor\augmentor.cmd" health` with `AUGMENTOR_*` scrubbed (exit 0 expected).
4. Require 21 lifecycle, 10 fixture contract and 12 invocation checks on a matching reference machine. Drift can fail `test_health_live`; never reduce protections to pass. The suite seeds and cleans a private `.lifecycle-*` root; never reuse or delete a caller-owned `trial-lifecycle`. Test collisions only in a disposable copy with a sentinel and verify preservation.

## Rules and pitfalls
- Confirm the shared suite still isolates the tamper probe before any full run: older revisions of `test_pin_tamper_detected` wrote the live plugin `__init__.py`; the current suite edits only an unlinked private copy.
- Only `health`, `status`, `compat` and dry-run `stop` may run against the live profile; state-changing verbs require `AUGMENTOR_CONFIRM=REMOVE-AUGMENTOR` and refuse in worker sessions.
- Verify the registered package, CLI banner, `agent-payload/hermes-agent/install-stamp.json` and manifest ref. Make and checksum a separate launcher backup first. In the current 1.0.8 baseline (Desktop 2026.8478.2506.0, ref `a6a705983d77be85fa50121eb5f7768f4f6c321d`) `REHEARSED_AGENT` controls `health`/`compat` warnings and strict `start` refusal. Keep the independent `test_health_live`, `windows/test_baseline.py`, `versions.json` agent/desktop/date/ref and raw-byte `launcher_sha256`, lifecycle docs and local report in sync. Preserve pinned line endings. Rehearse from a disposable kit and check that `start` rejects neighboring releases, mismatched boards and workers. `start` also requires the `augmentor-playbook` skill in the profile's `skills/` directory and preloads it with `project-flow:guide`; install it from `skills/` via `tools/install_skill.py` or the install copy step. Intercept the final `subprocess.call` in a probe rather than opening a paid chat; never clear worker markers or treat the probe as operator consent.
- Moving a version pin is an operator decision, never unilateral: the launcher `start` gate is a production safety check. When the host drifts past the pin, escalate with the exact unapplied edit set; never weaken or relax an assertion to make a number.
- Before claiming a host version is installed, check the registered package: `powershell -NoProfile -Command "Get-AppxPackage -Name '*Hermes*'"`. Unregistered remnants can sit in `C:\Program Files\WindowsApps` and prove nothing; profile backup zips contain no app payload.
- Windows: the WindowsApps `hermes.exe` alias is spawnable; payload binaries under WindowsApps are not (WinError 5) - use the alias or the user-profile Python.
- Under concurrent board load, a suite run can produce a contiguous band of failures with exit code 3221225794 (0xC0000142, Windows process-init failure) - the launcher's own message reads "hermes.exe --version failed (3221225794)". Treat it as resource exhaustion (check free memory and the sibling running-task count), not a defect: prove recovery with a bare `hermes --version` spawn probe, then re-run before reporting any of those tests as regressions.
- Run the full suite as a background job with notify: a loaded run can take ~600 s and the 600 s foreground cap will clip it and report exit 124.
- `test_diagnose_isolated_redacted` depends on the LIVE gateway's multiplexer state: when the default gateway records `served_profiles: []` with `multiplex_standalone_reason "only one profile exists"` in `%LOCALAPPDATA%\hermes\gateway_state.json`, every isolated home's `hermes gateway status` prints "Gateway is not running" and the launcher refuses diagnose with STOP 2. Diagnose with read-only probes only (`hermes gateway status` on the default profile, plus the live `hermes doctor`) - port listeners are the wrong probe, the gateway is PID-based and can be healthy with nothing on the expected ports. Never restart or reconfigure the gateway to make the test pass. The test also FLAPS across runs on byte-identical suite/launcher/host (failed run 38, passed run 41 while the default gateway stayed healthy and `served_profiles` stayed `[]`): the isolated home's status depends on live runtime probes in the payload (`hermes_cli/gateway.py` `_cmd_status`: profile-name resolution, the host multiplexer record, the Windows login-item service scan), so treat a diagnose failure as live gateway runtime state, not a suite/launcher defect - verify first-hand, re-run, and never weaken the launcher's documented STOP 2.
- For a source release, test the extracted Git tree separately from the reference-machine suite. Run the demo from the repository root, `tools/test_stage.py` (with isolated synthetic profile variables), `tools/test_host_copy.py`, `windows/test_baseline.py`, all four component suites (including once with simulated `HERMES_KANBAN_*` worker env) and `tools/release_check.py`. Check the board-only denial by mutating just the board field, not its matching substring in the shop root. Preserve known caller files during success and failure. The staging utility must refuse the checkout and installed homes; the Hermes scratch folder may itself be under HERMES_HOME. Use the portable tests' simulated homes rather than weakening the guard. Verify the Git archive against the index, not an unfiltered folder or stale working-tree bytes.
- On Windows, write generated `SHA256SUMS.txt` with LF newlines (Python `write_bytes` or `tools/release_check.py --write`) — Python's default CRLF makes GNU `sha256sum -c` report false `No such file` failures even when the hashes are correct. Generate from tracked/non-ignored files, never from a stale copy.
- Kanban text attachments are stored ASCII-transliterated (em-dash to hyphen, ellipsis to dots), so an attachment is never byte-identical to a UTF-8 evidence file; cite the workspace sha256 as canonical.
