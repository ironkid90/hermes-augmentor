# Install on Windows

Use a trusted checkout, a local PowerShell session, and the account that owns the intended Hermes profile. No administrator rights, `pip`, GitHub login, bundled credentials or vendor-file changes are needed. These steps target **a fresh installation** of the paired plugins on the default Windows profile. If the launcher and plugins already exist, skip to **Check an existing install**. For a different host, use the component guides and test in isolation first; the supplied launcher is deliberately specific.

## 1. Confirm the target, then back up

```powershell
$ErrorActionPreference = 'Stop'
$repo = (Get-Location).Path   # repository root, not a profile or a ZIP viewer
$hh = Join-Path $env:LOCALAPPDATA 'hermes'
$cli = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\hermes.exe'
$py = Join-Path $hh 'tools\python-3.14.9+20261021-win32-x64\python.exe'
$A = Join-Path $env:LOCALAPPDATA 'HermesAugmentor'
$demo = Join-Path $HOME 'augmentor-acceptance'
function Invoke-HermesChecked {
    & $cli @args
    if ($LASTEXITCODE -ne 0) { throw "Hermes stopped ($LASTEXITCODE)" }
}
if (!(Test-Path -LiteralPath $cli -PathType Leaf) -or !(Test-Path -LiteralPath $py -PathType Leaf)) { throw 'Check Hermes installation and runtime paths' }
$cfg = & $cli config path
if ($LASTEXITCODE -ne 0 -or ([string]$cfg).Trim() -ne (Join-Path $hh 'config.yaml')) { throw 'Wrong profile or CLI error' }
Invoke-HermesChecked --version
Get-AppxPackage -Name '*Hermes*' | Select-Object Name,Version,Status
Invoke-HermesChecked config get approvals.mode
Invoke-HermesChecked kanban boards list
```

Stop if the active profile differs from the intended target during a fresh install, an update prompt appears, you are in a worker session, shell approval prompts are off, or the Agent is not **1.0.8 stable** for this launcher. Check [the version manifest](../windows/versions.json). Review gateway, shell approvals, provider/fallback, cloud memory and worker scope before enabling anything. Do not reduce protections to satisfy tests. Pause admissions, stop writers and make a private, recoverable backup of configuration, plugin trees, plugin data, boards and relevant workspaces. Confirm restore access. A backup can contain credentials; do **not** put it in Git. Check [security](../SECURITY.md) first.

## 2. Stage a matched sample, without installing

```powershell
$stage = Join-Path $env:LOCALAPPDATA ('Augmentor-Stage-' + [guid]::NewGuid().ToString('N'))
& $py -IB -X utf8 "$repo\tools\stage.py" $stage
if ($LASTEXITCODE -ne 0) { throw 'Do not install an incomplete stage' }
Get-ChildItem -LiteralPath $stage
```

The stage must not exist. Use a private local path outside the profile, project, synced folders and checkout. Staging refuses paths under this checkout, known Hermes homes, the default Windows launcher and the sample project. It cannot discover arbitrary custom profiles or projects. Do not use shared, linked or untrusted paths. Check the release against a trusted checksum first. The script verifies the four package trees and launcher hashes, copies both permanent skills, a sample `spec.txt`, creates an empty sibling staging directory and generates matched project settings plus the red-team local-loopback and Hermes+++ settings. **Review those files** under `$stage\profile\plugin-data` and `$stage\profile\skills`. The example allows read-only Context for the sample spec, one Hermes worker slot, two attempts and 900 seconds. Codex, external advice and desktop controls are not enabled. Do not commit the generated absolute paths.

## 3. Copy only absent components

Use **only on a fresh profile** after reviewing the targets. Do not merge into existing directories, retained data, links or junctions. Do not create a second sample board if one already exists. The staged `profile` folder is not a profile backup. It must never replace `$hh`.

```powershell
$parts = @('plugins\project-context','plugins\project-flow','plugins\redteam-ops','plugins\hermes-plus-plus',
           'plugin-data\project-context','plugin-data\project-flow','plugin-data\redteam-ops','plugin-data\hermes-plus-plus',
           'skills\augmentor-playbook','skills\augmentor-launcher-selftests')
$targets = @($A, $demo) + @($parts | ForEach-Object { Join-Path $hh $_ })
foreach ($p in $targets) {
    if (Test-Path -LiteralPath $p) { throw "Target exists; stop and inspect: $p" }
}
foreach ($name in @('plugins','plugin-data','skills')) {
    $parent = Join-Path $hh $name
    if (!(Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Path $parent | Out-Null }
    if ((Get-Item -LiteralPath $parent).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected link' }
}
Copy-Item -LiteralPath "$stage\augmentor-acceptance" -Destination $demo -Recurse
Copy-Item -LiteralPath "$stage\HermesAugmentor" -Destination $A -Recurse
foreach ($part in $parts) {
    Copy-Item -LiteralPath (Join-Path "$stage\profile" $part) -Destination (Join-Path $hh $part) -Recurse
}
```

