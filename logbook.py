"""Diagnostic log for Music2Listen (4.1).

Every operation error - failed lookups, failed saves, server errors, yt-dlp update
failures and errors reported by the page (e.g. the YouTube player) - is appended with a
timestamp to Music2Listen.log in the app folder (the installed app's console output
goes to the same file). If that folder can't be written, %LOCALAPPDATA%\\Music2Listen is used.
"""
from __future__ import annotations

import os
import re
import threading
import time
import traceback
from pathlib import Path

import config

LOG_NAME = "Music2Listen.log"
MAX_BYTES = 1_000_000          # trimmed at start-up so the file never grows without limit
_FALLBACK_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / config.APP_NAME
_lock = threading.Lock()


def _pick_file() -> Path:
    for folder in (Path(__file__).resolve().parent, _FALLBACK_DIR):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / LOG_NAME
            with open(path, "a", encoding="utf-8"):
                pass
            return path
        except OSError:
            continue
    return Path(os.devnull)


LOG_FILE = _pick_file()


def trim() -> None:
    """Start a fresh file once it passes MAX_BYTES (called once at start-up)."""
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > MAX_BYTES:
            LOG_FILE.write_text("", encoding="utf-8")
    except OSError:
        pass


def _clean(text: object, limit: int = 2000) -> str:
    s = re.sub(r"\x1b\[[0-9;]*m", "", str(text))      # ANSI colours from yt-dlp
    s = s.replace("\r", " ").strip()
    return (s[:limit] + "…") if len(s) > limit else s


def write(level: str, where: str, message: object, exc: BaseException | None = None) -> None:
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    lines = [f"{stamp} {level} [{_clean(where, 60)}] {_clean(message).replace(chr(10), ' | ')}"]
    if exc is not None:
        tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        lines += ["    " + ln for ln in _clean(tb, 8000).splitlines()]
    try:
        with _lock, open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    except OSError:
        pass


def error(where: str, message: object, exc: BaseException | None = None) -> None:
    write("ERROR", where, message, exc)


def info(where: str, message: object) -> None:
    write("INFO", where, message)
