"""Pick the best caption track for a video and turn WebVTT into plain lyric text."""
from __future__ import annotations

import html
import re

TAG_RE = re.compile(r"<[^>]+>")
NOISE_RE = re.compile(r"^[\[(][^\])]*[\])]$")   # "[Music]", "(Applause)"


def pick_caption_track(info: dict) -> dict | None:
    """Prefer creator-made captions, then auto-captions in the original language.

    Returns {"lang", "url", "auto"} or None.
    """
    prefs = [p for p in (info.get("language"), "en") if p]

    def first_vtt(tracks: dict, keys: list[str]):
        for key in keys:
            for fmt in tracks.get(key) or []:
                if fmt.get("ext") == "vtt" and fmt.get("url"):
                    return key, fmt["url"]
        return None

    manual = {k: v for k, v in (info.get("subtitles") or {}).items() if k != "live_chat"}
    if manual:
        keys = [k for p in prefs for k in manual if k == p or k.startswith(p + "-")]
        found = first_vtt(manual, keys + list(manual))
        if found:
            return {"lang": found[0], "url": found[1], "auto": False}

    auto = info.get("automatic_captions") or {}
    if auto:
        keys = [k for k in auto if k.endswith("-orig")]
        keys += [k for p in prefs for k in auto if k == p]
        found = first_vtt(auto, keys)   # never fall back to a random machine translation
        if found:
            return {"lang": found[0], "url": found[1], "auto": True}
    return None


def vtt_to_text(vtt: str) -> str:
    """Strip timing/markup and collapse the rolling duplicates of auto-captions."""
    out: list[str] = []
    recent: list[str] = []
    for raw in vtt.splitlines():
        s = raw.strip()
        if (not s or "-->" in s or s.isdigit()
                or s.startswith(("WEBVTT", "Kind:", "Language:", "NOTE", "STYLE", "REGION"))):
            continue
        s = html.unescape(TAG_RE.sub("", s)).replace("​", "").strip()
        s = re.sub(r"\s+", " ", s)
        if not s or NOISE_RE.match(s) or s in recent:
            continue
        out.append(s)
        recent = (recent + [s])[-3:]
    return "\n".join(out).strip()
