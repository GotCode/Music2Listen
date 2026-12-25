# Music2Listen installer for Windows 10/11 (Windows PowerShell 5.1+). No admin rights needed.
# 1. Checks Python 3.10+, FFmpeg, Deno; offers to install missing ones with winget.
# 2. Installs the app to %LOCALAPPDATA%\Programs\Music2Listen (per-user).
# 3. Creates a Python virtual environment and installs Flask, yt-dlp, mutagen.
# 4. Adds Start Menu / Desktop shortcuts and an entry in Settings > Apps (for uninstall).
#Requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$Yes,            # answer Yes to all prompts (unattended)
    [switch]$NoDesktopIcon,
    [switch]$NoLaunch,
    # Used by the Setup.exe wizard (Inno Setup), which copies files, makes shortcuts and registers itself:
    [switch]$RuntimeOnly,    # only check/install components + Python environment in -TargetDir
    [switch]$StopOnly,       # only stop running copies, then exit
    [switch]$SkipComponents, # never install missing components (Python still required)
    [string]$TargetDir
)

# 'Continue' so stderr from native tools (pip/winget warnings) never aborts setup;
# critical cmdlets use -ErrorAction Stop and exit codes are checked explicitly.
$ErrorActionPreference = 'Continue'
$AppName    = 'Music2Listen'
$AppVersion = '4.2.0'
$Publisher  = 'Code4Food'
$Port       = 5000
$SourceRoot = Split-Path -Parent $PSScriptRoot
$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\$AppName"
if ($TargetDir) { $InstallDir = $TargetDir.TrimEnd('\') }
$UninstKey  = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$AppName"
$LogFile    = Join-Path $env:TEMP "$AppName-install.log"

try { Start-Transcript -Path $LogFile -Force | Out-Null } catch { }

function Write-Step([string]$text) { Write-Host ''; Write-Host "==> $text" -ForegroundColor Cyan }
function Write-Ok([string]$text)   { Write-Host "    [OK]  $text" -ForegroundColor Green }
function Write-Miss([string]$text) { Write-Host "    [--]  $text" -ForegroundColor Yellow }
function Write-Err([string]$text)  { Write-Host "    [!!]  $text" -ForegroundColor Red }

function Confirm-Step([string]$question) {
    if ($Yes) { return $true }
    while ($true) {
        $a = Read-Host "$question [Y/N]"
        if ($a -match '^(y|yes)$') { return $true }
        if ($a -match '^(n|no)$')  { return $false }
    }
}

function Exit-Installer([int]$code) {
    try { Stop-Transcript | Out-Null } catch { }
    if (-not $Yes) { Write-Host ''; Read-Host 'Press Enter to close' | Out-Null }
    exit $code
}

function Update-SessionPath {
    # Re-read PATH so newly installed tools are found in this window.
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user    = [Environment]::GetEnvironmentVariable('Path', 'User')
    $links   = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links'
    $env:Path = (@($machine, $user, $links) | Where-Object { $_ }) -join ';'
}

function Find-Python {
    # Returns the full path of a Python >= 3.10 with venv, or $null.
    $candidates = New-Object System.Collections.ArrayList
    if (Get-Command py -ErrorAction SilentlyContinue) { [void]$candidates.Add(@('py', '-3')) }
    foreach ($name in @('python', 'python3')) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        # Skip the Microsoft Store "python" alias, which only opens the Store
        if ($cmd -and $cmd.Source -and $cmd.Source -notlike '*\WindowsApps\*') { [void]$candidates.Add(@($cmd.Source)) }
    }
    $patterns = @("$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "$env:ProgramFiles\Python3*\python.exe")
    Get-ChildItem -Path $patterns -ErrorAction SilentlyContinue | Sort-Object FullName -Descending |
        ForEach-Object { [void]$candidates.Add(@($_.FullName)) }

    foreach ($c in $candidates) {
        $exe = $c[0]
        $extra = @()
        if ($c.Count -gt 1) { $extra = $c[1..($c.Count - 1)] }
        try {
            $out = & $exe @extra -c "import sys, venv; print(sys.version_info >= (3, 10)); print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $out -and $out[0] -eq 'True' -and (Test-Path $out[1])) { return $out[1] }
        } catch { }
    }
    return $null
}

function Test-Tool([string]$name) { return [bool](Get-Command $name -ErrorAction SilentlyContinue) }

function Install-WithWinget([string]$id, [string]$label) {
    Write-Host "    Installing $label ($id) with winget..."
    $wingetArgs = @('install', '--id', $id, '--exact', '--silent', '--scope', 'user',
                    '--accept-package-agreements', '--accept-source-agreements')
    & winget @wingetArgs
    if ($LASTEXITCODE -ne 0) {
        # Some packages don't support user scope: retry without it (may show a Windows permission prompt)
        Write-Host "    Retrying $label without --scope user..."
        $wingetArgs = @('install', '--id', $id, '--exact', '--silent',
                        '--accept-package-agreements', '--accept-source-agreements')
        & winget @wingetArgs
    }
    Update-SessionPath
}

# ---------------------------------------------------------------------------
if (-not $Yes) { Clear-Host }
Write-Host "  $AppName $AppVersion setup" -ForegroundColor White
Write-Host "  Installs to: $InstallDir"
Write-Host "  Log file:    $LogFile"

if (-not $RuntimeOnly -and -not $StopOnly -and -not (Test-Path (Join-Path $SourceRoot 'app.py'))) {
    Write-Err "app.py not found next to the installer folder ($SourceRoot). Unzip the whole package first."
    Exit-Installer 1
}

# ---------------------------------------------------------------------------
if (-not $StopOnly) {
Write-Step 'Checking required components'
Update-SessionPath
$python = Find-Python
$hasFfmpeg = Test-Tool 'ffmpeg'
$hasDeno = Test-Tool 'deno'
$hasWinget = Test-Tool 'winget'

if ($python) { Write-Ok "Python 3.10+   $python" } else { Write-Miss 'Python 3.10+   not found' }
if ($hasFfmpeg) { Write-Ok 'FFmpeg         found' } else { Write-Miss 'FFmpeg         not found' }
if ($hasDeno) { Write-Ok 'Deno           found' } else { Write-Miss 'Deno           not found' }

$missing = @()
if (-not $python)    { $missing += @{ Id = 'Python.Python.3.13'; Label = 'Python 3.13'; Url = 'https://www.python.org/downloads/' } }
if (-not $hasFfmpeg) { $missing += @{ Id = 'Gyan.FFmpeg';        Label = 'FFmpeg';      Url = 'https://www.gyan.dev/ffmpeg/builds/' } }
if (-not $hasDeno)   { $missing += @{ Id = 'DenoLand.Deno';      Label = 'Deno';        Url = 'https://deno.com/' } }

if ($missing.Count -gt 0 -and $SkipComponents) {
    if (-not $python) { Write-Err 'Python 3.10+ is required. Install it (https://www.python.org/downloads/) or allow Setup to install components.'; Exit-Installer 1 }
    Write-Miss 'Missing components were not installed (as chosen). The app will warn until they are installed.'
} elseif ($missing.Count -gt 0) {
    if (-not $hasWinget) {
        Write-Err 'winget (Windows Package Manager) is not available, so components cannot be installed automatically.'
        Write-Host '    Install "App Installer" from the Microsoft Store, or install these manually, then run Setup again:'
        foreach ($m in $missing) { Write-Host "      - $($m.Label): $($m.Url)" }
        if (Confirm-Step 'Open the download pages now?') { foreach ($m in $missing) { Start-Process $m.Url } }
        Exit-Installer 1
    }
    Write-Host ''
    Write-Host '    These will be downloaded from their official sources via winget:'
    foreach ($m in $missing) { Write-Host "      - $($m.Label)  [$($m.Id)]" }
    Write-Host '    Continuing means you accept each package''s license terms.'
    if (-not (Confirm-Step 'Install the missing components now?')) {
        Write-Err 'Setup needs these components. Nothing was changed.'
        Exit-Installer 1
    }
    Write-Step 'Installing components'
    foreach ($m in $missing) { Install-WithWinget $m.Id $m.Label }

    $python = Find-Python
    if (-not $python) { Write-Err 'Python is still not available. Install it from https://www.python.org/downloads/ and run Setup again.'; Exit-Installer 1 }
    Write-Ok "Python   $python"
    if (Test-Tool 'ffmpeg') { Write-Ok 'FFmpeg' } else { Write-Err 'FFmpeg not found yet - the app will warn until it is installed.' }
    if (Test-Tool 'deno')   { Write-Ok 'Deno' }   else { Write-Err 'Deno not found yet - some YouTube downloads may fail until it is installed.' }
}
}   # end: not StopOnly

# ---------------------------------------------------------------------------
if (-not $RuntimeOnly) {
Write-Step 'Looking for running copies of Music2Listen'
# 1) copies running from the install folder (upgrade)
Get-Process -Name python, pythonw -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path -like "$InstallDir\*" } |
    ForEach-Object { Write-Host "    Stopping installed copy (process $($_.Id))"; Stop-Process -Id $_.Id -Force }
# 2) any other Music2Listen (e.g. an old run.bat window) holding the app's port
$found = $false
$conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
foreach ($c in $conns) {
    $p = Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)" -ErrorAction SilentlyContinue
    if (-not $p) { continue }
    $found = $true
    if ($p.Name -match '^pythonw?\.exe$' -and $p.CommandLine -match 'app\.py') {
        Write-Miss "An older Music2Listen is running (process $($p.ProcessId))."
        if (Confirm-Step '    Stop it now so the new version can start?') {
            Stop-Process -Id $p.ProcessId -Force
            Write-Ok 'Stopped'
        }
    } else {
        Write-Miss "Port $Port is used by $($p.Name). Close that program before starting Music2Listen."
    }
}
if (-not $found) { Write-Ok 'None running' }
}   # end: not RuntimeOnly
if ($StopOnly) { Exit-Installer 0 }

