"""Bring MP3s already saved by Music2Listen up to date:
- add missing cover art (looked up from the video link stored in the file), and
- clear the Comments field (no longer written since 3.4), and
- move lyrics into the real lyrics field (earlier versions used one players ignore), and
- replace the old fixed artist "Code4Food" (3.x default) with the song's channel name.

Only MP3s whose "Encoded by" tag says Music2Listen are touched. Version 1 files carry no
video link, so they can't be matched; save those songs again to get artwork.
"""
from __future__ import annotations

import re
import shutil
import threading
from pathlib import Path

import config
import id3lite
import media
from urls import parse_youtube_url

MAX_FILES_PER_RUN = 200
OLD_FIXED_ARTISTS = {"Code4Food"}      # artist written by 3.0-3.5 regardless of the song
_lock = threading.Lock()


def _songs(folders) -> list[Path]:
    files: list[Path] = []
    for folder in {Path(f) for f in folders if f}:
        if not folder.is_dir():
            continue
        files += sorted(folder.glob("*.mp3"))
        for sub in folder.iterdir():
            if sub.is_dir():
                files += sorted(sub.glob("*.mp3"))
    return files


def _cover_for(video_id: str) -> bytes | None:
    """Look up a video and download its picture as JPEG bytes."""
    from jobs import base_opts, make_work_dir
    from updater import ytdlp
    work = make_work_dir()
    try:
        with ytdlp.use() as yt_dlp:
            with yt_dlp.YoutubeDL(base_opts() | {"skip_download": True}) as ydl:
                info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
                jpg = media.fetch_cover(ydl, info, work)
                return jpg.read_bytes() if jpg else None
    except Exception as exc:  # noqa: BLE001
        print(f"cover lookup for {video_id} failed: {str(exc)[:150]}")
        return None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def fix_saved_songs(folders, save_jpg: bool = True) -> dict:
    """Returns counts: scanned, covered, cleared, no_cover, skipped."""
    result = {"scanned": 0, "covered": 0, "cleared": 0, "no_cover": 0, "skipped": 0}
    if not _lock.acquire(blocking=False):
        result["busy"] = True
        return result
    try:
        for path in _songs(folders)[:5000]:
            if result["covered"] + result["cleared"] + result["no_cover"] >= MAX_FILES_PER_RUN:
                break
            try:
                frames = id3lite.frame_map(path)
            except Exception:  # noqa: BLE001 - not an ID3v2 MP3
                continue
            if id3lite.text_of((frames.get("TENC") or [b""])[0]) != config.ENCODED_BY:
                continue                                # not made by Music2Listen
            result["scanned"] += 1
            has_comment = any(id3lite.is_comment_frame(fid, b) for fid, bodies in frames.items() for b in bodies)
            # lyrics that earlier versions stored in a field players ignore -> real lyrics field
            old_lyrics = [id3lite.txxx_value(b) for b in frames.get("TXXX", []) if id3lite.is_ffmpeg_lyrics("TXXX", b)]
            add = []
            # artist: old fixed name -> the channel (stored as Publisher by Music2Listen)
            channel = re.sub(r"\s+-\s+Topic$", "", id3lite.text_of((frames.get("TPUB") or [b""])[0]).strip())
            artist_fix = False
            if channel:
                for fid in ("TPE1", "TPE2"):
                    if id3lite.text_of((frames.get(fid) or [b""])[0]).strip() in OLD_FIXED_ARTISTS:
                        add.append((fid, id3lite.text_body(channel)))
                        artist_fix = True
            if old_lyrics and "USLT" not in frames and old_lyrics[0].strip():
                add.append(("USLT", id3lite.uslt_body(old_lyrics[0])))
            jpeg = None
            if "APIC" not in frames:
                url = id3lite.url_of((frames.get("WOAS") or [b""])[0])
                parsed = parse_youtube_url(url) if url else None
                if parsed and parsed.get("video_id"):
                    jpeg = _cover_for(parsed["video_id"])
                if jpeg:
                    add.append(("APIC", id3lite.apic_body(jpeg)))
                else:
                    result["no_cover"] += 1
            if not has_comment and not add and not old_lyrics and not artist_fix:
                continue
            try:
                id3lite.update_file(path, add=add,
                                    drop=lambda f, b: id3lite.is_comment_frame(f, b) or id3lite.is_ffmpeg_lyrics(f, b))
            except Exception as exc:  # noqa: BLE001 - e.g. file open in iTunes
                print(f"could not update {path.name}: {exc}")
                result["skipped"] += 1
                continue
            if has_comment:
                result["cleared"] += 1
            if old_lyrics:
                result["lyrics"] = result.get("lyrics", 0) + 1
            if artist_fix:
                result["artist"] = result.get("artist", 0) + 1
            if any(fid == "APIC" for fid, _ in add):
                result["covered"] += 1
                jpg_path = path.with_suffix(".jpg")
                if save_jpg and not jpg_path.exists():
                    jpg_path.write_bytes(jpeg)
        return result
    finally:
        _lock.release()
