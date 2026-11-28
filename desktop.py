"""Desktop-app behaviour for the installed Windows app.

- Opens Music2Listen in its own window (Edge/Chrome "app" window: no tabs or address bar,
  own taskbar button with the Music2Listen icon), falling back to the default browser.
- Runs without a console (pythonw); output goes to music2listen.log.
- Closes itself when no app window has been open for a while and nothing is being saved.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import config

APP_DATA = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / config.APP_NAME
LOG_FILE = Path(__file__).resolve().parent / "music2listen.log"
# Browsers throttle timers in minimized windows to ~1/min, so allow a generous gap.
IDLE_EXIT_SEC = 180
STARTUP_GRACE_SEC = 120


def redirect_output_if_windowless() -> None:
    """Under pythonw there is no console: send output to a small log file."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 1_000_000:
            LOG_FILE.unlink()
        log = open(LOG_FILE, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    except OSError:
        log = open(os.devnull, "w")  # noqa: SIM115
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


CREATE_NO_WINDOW = 0x08000000
_DETACHED_OR_NEW_CONSOLE = 0x00000008 | 0x00000010


def hide_child_consoles() -> None:
    """Windows: start every console program (FFmpeg, Deno, pip...) without a window.

    Without a console of its own (pythonw), Windows would otherwise pop up a black
    window for each FFmpeg/Deno run - including the ones yt-dlp starts internally.
    """
    if sys.platform != "win32" or getattr(subprocess.Popen, "_m2l_hidden", False):
        return
    original_init = subprocess.Popen.__init__

    def __init__(self, *args, **kwargs):
        flags = kwargs.get("creationflags") or 0
        if not flags & _DETACHED_OR_NEW_CONSOLE:
            kwargs["creationflags"] = flags | CREATE_NO_WINDOW
        original_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = __init__
    subprocess.Popen._m2l_hidden = True


# Files whose permissions are exactly SYSTEM + Administrators + OWNER RIGHTS are the
# pattern Python's 0o700 temp folders leave behind (made by Music2Listen up to v3.3).
# They are reset to inherit normal permissions from their folder (icacls /reset).
_REPAIR_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$exts = @('.mp3', '.mp4', '.jpg', '.txt', '.m4a', '.webm')
$n = 0
foreach ($d in ($env:M2L_REPAIR_DIRS -split '\|')) {
    if (-not $d -or -not (Test-Path -LiteralPath $d -PathType Container)) { continue }
    $files = @(Get-ChildItem -LiteralPath $d -File)
    foreach ($sub in @(Get-ChildItem -LiteralPath $d -Directory)) { $files += @(Get-ChildItem -LiteralPath $sub.FullName -File) }
    foreach ($f in $files) {
        if ($exts -notcontains $f.Extension.ToLower()) { continue }
        $sddl = (Get-Acl -LiteralPath $f.FullName).Sddl
        if (-not $sddl -or $sddl -notmatch 'D:(.*)$') { continue }
        $dacl = ($Matches[1] -split 'S:', 2)[0]
        $who = @([regex]::Matches($dacl, ';;;([^)]+)\)') | ForEach-Object { $_.Groups[1].Value } | Sort-Object -Unique)
        if (($who -join ',') -eq 'BA,OW,SY') {
            & icacls.exe $f.FullName /reset /Q | Out-Null
            if ($LASTEXITCODE -eq 0) { $n++ }
        }
    }
}
Write-Output $n
"""


def repair_permissions(folders) -> int:
    """Fix files that other apps (e.g. iTunes) can't open. Returns how many were fixed."""
    if sys.platform != "win32":
        return 0
    import base64
    folders = [str(f) for f in folders if f]
    if not folders:
        return 0
    env = dict(os.environ, M2L_REPAIR_DIRS="|".join(folders))
    encoded = base64.b64encode(_REPAIR_PS.encode("utf-16-le")).decode("ascii")
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-EncodedCommand", encoded],
                           env=env, capture_output=True, text=True, timeout=600)
        return int((r.stdout or "0").strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return 0


def message_box(text: str, title: str = config.APP_NAME) -> None:
    """Show a Windows message box (works without a console)."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)  # MB_ICONINFORMATION
            return
        except Exception:  # noqa: BLE001
            pass
    print(text)


def find_app_browser() -> str | None:
    if sys.platform != "win32":
        return None
    candidates = [
        r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
        r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
        r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
        r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
        r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
    ]
    for c in candidates:
        path = os.path.expandvars(c)
        if os.path.isfile(path):
            return path
    return None


def open_app_window(url: str) -> None:
    browser = find_app_browser()
    if browser:
        profile = APP_DATA / "window"
        profile.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen([browser, f"--app={url}", f"--user-data-dir={profile}",
                              "--window-size=1000,940", "--no-first-run",
                              "--no-default-browser-check", "--disable-features=Translate"],
                             close_fds=True)
            return
        except OSError:
            pass
    webbrowser.open(url)


class Lifecycle:
    """Tracks open windows (pings) and exits when idle."""

    def __init__(self, busy) -> None:
        self._busy = busy                  # callable: True while jobs are running
        self._started = time.time()
        self._last_ping = 0.0
        self._lock = threading.Lock()

    def ping(self) -> None:
        with self._lock:
            self._last_ping = time.time()

    def _should_exit(self) -> bool:
        if self._busy():
            return False
        now = time.time()
        with self._lock:
            last = self._last_ping
        if last == 0.0:
            return now - self._started > STARTUP_GRACE_SEC
        return now - last > IDLE_EXIT_SEC

    def start_watchdog(self) -> None:
        def loop() -> None:
            while True:
                time.sleep(15)
                if self._should_exit():
                    print("No Music2Listen window open and nothing to save - exiting.")
                    os._exit(0)
        threading.Thread(target=loop, daemon=True).start()