# ---------------------------------------------------------------------------
if (-not $RuntimeOnly) {
Write-Step "Copying app files to $InstallDir"
try {
New-Item -ItemType Directory -Force -Path $InstallDir, (Join-Path $InstallDir 'static') -ErrorAction Stop | Out-Null
$files = @('app.py', 'desktop.py', 'config.py', 'settings.py', 'urls.py', 'jobs.py', 'media.py', 'updater.py', 'captions.py', 'id3lite.py', 'library.py', 'logbook.py', 'tracks.py',
           'requirements.txt', 'README.md', 'ARCHITECTURE.md')
foreach ($f in $files) { Copy-Item -Path (Join-Path $SourceRoot $f) -Destination $InstallDir -Force -ErrorAction Stop }
Copy-Item -Path (Join-Path $SourceRoot 'static\*') -Destination (Join-Path $InstallDir 'static') -Recurse -Force -ErrorAction Stop
Copy-Item -Path (Join-Path $PSScriptRoot 'music2listen.ico') -Destination $InstallDir -Force -ErrorAction Stop
Copy-Item -Path (Join-Path $PSScriptRoot 'uninstall.ps1') -Destination $InstallDir -Force -ErrorAction Stop
} catch {
    Write-Err "Copying files failed: $($_.Exception.Message)"
    Exit-Installer 1
}
Get-ChildItem -Path $InstallDir -Recurse -File | Unblock-File
Remove-Item -Path (Join-Path $InstallDir '__pycache__') -Recurse -Force -ErrorAction SilentlyContinue

# Keep settings from an earlier manual copy (e.g. Downloads\music2listen), never overwrite existing ones
$newSettings = Join-Path $InstallDir 'settings.json'
$oldSettings = Join-Path $SourceRoot 'settings.json'
if (-not (Test-Path $newSettings) -and (Test-Path $oldSettings)) {
    Copy-Item $oldSettings $newSettings
    Write-Ok 'Kept your existing settings'
}

$launcher = Join-Path $InstallDir 'Music2Listen.cmd'
@(
    '@echo off',
    'title Music2Listen (console mode) - close this window to stop the app',
    'cd /d "%~dp0"',
    '".venv\Scripts\python.exe" app.py',
    'if errorlevel 1 pause'
) | Set-Content -Path $launcher -Encoding ASCII
Write-Ok 'Files copied'

}   # end: not RuntimeOnly (copy)

