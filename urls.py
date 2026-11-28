"""Input validation: YouTube URL parsing and safe file/text names."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ALLOWED_YT_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtu.be", "www.youtube-nocookie.com", "youtube-nocookie.com",
}
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
LIST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL",
                    *(f"COM{i}" for i in range(1, 10)),
                    *(f"LPT{i}" for i in range(1, 10))}
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def parse_youtube_url(raw: object) -> dict | None:
    """Return {"video_id": str|None, "list_id": str|None} or None if invalid.

    Only known YouTube hosts are accepted. IDs are checked against strict
    patterns, so nothing else from the URL is ever passed on.
    """
    if not isinstance(raw, str):
        return None
    raw = raw.strip()
    if not raw or len(raw) > 2048:
        return None
    if not re.match(r"^https?://", raw, re.IGNORECASE):
        raw = "https://" + raw
    p = urlparse(raw)
    if p.scheme.lower() not in ("http", "https"):
        return None
    host = (p.hostname or "").lower()
    if host not in ALLOWED_YT_HOSTS:
        return None

    q = parse_qs(p.query)
    vid = None
    if host == "youtu.be":
        vid = p.path.lstrip("/").split("/")[0]
    elif p.path == "/watch":
        vid = q.get("v", [None])[0]
    else:
        m = re.match(r"^/(?:embed|shorts|live|v)/([^/?#]+)", p.path)
        if m:
            vid = m.group(1)
    vid = vid if vid and VIDEO_ID_RE.match(vid) else None

    lid = q.get("list", [None])[0]
    lid = lid if lid and LIST_ID_RE.match(lid) and is_saveable_playlist(lid) else None

    if not vid and not lid:
        return None
    return {"video_id": vid, "list_id": lid}


def is_saveable_playlist(list_id: str) -> bool:
    """Exclude endless auto-mixes (RD…) and private lists (Watch later, Liked)."""
    return not (list_id.startswith("RD") or list_id in ("WL", "LL", "LM"))


def video_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def playlist_url(list_id: str) -> str:
    return f"https://www.youtube.com/playlist?list={list_id}"


def sanitize_filename(title: str | None, max_len: int = 150) -> str:
    """Make a title safe as a file/folder name on Windows, macOS and Linux."""
    name = unicodedata.normalize("NFC", title or "")
    name = re.sub(r'[<>:"/\\|?*]', "", CONTROL_RE.sub("", name))
    name = re.sub(r"\s+", " ", name).strip(" .")
    if len(name) > max_len:
        name = name[:max_len].rstrip(" .")
    if not name or name.split(".")[0].upper() in WINDOWS_RESERVED:
        name = "audio"
    return name


def clean_text(value: object, default: str, max_len: int = 100) -> str:
    """Plain single-line text for tags (author etc.)."""
    if not isinstance(value, str):
        return default
    value = re.sub(r"\s+", " ", CONTROL_RE.sub(" ", value)).strip()[:max_len]
    return value or default


def unique_stem(directory: Path, stem: str) -> str:
    """Pick a stem so that <stem>.mp3/.mp4/.jpg and <stem>-lyric.txt are all new."""
    def taken(s: str) -> bool:
        return any((directory / f"{s}{suffix}").exists() for suffix in (".mp3", ".mp4", ".jpg", "-lyric.txt"))
    candidate, n = stem, 1
    while taken(candidate):
        candidate = f"{stem} ({n})"
        n += 1
    return candidate
