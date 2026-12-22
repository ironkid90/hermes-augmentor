# Test guide

Use trusted code, synthetic files and a local account. Check the [security boundaries](../SECURITY.md) before execution. No model job is required. The Windows kit reads the installed host and can invoke diagnostics; do not run it in CI or on someone else's profile.

## 0. Native Windows runner

From a trusted checkout in PowerShell, no Git Bash required:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\test-windows.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\test-windows.ps1 -IncludeNative
```

The default run covers launcher baseline, staging, host-copy preservation, skill installation, release contract (`tools/release_check.py`), Context (27), Flow (32), Red-team Ops (7), Hermes+++ (`hermes-plus-plus`, 5) and the disposable demo. `-IncludeNative` derives the installed Hermes host source and site-packages from `hermes --version`, copies only test code into a new temporary kit, and runs the Red-team Ops, Hermes+++ and Flow native host integrations against disposable homes and loopback servers. It does not call a model or alter a live profile.

Unit tests that mock the host clear inherited `HERMES_KANBAN_*`, delegated-child and cron-worker
markers in `setUp` and restore them, so the suite behaves the same in a clean shell and inside a
Kanban worker. The production operator gates remain strict; never weaken them to make a test pass.
Run the mode and red-team suites once with simulated `HERMES_KANBAN_TASK`/`HERMES_KANBAN_WORKSPACE`
when changing those tests.

## 1. Source integrity and portable checks

Compare the ZIP SHA-256 with a trusted external value before extraction. From the extracted repository root, in Git Bash:

```bash
set -eu
sha256sum -c SHA256SUMS.txt
python -B flow/upstream/demo.py
python -IB -X utf8 tools/release_check.py
python -IB -X utf8 tools/test_stage.py
python -IB -X utf8 tools/test_host_copy.py
python -IB -X utf8 tools/test_install_skill.py
python -IB -X utf8 windows/test_baseline.py
(cd flow/upstream && python -B -W error -m unittest discover -s tests -v)
(cd flow && python -B -W error -m unittest discover -s tests -v)
(cd redteam && python -IB -X utf8 -W error -m unittest discover -s tests -v)
(cd modes && python -IB -X utf8 -W error -m unittest discover -s tests -v)
node --test dsh-bundle/hermes-augmentor/tests/augmentor.test.js
```

PowerShell alternative for the file inventory:

```powershell
foreach ($line in Get-Content -LiteralPath .\SHA256SUMS.txt) {
    if ($line -notmatch '^([0-9a-f]{64})  (.+)$') { throw 'Malformed checksum' }
    $expected = $Matches[1]; $file = $Matches[2]
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $file -ErrorAction Stop).Hash -ne $expected) { throw "Mismatch: $file" }
}
```

The inventory covers the source snapshot except itself, not untracked additions. It is not a signature. `tools/release_check.py` verifies pins, launcher hashes, the Agent baseline, retired-alias removal, required docs, permanent skills and the LF manifest; `--write` regenerates `SHA256SUMS.txt` from tracked/non-ignored files. See [Context tests](../flow/upstream/VERIFICATION.md) and [Flow tests](../flow/FLOW-VERIFICATION.md). The [GitHub workflow](../.github/workflows/test.yml) targets Windows and Linux with Python 3.11 and 3.14. It does not install Hermes, run the launcher kit, authenticate to providers or dispatch jobs.

## 2. Local Hermes integration

Prefer `tools/test-windows.ps1 -IncludeNative`, which resolves the installed host without Git Bash. For manual or Git Bash runs, use matching host sources and site-packages from a trusted installation and ABI-compatible Python (here 3.14.9 x64). Do not install test packages inside the app. From Git Bash in `flow/` set `FLOW_AGENT_SRC` to the absolute native path of the host's `hermes-agent` source and `FLOW_AGENT_SITE` to its matching `venv/Lib/site-packages`. Paths on Windows start with a drive letter. Then:

```bash
HERMES_DISABLE_LAZY_INSTALLS=1 bash run-host.sh
```

The Red-team Ops host test runs similarly from `redteam/` with `PYTHONPATH` containing `.`, the host source and matching site-packages: `python -B tests/host.py`. It starts an ephemeral loopback HTTP server and uses a temporary Hermes home.

The harnesses use a temporary home to exercise native registrations, Kanban/persistence and red-team permits/probes with local servers and scripted jobs, **not** live model dispatch or external scanning. Look for a reviewed final join and passing regressions. Fresh-copy verification takes place under the harness-owned temporary root, not a caller's `verify` folder. Separately, `bash check-host.sh` in each component directory uses the local Hermes CLI for validation.

## 3. Windows reference-machine kit

Use an idle, trusted Windows machine with the [pinned host](../windows/versions.json), installed plugins and helper. Review `invoke`, `setUpModule` and the **private-copy** tamper test. No background worker, inherited maintenance consent or concurrent suite. Allow several minutes per pass.

This is a regression specification for **one configuration**, not an installation requirement. It checks the original machine's `approvals.mode: off` output, a pinned optional Codex binary with an empty sign-in store, and gateway-dependent diagnostic output. These may fail elsewhere. **Do not disable prompts, sign in or weaken a check to pass.** Record the discrepancy. No optional binary is in the source ZIP.

PowerShell from repository root. Build all four `dist` directories so every test uses explicit release trees. The main script alone can fall back to installed code when `dist` is absent; that is not the complete kit.

```powershell
$ErrorActionPreference = 'Stop'
$py = Join-Path $env:LOCALAPPDATA 'hermes\tools\python-3.14.9+20261021-win32-x64\python.exe'
$kit = Join-Path $env:LOCALAPPDATA ('Augmentor-Kit-' + [guid]::NewGuid().ToString('N'))
if ($env:AUGMENTOR_CONFIRM -or $env:AUGMENTOR_ISOLATED) { throw 'Use a fresh local operator shell' }
New-Item -Path $kit -ItemType Directory | Out-Null
New-Item -Path "$kit\dist\ctx","$kit\dist\flow","$kit\dist\redteam","$kit\dist\modes" -ItemType Directory -Force | Out-Null
Copy-Item -Path .\windows\tests\*.py -Destination $kit
Copy-Item -LiteralPath .\flow\upstream\project_context -Destination "$kit\dist\ctx" -Recurse
Copy-Item -LiteralPath .\flow\project_flow -Destination "$kit\dist\flow" -Recurse
Copy-Item -LiteralPath .\redteam\redteam_ops -Destination "$kit\dist\redteam" -Recurse
Copy-Item -LiteralPath .\modes\hermes_plus_plus -Destination "$kit\dist\modes" -Recurse
Push-Location $kit
try {
    & $py -B -X utf8 check_lifecycle.py
    if ($LASTEXITCODE -ne 0) { throw 'Lifecycle suite failed' }
    & $py -B -X utf8 test_fixture_contract.py
    if ($LASTEXITCODE -ne 0) { throw 'Fixture contract failed' }
    & $py -IB -X utf8 test_fixture_invocations.py
    if ($LASTEXITCODE -ne 0) { throw 'Process checks failed' }
    if (Get-ChildItem -Force -Filter '.lifecycle-*') { throw 'Inspect residual data privately' }
} finally { Pop-Location }
```

Never create, replace or remove a caller's `trial-lifecycle`. Each run makes its own directory, verifies fingerprints and uses a synthetic profile. Live calls are limited to `health`, `status`, `compat` and dry-run `stop`. Check cleanup and remove only your own test kit after confirming no processes remain. See [human acceptance](ACCEPTANCE.md) separately.