# ---------------------------------------------------------------------------
Write-Step 'Setting up the Python environment (first time takes a minute)'
$venvPython = Join-Path $InstallDir '.venv\Scripts\python.exe'
if (Test-Path $venvPython) {
    $ok = $false
    try { & $venvPython -c "import sys" 2>$null; $ok = ($LASTEXITCODE -eq 0) } catch { }
    if (-not $ok) { Remove-Item (Join-Path $InstallDir '.venv') -Recurse -Force }
}
if (-not (Test-Path $venvPython)) {
    & $python -m venv (Join-Path $InstallDir '.venv')
    if ($LASTEXITCODE -ne 0) { Write-Err 'Could not create the virtual environment.'; Exit-Installer 1 }
}
& $venvPython -m pip install --disable-pip-version-check --upgrade -r (Join-Path $InstallDir 'requirements.txt')
if ($LASTEXITCODE -ne 0) { Write-Err 'Installing Python packages failed (check your internet connection).'; Exit-Installer 1 }
Write-Ok 'Flask and yt-dlp installed'

if ($RuntimeOnly) { Write-Ok 'Components and Python environment ready'; Exit-Installer 0 }

# ---------------------------------------------------------------------------
Write-Step 'Creating shortcuts'
$icon = Join-Path $InstallDir 'music2listen.ico'
$shell = New-Object -ComObject WScript.Shell
function New-Shortcut([string]$path, [string]$target, [string]$arguments, [int]$windowStyle, [string]$description) {
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = $target
    $lnk.Arguments = $arguments
    $lnk.WorkingDirectory = $InstallDir
    $lnk.IconLocation = "$icon,0"
    $lnk.WindowStyle = $windowStyle
    $lnk.Description = $description
    $lnk.Save()
}
$pythonw = Join-Path $InstallDir '.venv\Scripts\pythonw.exe'
$appArgs = '"' + (Join-Path $InstallDir 'app.py') + '" --window'
$startMenu = Join-Path ([Environment]::GetFolderPath('Programs')) $AppName
New-Item -ItemType Directory -Force -Path $startMenu | Out-Null
New-Shortcut (Join-Path $startMenu "$AppName.lnk") $pythonw $appArgs 1 'Play YouTube videos and playlists and save them as MP3 or MP4'
$psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$uninstallArgs = "-NoProfile -ExecutionPolicy Bypass -File `"$InstallDir\uninstall.ps1`""
New-Shortcut (Join-Path $startMenu "Uninstall $AppName.lnk") $psExe $uninstallArgs 1 "Remove $AppName"
if (-not $NoDesktopIcon) {
    New-Shortcut (Join-Path ([Environment]::GetFolderPath('Desktop')) "$AppName.lnk") $pythonw $appArgs 1 'Play YouTube videos and playlists and save them as MP3 or MP4'
}
Write-Ok 'Start Menu and Desktop shortcuts created'

# ---------------------------------------------------------------------------
Write-Step 'Registering in Settings > Apps'
New-Item -Path $UninstKey -Force | Out-Null
$sizeKb = [int]((Get-ChildItem $InstallDir -Recurse -File | Measure-Object Length -Sum).Sum / 1KB)
$props = @{
    DisplayName     = $AppName
    DisplayVersion  = $AppVersion
    Publisher       = $Publisher
    DisplayIcon     = $icon
    InstallLocation = $InstallDir
    UninstallString = "`"$psExe`" $uninstallArgs"
    InstallDate     = (Get-Date -Format 'yyyyMMdd')
}
foreach ($k in $props.Keys) { New-ItemProperty -Path $UninstKey -Name $k -Value $props[$k] -PropertyType String -Force | Out-Null }
foreach ($k in @('NoModify', 'NoRepair')) { New-ItemProperty -Path $UninstKey -Name $k -Value 1 -PropertyType DWord -Force | Out-Null }
New-ItemProperty -Path $UninstKey -Name 'EstimatedSize' -Value $sizeKb -PropertyType DWord -Force | Out-Null
Write-Ok 'Registered'

# ---------------------------------------------------------------------------
Write-Host ''
Write-Host "  $AppName is installed." -ForegroundColor Green
Write-Host '  Open it from the Start Menu or the Desktop icon. It opens in its own window;'
Write-Host '  closing the window stops Music2Listen (after any saving finishes).'
Write-Host '  Tip: right-click the Start Menu entry > Pin to taskbar.'
if (-not $NoLaunch -and (Confirm-Step 'Start Music2Listen now?')) {
    Start-Process -FilePath $pythonw -ArgumentList $appArgs -WorkingDirectory $InstallDir
}
Exit-Installer 0
