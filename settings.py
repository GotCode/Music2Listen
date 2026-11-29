"""User settings, validated and stored in settings.json next to the app."""
from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path

import config

SETTINGS_FILE = Path(os.environ.get("M2L_SETTINGS",
                                    str(Path(__file__).resolve().parent / "settings.json")))
FORMATS = ("mp3", "mp4", "both")
# MP4 video quality = highest resolution to download (no re-encoding)
VIDEO_QUALITIES = (360, 480, 720, 1080)      # SD, Standard, High, HD
# Options that apply to the next song even while a playlist is being saved
LIVE_KEYS = ("format", "bitrate", "video_quality", "lyrics", "cover")
_lock = threading.Lock()


class SettingsError(ValueError):
    pass


def defaults() -> dict:
    return {
        "save_dir": str(config.DOWNLOAD_DIR),
        "format": "mp3",
        "bitrate": config.DEFAULT_BITRATE,
        "video_quality": 1080,
        "lyrics": True,
        "cover": True,
        "subfolder": True,
        "autosave": True,
    }


def validate_dir(raw: object) -> str:
    """Accept an absolute folder path; create it only if its parent exists; must be writable."""
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 1024 or "\x00" in raw:
        raise SettingsError("Enter a folder path.")
    p = Path(os.path.expandvars(os.path.expanduser(raw.strip().strip('"'))))
    if not p.is_absolute():
        raise SettingsError(r"Use a full path, e.g. C:\Users\you\Music")
    p = p.resolve()
    if not p.exists():
        if not p.parent.is_dir():
            raise SettingsError(f"Folder not found: {p}")
        try:
            p.mkdir()
        except OSError as exc:
            raise SettingsError(f"Can't create folder: {exc.strerror}") from exc
    if not p.is_dir():
        raise SettingsError(f"Not a folder: {p}")
    try:
        with tempfile.NamedTemporaryFile(dir=p, prefix=".m2l_write_test_"):
            pass
    except OSError as exc:
        raise SettingsError(f"Can't write to that folder: {exc.strerror}") from exc
    return str(p)


def _int_choice(value: object, allowed: tuple, label: str) -> int:
    try:
        v = int(value)
    except (TypeError, ValueError):
        v = None
    if v not in allowed:
        raise SettingsError(f"{label} must be one of {', '.join(map(str, allowed))}.")
    return v


def validate(data: dict, base: dict) -> dict:
    """Return base updated with the (validated) keys present in data."""
    if not isinstance(data, dict):
        raise SettingsError("Invalid settings.")
    out = dict(base)
    if "save_dir" in data:
        out["save_dir"] = validate_dir(data["save_dir"])
    if "format" in data:
        if data["format"] not in FORMATS:
            raise SettingsError("Format must be mp3, mp4 or both.")
        out["format"] = data["format"]
    if "bitrate" in data:
        out["bitrate"] = _int_choice(data["bitrate"], config.ALLOWED_BITRATES, "MP3 bitrate (kbps)")
    if "video_quality" in data:
        out["video_quality"] = _int_choice(data["video_quality"], VIDEO_QUALITIES, "Video quality")
    for key in ("lyrics", "cover", "subfolder", "autosave"):
        if key in data:
            if not isinstance(data[key], bool):
                raise SettingsError(f"{key} must be true or false.")
            out[key] = data[key]
    return out


def load() -> dict:
    """Saved settings; any invalid/missing value (e.g. a deleted folder) falls back to default."""
    current = defaults()
    try:
        stored = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return current
    if not isinstance(stored, dict):
        return current
    if "video_quality" not in stored and "video_bitrate" in stored:   # 3.6: kbps -> quality names
        kbps = stored.get("video_bitrate") or 0
        stored["video_quality"] = 480 if kbps and kbps <= 1000 else 720 if kbps and kbps <= 2500 else 1080
    for key in current:
        if key in stored:
            try:
                current = validate({key: stored[key]}, current)
            except SettingsError:
                pass
    return current


def save(changes: dict) -> dict:
    with _lock:
        new = validate(changes, load())
        tmp = SETTINGS_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(new, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_FILE)
        return new


def reset() -> dict:
    with _lock:
        try:
            SETTINGS_FILE.unlink()
        except FileNotFoundError:
            pass
        return defaults()


_picker_lock = threading.Lock()


def pick_folder(initial: str) -> str | None:
    """Open the operating system's folder picker (runs on this computer)."""
    if not _picker_lock.acquire(blocking=False):
        raise SettingsError("A folder picker is already open.")
    try:
        import tkinter
        from tkinter import filedialog
        root = tkinter.Tk()
        try:
            root.withdraw()
            root.attributes("-topmost", True)
            chosen = filedialog.askdirectory(parent=root, initialdir=initial,
                                             title="Choose where Music2Listen saves files")
        finally:
            root.destroy()
        return os.path.normpath(chosen) if chosen else None
    except Exception as exc:  # noqa: BLE001 - tkinter missing or no display
        raise SettingsError("Folder picker unavailable; type the path instead.") from exc
    finally:
        _picker_lock.release()
