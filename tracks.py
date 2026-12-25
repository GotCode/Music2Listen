"""Media Tracks and chapters (4.2): read a pasted track list, find the saved MP3 of a video,
and cut it into one MP3 per track.

A cut track remembers where it came from in its link frame (WOAS): the video address plus
"&t=<start seconds>". That is how saved tracks/chapters are recognised later, without any
separate database.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import config
import id3lite
import library
import media
from urls import clean_text, parse_youtube_url, video_url

MAX_TRACKS = 300
MAX_TITLE = 150
MARKDOWN_LINK_RE = re.compile(r"\[([^\]\n]*)\]\(\s*(https?://[^\s)]+)\s*\)")
URL_RE = re.compile(r"https?://[^\s)\]]+")
TIME_RE = re.compile(r"(?<![\d:])(?:(\d{1,2}):)?(\d{1,3}):([0-5]\d)(?![\d:])")
TRACK_PREFIX_RE = re.compile(r"^(?:track|piste)\s*\d+\s*(?:[-–—:.)]+\s*|$)", re.IGNORECASE)
LEADING = " \t-–—|:.•*)]"
TRAILING = " \t-–—|:•*(["


# --------------------------------------------------------------------------
# Reading a pasted track list
# --------------------------------------------------------------------------
def _seconds(m: re.Match) -> int:
    hours, minutes, seconds = m.groups()
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)


def _title_from(segment: str) -> str:
    """The first line of `segment` that says something, without separators and "Track N -"."""
    for line in segment.splitlines():
        text = TRACK_PREFIX_RE.sub("", line.strip().lstrip(LEADING)).strip().rstrip(TRAILING)
        if text:
            return clean_text(text, "", MAX_TITLE)
    return ""


def _titles_before(text: str) -> list[str] | None:
    """For lists written "Name 03:28" (one per line); None if the text isn't written that way."""
    titles = []
    for line in text.splitlines():
        found = list(TIME_RE.finditer(line))
        if not found:
            continue
        before, after = line[:found[0].start()], line[found[0].end():]
        if len(found) != 1 or after.strip(" \t)]") or not _title_from(before.rstrip(" \t([")):
            return None
        titles.append(_title_from(re.sub(r"^\s*\d+[.)]\s+", "", before)))
    return titles if len(titles) > 1 else None


def parse(text: object) -> dict:
    """{"tracks": [{"start", "end", "title"}], "video_id": id from the pasted links or None}."""
    if not isinstance(text, str):
        return {"tracks": [], "video_id": None}
    video_id = None
    for url in URL_RE.findall(text):
        parsed = parse_youtube_url(url)
        if parsed and parsed["video_id"]:
            video_id = parsed["video_id"]
            break
    text = URL_RE.sub(" ", MARKDOWN_LINK_RE.sub(r" \1 ", text))

    times, last = [], -1
    for m in TIME_RE.finditer(text):
        if _seconds(m) > last:                  # a smaller time is part of a title ("3:15 AM")
            times.append(m)
            last = _seconds(m)
    times = times[:MAX_TRACKS]

    before = _titles_before(text)
    if before and len(before) == len(times):
        titles = before
    else:
        ends = [m.start() for m in times[1:]] + [len(text)]
        titles = [_title_from(text[m.end():end]) for m, end in zip(times, ends)]
    return {"tracks": normalize([{"start": _seconds(m), "title": t} for m, t in zip(times, titles)]),
            "video_id": video_id}


def normalize(items: object) -> list[dict]:
    """Validate a list of {"start", "title"}: sorted, one per start time, each ending where
    the next begins (the last one runs to the end: end=None)."""
    if not isinstance(items, list):
        return []
    by_start: dict[int, str] = {}
    for item in items[:MAX_TRACKS]:
        if not isinstance(item, dict):
            continue
        start = item.get("start", item.get("start_time"))
        if isinstance(start, bool) or not isinstance(start, (int, float)):
            continue
        if not 0 <= start <= config.MAX_DURATION_SEC:
            continue
        name = clean_text(item.get("title"), "", MAX_TITLE)
        by_start.setdefault(int(start), TRACK_PREFIX_RE.sub("", name))     # "Track 3 - Name" -> "Name"
    starts = sorted(by_start)
    return [{"start": s, "end": starts[i + 1] if i + 1 < len(starts) else None,
             "title": by_start[s] or f"Track {i + 1}"} for i, s in enumerate(starts)]


