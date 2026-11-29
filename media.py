"""Cover image, caption download and MP3 encoding + tagging (FFmpeg)."""
from __future__ import annotations

import re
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


def cover_candidates(info: dict) -> list[str]:
    """Every picture URL worth trying, best first, ending with YouTube's standard sizes
    (hqdefault exists for virtually every video)."""
    thumbs = [t for t in (info.get("thumbnails") or []) if t.get("url")]
    thumbs.sort(key=lambda t: (t.get("preference") if t.get("preference") is not None else -1000,
                               t.get("width") or 0, t.get("height") or 0), reverse=True)
    urls = [info["thumbnail"]] if info.get("thumbnail") else []
    urls += [t["url"] for t in thumbs]
    vid = info.get("id")
    if vid:
        urls += [f"https://i.ytimg.com/vi/{vid}/{name}.jpg"
                 for name in ("maxresdefault", "sddefault", "hqdefault", "mqdefault")]
    seen, ordered = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u)
            ordered.append(u)
    return ordered


def fetch_cover(ydl, info: dict, work_dir: Path) -> Path | None:
    """Download the video's picture (thumbnail) and convert it to JPEG.

    Tries the candidates in order until one works: the largest sizes often don't exist
    for a video (HTTP 404), so stopping early would leave songs without cover art.
    """
    for n, url in enumerate(cover_candidates(info)[:20]):
        try:
            raw = work_dir / f"thumb{n}.src"
            raw.write_bytes(_read_limited(ydl, url, config.MAX_COVER_BYTES))
            jpg = work_dir / "cover.jpg"
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                            "-i", str(raw), "-frames:v", "1", "-q:v", "2", str(jpg)],
                           check=True, capture_output=True, timeout=60)
            if jpg.is_file() and jpg.stat().st_size > 0:
                return jpg
        except Exception as exc:  # noqa: BLE001 - try the next one
            print(f"cover: {url} failed: {str(exc)[:120]}")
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
             duration=None, on_progress=None, is_cancelled=None, cover: Path | None = None) -> None:
    """MP4 with tags and cover art. video_kbps=0 keeps the original streams (fast remux);
    otherwise re-encodes to H.264 at that bitrate + AAC at audio_kbps."""
    args = ["-i", str(src)]
    if cover:
        args += ["-i", str(cover)]
    args += ["-map", "0:v:0", "-map", "0:a:0?"]
    if cover:
        args += ["-map", "1:v:0"]
    args += ["-map_metadata", "-1"]
    if video_kbps:
        args += ["-c:v:0", "libx264", "-preset", "veryfast", "-pix_fmt:v:0", "yuv420p",
                 "-b:v:0", f"{video_kbps}k", "-maxrate:v:0", f"{int(video_kbps * 1.5)}k",
                 "-bufsize:v:0", f"{video_kbps * 2}k",
                 "-c:a", "aac", "-b:a", f"{audio_kbps}k"]
    else:
        args += ["-c:v:0", "copy", "-c:a", "copy"]
    if cover:                                   # cover picture = MP4 artwork (covr)
        args += ["-c:v:1", "copy", "-disposition:v:1", "attached_pic"]
    mp4_tags = {k: v for k, v in tags.items() if k not in ("publisher", "encoded_by")}
    args += _metadata_args(mp4_tags) + ["-movflags", "+faststart", str(out)]
    try:
        run_ffmpeg(args, duration, on_progress, is_cancelled,
                   timeout=config.VIDEO_ENCODE_TIMEOUT_SEC if video_kbps else config.FFMPEG_TIMEOUT_SEC)
    except FFmpegCancelled:
        raise
    except RuntimeError:
        if not cover:
            raise
        # an unusual source that can't carry a cover: make the MP4 without it
        make_mp4(src, out, tags, video_kbps, audio_kbps, duration, on_progress, is_cancelled, cover=None)
        return
    if not out.is_file():
        raise RuntimeError("MP4 creation failed")


def add_id3_extras(path: Path, source_url: str, lyrics: str | None) -> None:
    """Frames FFmpeg can't write properly: real lyrics (USLT) and the video link (WOAS,
    used later to add missing cover art)."""
    try:
        import id3lite
        add = [("WOAS", id3lite.woas_body(source_url))]
        if lyrics:
            add.append(("USLT", id3lite.uslt_body(lyrics[:20000])))
        id3lite.update_file(path, add=add, drop=id3lite.is_ffmpeg_lyrics)
    except Exception as exc:  # noqa: BLE001 - nice-to-have only
        print(f"extra tags skipped: {exc}")


def artist_of(info: dict) -> str:
    """The video's artist (YouTube Music metadata) if it has one, otherwise the channel name."""
    for key in ("artists", "creators"):
        names = [n for n in (info.get(key) or []) if isinstance(n, str) and n.strip()]
        if names:
            return ", ".join(dict.fromkeys(n.strip() for n in names))
    for key in ("artist", "creator"):
        if isinstance(info.get(key), str) and info[key].strip():
            return info[key].strip()
    return channel_of(info)


def channel_of(info: dict) -> str:
    name = (info.get("channel") or info.get("uploader") or "").strip()
    return re.sub(r"\s+-\s+Topic$", "", name)          # "Artist - Topic" auto channels


def build_tags(*, title: str, artist: str, album: str, channel: str, track: str | None) -> dict:
    """Values shown in Windows File Explorer > Properties > Details."""
    return {
        "title": title,                       # Title
        "artist": artist,                     # Contributing artists
        "album_artist": artist,               # Album artist
        "album": album,                       # Album
        "date": date.today().isoformat(),     # Year (today)
        "track": track,                       # #
        "publisher": channel,                 # Publisher (YouTube channel)
        "encoded_by": config.ENCODED_BY,      # Encoded by
    }


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None