Copying alone does not enable the plugins. If interrupted, compare each destination against the staged files. Do not rerun over partial data. Keep the repository for the owner CLI, tests and documentation. No Codex binary is included.

## 4. Validate, register and index

Use the same PowerShell session and inspect the first two validation reports before enabling. Doctor and validation execute trusted code. Create the dedicated board only when its slug is unused. The command below does not switch the default board.

```powershell
foreach ($name in @('project-context','project-flow','redteam-ops','hermes-plus-plus')) {
    Invoke-HermesChecked plugins validate "$hh\plugins\$name" --json
    Invoke-HermesChecked plugins doctor "$hh\plugins\$name" --ci
}
```

Require successful checks and no warnings. After reviewing the sample and authorizing local setup:

```powershell
Invoke-HermesChecked kanban boards create augmentor-acceptance
Invoke-HermesChecked plugins enable project-context --no-allow-tool-override
Invoke-HermesChecked plugins enable project-flow --no-allow-tool-override
Invoke-HermesChecked plugins enable redteam-ops --no-allow-tool-override
Invoke-HermesChecked plugins enable hermes-plus-plus --no-allow-tool-override
Invoke-HermesChecked tools enable project_context project_flow redteam_ops hermes_plus_plus --platform cli
Invoke-HermesChecked config get approvals.mode
Invoke-HermesChecked config get platform_toolsets.cli --json
```

The launcher checks `kanban` and `delegation` too. If either is missing, decide whether this trusted operator can use it before running `hermes tools enable kanban delegation --platform cli`. Do not grant broad tools to untrusted workers just to satisfy a health check. If Hermes asks for a gateway restart, schedule one with the owner; avoid interrupting other sessions.

From the trusted source distribution, index only the agreed sample file. The owner CLI writes a private index; do not expose it as a worker tool.

```powershell
Push-Location "$repo\flow\upstream"
try {
    '{"project":"shop","board":"augmentor-acceptance","op":"index"}' | & $py -B -m project_context --data "$hh\plugin-data\project-context"
    if ($LASTEXITCODE -ne 0) { throw 'Index failed' }
    '{"project":"shop","board":"augmentor-acceptance","op":"search","query":"cents"}' | & $py -B -m project_context --data "$hh\plugin-data\project-context"
    if ($LASTEXITCODE -ne 0) { throw 'Search failed' }
} finally { Pop-Location }
```

For the generated example expect one indexed file and a hit for `spec.txt`. Re-index after changes. Never send a production checkout to the model just for a test. See the [Context API](../flow/upstream/API.md).

## Check an existing install

```powershell
$cmd = Join-Path $env:LOCALAPPDATA 'HermesAugmentor\augmentor.cmd'
& $cmd health
& $cmd compat
& $cmd status
```

Inspect each result before continuing. Expect `Hermes Agent v1.0.8 - stable`, all four plugins enabled with matching files, the selected profile reported, `augmentor-playbook skill: installed`, CLI toolsets OK, `approvals.mode: manual` (or `smart`), ACP OK, and no unrehearsed-version warning. The launcher follows the Desktop active profile; use `--profile default` or `--profile agent2` to inspect a specific one. If the playbook skill is missing from an existing profile, install or refresh it from the repository with `python -IB -X utf8 tools/install_skill.py --profile-home "$hh"` (add `--replace` after reviewing a changed copy). A new chat is needed to pick up registrations. [Operator walkthrough](OPERATOR.md) is a separate opt-in, **not** an installation step. For a second profile, configure its own plugin data and toolsets and set `approvals.mode` there too.

## Upgrades, rollback and removal

Do not copy the repository over the installation. Rehearse on a disposable profile, compare code, migrations and configuration, back up, then follow [Lifecycle](../windows/LIFECYCLE.md). For a failed **new** install, keep an inventory of what actually changed. Disable only the registrations just added and compare against the pre-install list. Preserve settings, data, board and project until the owner validates recovery. Restore launcher files together from one matching backup. Never delete the entire plugins or profile directory. [Troubleshooting](TROUBLESHOOTING.md) covers version drift and incomplete installs.

## DeepSeek Harness (DSH) installation

To install the native DeepSeek Harness bundle instead of (or alongside) the Hermes Python plugins, point DSH **Plugins → Add plugin** (or `plugin_manager` `install_bundle`) at `<repo>/dsh-bundle/hermes-augmentor`. Full setup, Playwright MCP prerequisites, and upgrade-compatibility automation are documented in [docs/DSH-PLUGIN.md](DSH-PLUGIN.md).
