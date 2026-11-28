@echo off
title Music2Listen Setup
rem Runs the installer script. Bypass applies to this one process only; system policy is unchanged.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer\install.ps1" %*
