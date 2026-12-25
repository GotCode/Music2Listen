# Local CI: run before opening or merging a pull request.
#   powershell -ExecutionPolicy Bypass -File ci.ps1
# Uses its own environment in .venv-ci so the app's Python is left alone.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$venv = if ($env:M2L_CI_VENV) { $env:M2L_CI_VENV } else { Join-Path $PSScriptRoot '.venv-ci' }
$python = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $python)) { python -m venv $venv }

function Invoke-Step($name, [scriptblock]$run) {
    Write-Host "== $name"
    & $run
    if ($LASTEXITCODE -ne 0) { Write-Host "CI FAILED: $name" -ForegroundColor Red; exit 1 }
}

Invoke-Step 'Install test tools' { & $python -m pip install -q --disable-pip-version-check -r requirements.txt pytest ruff }
Invoke-Step 'Lint (errors only)' { & $python -m ruff check . --select 'E9,F' --no-cache }
if (Get-Command node -ErrorAction SilentlyContinue) {
    Invoke-Step 'JavaScript syntax' { node --check static/app.js; if ($LASTEXITCODE -eq 0) { node --check static/tracks.js } }
} else { Write-Host '== JavaScript syntax skipped (Node.js not installed)' }
Invoke-Step 'Tests' { & $python -m pytest -q -p no:cacheprovider }
Write-Host 'CI passed' -ForegroundColor Green
