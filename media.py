"""Cover image, caption download and MP3 encoding + tagging (FFmpeg)."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from datetime import date
from pathlib import Path

import config
from captions import pick_caption_track, vtt_to_text


def _read_limited(ydl, url: str, limit: int) -> bytes:
    with ydl.urlopen(url) as resp:
        data = resp.read(limit + 1)
    if len(data) > limit:
        raise ValueError("download too large")
    return data


def fetch_cover(ydl, info: dict, work_dir: Path) -> Path | None:
    """Download the video's thumbnail (its main image) and convert it to JPEG."""
    thumbs = [t for t in (info.get("thumbnails") or []) if t.get("url")]
    thumbs.sort(key=lambda t: ("maxresdefault" in t["url"],
                               t.get("preference") or 0, t.get("width") or 0), reverse=True)
    if not thumbs and info.get("thumbnail"):
        thumbs = [{"url": info["thumbnail"]}]
    for t in thumbs[:4]:
        try:
            raw = work_dir / "thumb.src"
            raw.write_bytes(_read_limited(ydl, t["url"], config.MAX_COVER_BYTES))
            jpg = work_dir / "cover.jpg"
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                            "-i", str(raw), "-frames:v", "1", "-q:v", "2", str(jpg)],
                           check=True, capture_output=True, timeout=60)
            if jpg.is_file() and jpg.stat().st_size > 0:
                return jpg
        except Exception:  # noqa: BLE001 - try the next size
            continue
    return None


def fetch_lyrics(ydl, info: dict) -> str | None:
    """Download the best caption track and return it as plain text."""
    track = pick_caption_track(info)
    if not track:
        return None
    vtt = _read_limited(ydl, track["url"], config.MAX_CAPTION_BYTES).decode("utf-8", "replace")
    text = vtt_to_text(vtt)
    return text or None


class FFmpegCancelled(RuntimeError):
    pass


def run_ffmpeg(args: list[str], duration: float | None = None, on_progress=None,
               is_cancelled=None, timeout: int = config.FFMPEG_TIMEOUT_SEC) -> None:
    """Run FFmpeg (argument list, no shell), reporting % done and honouring Cancel."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
           "-progress", "pipe:1", "-nostats", *args]
    deadline = time.time() + timeout
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True)
        try:
            for line in proc.stdout:
                if is_cancelled and is_cancelled():
                    raise FFmpegCancelled("cancelled")
                if time.time() > deadline:
                    raise RuntimeError("FFmpeg timed out")
                if on_progress and duration and line.startswith(("out_time_us=", "out_time_ms=")):
                    try:
                        secs = int(line.split("=", 1)[1]) / 1_000_000
                        on_progress(max(0.0, min(99.0, round(secs * 100 / duration, 1))))
                    except ValueError:
                        pass
            proc.wait(timeout=60)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        if proc.returncode != 0:
            err.seek(0)
            raise RuntimeError("FFmpeg failed: " + err.read().decode("utf-8", "replace").strip()[-300:])


def _metadata_args(tags: dict) -> list[str]:
    out: list[str] = []
    for key, value in tags.items():
        if value:
            out += ["-metadata", f"{key}={value}"]
    return out


def encode_mp3(src: Path, out: Path, bitrate: int, tags: dict, cover: Path | None,
               duration=None, on_progress=None, is_cancelled=None) -> None:
    """Audio of `src` (audio or video file) -> MP3 CBR, ID3v2.3 tags, embedded cover."""
    args = ["-i", str(src)]
    if cover:
        args += ["-i", str(cover)]
    args += ["-map", "0:a:0"]
    if cover:
        args += ["-map", "1:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic",
                 "-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"]
    args += ["-c:a", "libmp3lame", "-b:a", f"{bitrate}k",
             "-map_metadata", "-1", "-id3v2_version", "3", "-write_id3v1", "1"]
    args += _metadata_args(tags) + [str(out)]
    run_ffmpeg(args, duration, on_progress, is_cancelled)
    if not out.is_file():
        raise RuntimeError("MP3 encoding failed")


def make_mp4(src: Path, out: Path, tags: dict, video_kbps: int, audio_kbps: int,
             duration=None, on_progress=None, is_cancelled=None) -> None:
    """MP4 with tags. video_kbps=0 keeps the original streams (fast remux);
    otherwise re-encodes to H.264 at that bitrate + AAC at audio_kbps."""
    args = ["-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1"]
    if video_kbps:
        args += ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                 "-b:v", f"{video_kbps}k", "-maxrate", f"{int(video_kbps * 1.5)}k",
                 "-bufsize", f"{video_kbps * 2}k",
                 "-c:a", "aac", "-b:a", f"{audio_kbps}k"]
    else:
        args += ["-c", "copy"]
    mp4_tags = {k: v for k, v in tags.items() if k not in ("publisher", "encoded_by")}
    args += _metadata_args(mp4_tags) + ["-movflags", "+faststart", str(out)]
    run_ffmpeg(args, duration, on_progress, is_cancelled,
               timeout=config.VIDEO_ENCODE_TIMEOUT_SEC if video_kbps else config.FFMPEG_TIMEOUT_SEC)
    if not out.is_file():
        raise RuntimeError("MP4 creation failed")


def add_extra_frames(path: Path, comment: str, source_url: str) -> None:
    """Optional: Windows 'Comments' (COMM) and source URL (WOAS) via mutagen, if installed."""
    try:
        from mutagen.id3 import COMM, ID3, WOAS
        tags = ID3(str(path))
        tags.add(COMM(encoding=1, lang="eng", desc="", text=[comment]))
        tags.add(WOAS(url=source_url))
        tags.save(str(path), v2_version=3)
    except Exception:  # noqa: BLE001 - nice-to-have only
        pass


def build_tags(*, title: str, author: str, album: str, channel: str, source_url: str,
               lyrics: str | None, track: str | None) -> dict:
    """Values shown in Windows File Explorer > Properties > Details."""
    return {
        "title": title,                       # Title
        "artist": author,                     # Contributing artists
        "album_artist": author,               # Album artist
        "album": album,                       # Album
        "date": date.today().isoformat(),     # Year (today)
        "track": track,                       # #
        "publisher": channel,                 # Publisher (YouTube channel)
        "encoded_by": config.ENCODED_BY,      # Encoded by
        "comment": f"Source: {source_url}",
        "lyrics": (lyrics or "")[:20000],     # embedded lyrics (USLT)
    }


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None
