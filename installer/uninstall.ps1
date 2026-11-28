# Music2Listen uninstaller. Removes the app, its shortcuts and its Settings > Apps entry.
# Your saved music/videos and the shared tools (Python, FFmpeg, Deno) are NOT removed.
#Requires -Version 5.1
[CmdletBinding()]
param([switch]$Yes)

$ErrorActionPreference = 'Continue'
$AppName    = 'Music2Listen'
$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\$AppName"
$UninstKey  = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$AppName"

Write-Host "  Uninstall $AppName" -ForegroundColor White
Write-Host "  This removes: $InstallDir, its shortcuts and its Apps entry."
Write-Host '  Your downloaded MP3/MP4 files stay where they are.'
if (-not $Yes) {
    $a = Read-Host 'Continue? [Y/N]'
    if ($a -notmatch '^(y|yes)$') { Write-Host 'Cancelled.'; exit 0 }
}

# Safety: only ever delete the expected per-user folder
$expected = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA "Programs\$AppName"))
if ([IO.Path]::GetFullPath($InstallDir) -ne $expected) { Write-Host 'Unexpected install path; aborting.'; exit 1 }

Get-Process -Name python, pythonw -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path -like "$InstallDir\*" } |
    ForEach-Object { Stop-Process -Id $_.Id -Force }
Start-Sleep -Milliseconds 500

Remove-Item -Path (Join-Path ([Environment]::GetFolderPath('Programs')) $AppName) -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -Path (Join-Path ([Environment]::GetFolderPath('Desktop')) "$AppName.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item -Path $UninstKey -Recurse -Force -ErrorAction SilentlyContinue

Set-Location $env:TEMP
Remove-Item -Path $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -Path (Join-Path $env:LOCALAPPDATA $AppName) -Recurse -Force -ErrorAction SilentlyContinue   # app window data
if (Test-Path $InstallDir) {
    Write-Host "  Some files are in use; delete $InstallDir manually after closing Music2Listen." -ForegroundColor Yellow
} else {
    Write-Host "  $AppName was removed." -ForegroundColor Green
}
Write-Host ''
Write-Host '  Shared tools were left installed. To remove them too (only if nothing else uses them):'
Write-Host '    winget uninstall Gyan.FFmpeg ; winget uninstall DenoLand.Deno ; winget uninstall Python.Python.3.13'
if (-not $Yes) { Read-Host 'Press Enter to close' | Out-Null }
