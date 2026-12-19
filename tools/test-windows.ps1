param(
    [string]$Python = 'python',
    [switch]$IncludeNative
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$pythonCommand = Get-Command $Python -ErrorAction Stop

function Invoke-Python {
    param([Parameter(Mandatory = $true)][string]$WorkDir, [Parameter(Mandatory = $true)][string[]]$Arguments)
    Push-Location -LiteralPath $WorkDir
    try {
        & $pythonCommand.Source @Arguments
        if ($LASTEXITCODE -ne 0) { throw "Python check failed in ${WorkDir}: $($Arguments -join ' ')" }
    } finally {
        Pop-Location
    }
}

Write-Host '== Offline package, skill and launcher checks =='
Invoke-Python $root @('-I', '-B', '-X', 'utf8', '-W', 'error', 'windows\test_baseline.py')
Invoke-Python $root @('-I', '-B', '-X', 'utf8', '-W', 'error', 'tools\test_stage.py')
Invoke-Python $root @('-I', '-B', '-X', 'utf8', '-W', 'error', 'tools\test_host_copy.py')
Invoke-Python $root @('-I', '-B', '-X', 'utf8', '-W', 'error', 'tools\test_install_skill.py')
Invoke-Python $root @('-I', '-B', '-X', 'utf8', '-W', 'error', 'tools\release_check.py')

Write-Host '== Project Context portable checks =='
Invoke-Python (Join-Path $root 'flow\upstream') @('-B', '-W', 'error', '-m', 'unittest', 'discover', '-s', 'tests', '-v')

Write-Host '== Project Flow portable checks =='
Invoke-Python (Join-Path $root 'flow') @('-B', '-W', 'error', '-m', 'unittest', 'discover', '-s', 'tests', '-v')

Write-Host '== Red-team policy, engine and native-gate checks =='
Invoke-Python (Join-Path $root 'redteam') @('-I', '-B', '-X', 'utf8', '-W', 'error', '-m', 'unittest', 'discover', '-s', 'tests', '-v')

Write-Host '== Hermes+++ mode, MOA, Shannon director and fact-ledger checks =='
Invoke-Python (Join-Path $root 'modes') @('-I', '-B', '-X', 'utf8', '-W', 'error', '-m', 'unittest', 'discover', '-s', 'tests', '-v')

Write-Host '== Disposable Context demo =='
Invoke-Python $root @('-B', '-X', 'utf8', 'flow\upstream\demo.py')

if ($IncludeNative) {
    Write-Host '== Native Hermes host integration =='
    $cli = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\hermes.exe'
    if (!(Test-Path -LiteralPath $cli -PathType Leaf)) { throw 'Hermes CLI not found.' }
    $banner = & $cli --version
    if ($LASTEXITCODE -ne 0) { throw 'Hermes version check failed.' }
    $sourceLine = @($banner | Where-Object { $_ -like 'Install directory:*' })[0]
    if (!$sourceLine) { throw 'Hermes install directory was not reported.' }
    $source = $sourceLine.Substring($sourceLine.IndexOf(':') + 2).Trim()
    $site = Join-Path (Split-Path -Parent $source) 'venv\Lib\site-packages'
    if (!(Test-Path -LiteralPath $source -PathType Container) -or !(Test-Path -LiteralPath $site -PathType Container)) {
        throw "Hermes host source or site-packages not found: $source"
    }
    $kit = Join-Path ([IO.Path]::GetTempPath()) ('Augmentor-Test-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $kit | Out-Null
    $previousPythonPath = $env:PYTHONPATH
    $previousLazy = $env:HERMES_DISABLE_LAZY_INSTALLS
    try {
        Copy-Item -LiteralPath (Join-Path $root 'flow') -Destination (Join-Path $kit 'flow') -Recurse
        Copy-Item -LiteralPath (Join-Path $root 'redteam') -Destination (Join-Path $kit 'redteam') -Recurse
        Copy-Item -LiteralPath (Join-Path $root 'modes') -Destination (Join-Path $kit 'modes') -Recurse
        $env:HERMES_DISABLE_LAZY_INSTALLS = '1'
        try {
            $env:PYTHONPATH = ".;$source;$site"
            Invoke-Python (Join-Path $kit 'redteam') @('-B', '-X', 'utf8', 'tests\host.py')
            Invoke-Python (Join-Path $kit 'modes') @('-B', '-X', 'utf8', 'tests\host.py')
            $env:PYTHONPATH = ".;upstream;$source;$site"
            Invoke-Python (Join-Path $kit 'flow') @('-B', '-X', 'utf8', 'tests\host.py')
        } finally {
            if ($null -eq $previousPythonPath) { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue }
            else { $env:PYTHONPATH = $previousPythonPath }
            if ($null -eq $previousLazy) { Remove-Item Env:HERMES_DISABLE_LAZY_INSTALLS -ErrorAction SilentlyContinue }
            else { $env:HERMES_DISABLE_LAZY_INSTALLS = $previousLazy }
        }
    } finally {
        if (Test-Path -LiteralPath $kit) { Remove-Item -LiteralPath $kit -Recurse -Force }
    }
}

Write-Host 'All requested checks passed.'
