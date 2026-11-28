"""Owns the yt-dlp module and can upgrade + hot-reload it without restarting the app.

Readers (lookups, downloads) hold a shared lock while using yt-dlp; an update
waits for them to finish, runs
    <this python> -m pip install -U "yt-dlp[default]"
then re-imports yt-dlp so the next attempt uses the new version.
"""
from __future__ import annotations

import importlib
import subprocess
import sys
import threading
import time
from contextlib import contextmanager

import config


def _import_ytdlp():
    try:
        return importlib.import_module("yt_dlp")
    except ImportError:
        return None


class YtDlpManager:
    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._readers = 0
        self._writer = False
        self._last_update = 0.0
        self.module = _import_ytdlp()
        self.last_result: dict | None = None

    @property
    def version(self) -> str | None:
        return getattr(getattr(self.module, "version", None), "__version__", None)

    @contextmanager
    def use(self):
        """Shared access to the yt-dlp module (blocks while an update runs)."""
        with self._cond:
            while self._writer:
                self._cond.wait()
            self._readers += 1
            module = self.module
        try:
            if module is None:
                raise RuntimeError("yt-dlp is not installed. Run: pip install -r requirements.txt")
            yield module
        finally:
            with self._cond:
                self._readers -= 1
                self._cond.notify_all()

    def update(self, cooldown: float = config.UPDATE_COOLDOWN_SEC) -> dict:
        """Upgrade yt-dlp. Must NOT be called while inside use()."""
        with self._cond:
            if self._writer:                      # someone else is updating: wait for it
                while self._writer:
                    self._cond.wait()
                return self.last_result or {"ok": False, "message": "Update finished elsewhere"}
            if time.time() - self._last_update < cooldown:
                return {"ok": False, "skipped": True, "message": "yt-dlp was updated recently"}
            self._writer = True
            deadline = time.time() + 15 * 60
            while self._readers and time.time() < deadline:
                self._cond.wait(timeout=5)
            if self._readers:
                self._writer = False
                self._cond.notify_all()
                return {"ok": False, "message": "Busy; update postponed"}
        try:
            old = self.version
            cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
                   "-U", "yt-dlp[default]"]
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=config.UPDATE_TIMEOUT_SEC)
            if proc.returncode != 0:
                tail = (proc.stderr or proc.stdout or "").strip()[-300:]
                result = {"ok": False, "message": f"pip failed: {tail}"}
            else:
                for name in [m for m in sys.modules
                             if m == "yt_dlp" or m.startswith(("yt_dlp.", "yt_dlp_ejs"))]:
                    del sys.modules[name]
                importlib.invalidate_caches()
                self.module = _import_ytdlp()
                result = {"ok": self.module is not None, "old_version": old,
                          "new_version": self.version,
                          "message": f"yt-dlp updated {old} -> {self.version}"}
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "message": f"Update failed: {exc}"}
        with self._cond:
            self._last_update = time.time()
            self.last_result = result
            self._writer = False
            self._cond.notify_all()
        return result


ytdlp = YtDlpManager()