# --------------------------------------------------------------------------
# Songs on disk
# --------------------------------------------------------------------------
def track_url(video_id: str, start: int) -> str:
    return f"{video_url(video_id)}&t={start}s"


def _our_songs(folders):
    """(path, video_id, start or None, frames) for every MP3 Music2Listen saved."""
    for path in library._songs(folders)[:5000]:
        try:
            frames = id3lite.frame_map(path)
        except Exception:  # noqa: BLE001 - not an ID3v2 MP3
            continue
        if id3lite.text_of((frames.get("TENC") or [b""])[0]) != config.ENCODED_BY:
            continue
        url = id3lite.url_of((frames.get("WOAS") or [b""])[0])
        parsed = parse_youtube_url(url) if url else None
        if not parsed or not parsed["video_id"]:
            continue
        t = re.search(r"[?&]t=(\d+)s?", url)
        yield path, parsed["video_id"], int(t.group(1)) if t else None, frames


def frame_text(frames: dict, frame_id: str) -> str:
    return id3lite.text_of((frames.get(frame_id) or [b""])[0]).strip()


def find_source(folders, video_id: str) -> Path | None:
    """The newest saved MP3 of the whole video (not one of its cut tracks)."""
    found = [p for p, vid, start, _ in _our_songs(folders) if vid == video_id and start is None]
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def saved_tracks(folders, video_id: str) -> dict[int, list[tuple[Path, str]]]:
    """{start second: [(file, its title)]} for the tracks already cut from this video."""
    out: dict[int, list[tuple[Path, str]]] = {}
    for path, vid, start, frames in _our_songs(folders):
        if vid == video_id and start is not None:
            out.setdefault(start, []).append((path, frame_text(frames, "TIT2")))
    return out


# --------------------------------------------------------------------------
# Cutting
# --------------------------------------------------------------------------
def duration_of(path: Path) -> float | None:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path)],
                       capture_output=True, timeout=60)
    m = re.search(rb"Duration: (\d+):(\d\d):(\d\d(?:\.\d+)?)", r.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None


def extract_cover(src: Path, work_dir: Path) -> Path | None:
    jpg = work_dir / "cover.jpg"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(src),
                    "-an", "-frames:v", "1", "-c:v", "copy", str(jpg)],
                   capture_output=True, timeout=60)
    return jpg if jpg.is_file() and jpg.stat().st_size > 0 else None


def cut(src: Path, out: Path, start: int, end: int | None, tags: dict, cover: Path | None,
        video_id: str, is_cancelled=None) -> None:
    """Copy [start, end) of an MP3 into a new MP3 (no re-encoding, so no quality loss)."""
    args = ["-ss", str(start)]
    if end is not None:
        args += ["-t", str(end - start)]
    args += ["-i", str(src)]
    if cover:
        args += ["-i", str(cover)]
    args += ["-map", "0:a:0"]
    if cover:
        args += ["-map", "1:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic",
                 "-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"]
    args += ["-c:a", "copy", "-map_metadata", "-1", "-map_chapters", "-1",
             "-id3v2_version", "3", "-write_id3v1", "1"]
    args += media._metadata_args(tags) + [str(out)]
    media.run_ffmpeg(args, is_cancelled=is_cancelled)
    if not out.is_file():
        raise RuntimeError("Splitting failed")
    media.add_id3_extras(out, track_url(video_id, start), None)


def copy_cover(cover: Path | None, dest: Path) -> bool:
    if not cover or dest.exists():
        return False
    shutil.copyfile(cover, dest)
    return True
