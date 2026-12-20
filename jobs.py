"""Background save jobs: single video or whole playlist, with retry + self-update."""
from __future__ import annotations

import re
import shutil
from contextlib import ExitStack
import tempfile
import threading
import time
import uuid
from pathlib import Path

import config
import logbook
import media
import settings
from updater import ytdlp
from urls import playlist_url, sanitize_filename, unique_stem, video_url, VIDEO_ID_RE

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
# Errors that a yt-dlp update can't fix -> don't retry, don't update
PERMANENT_ERRORS = (
    "private video", "video unavailable", "has been removed", "members-only",
    "join this channel", "confirm your age", "age-restricted", "copyright",
    "not available in your country", "live streams", "premiere", "longer than",
    "account associated", "terminated", "does not exist",
    "ffmpeg", "encoding failed", "creation failed", "no space left", "permission denied",
)


class Cancelled(Exception):
    pass


# yt-dlp's message when the chosen quality/format isn't offered for a video
FORMAT_MISSING = ("requested format is not available", "requested format not available")


def format_missing(exc: BaseException) -> bool:
    low = str(exc).lower()
    return any(k in low for k in FORMAT_MISSING)


def make_work_dir() -> Path:
    """Private temp folder WITHOUT owner-only permissions.

    tempfile.mkdtemp() uses mode 0o700; since Python 3.13 that gives the folder (and every
    file created in it) a Windows ACL that only the owner account can pass. Files moved out
    keep it, so apps like iTunes get "no permission". os.mkdir's default mode keeps the
    normal, inherited permissions.
    """
    base = Path(tempfile.gettempdir()) / "Music2Listen"
    base.mkdir(exist_ok=True)
    work = base / uuid.uuid4().hex
    work.mkdir()
    return work


def place_file(src: Path, dest: Path) -> None:
    """Write a NEW file in the destination (it inherits the folder's permissions), then
    remove the temp copy. A rename/move would carry the temp folder's permissions along."""
    shutil.copyfile(src, dest)
    try:
        src.unlink()
    except OSError:
        pass


def friendly_error(exc: BaseException) -> str:
    msg = ANSI_RE.sub("", str(exc)).replace("ERROR: ", "").strip()
    msg = re.sub(r"^\[[^\]]+\] [A-Za-z0-9_-]+: ", "", msg)
    return (msg[:300] + "…") if len(msg) > 300 else (msg or "Unexpected error")


def is_permanent(msg: str) -> bool:
    low = msg.lower()
    return any(k in low for k in PERMANENT_ERRORS)


def base_opts() -> dict:
    return {"noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True,
            "socket_timeout": 30, "retries": 3}


def check_downloadable(info: dict) -> None:
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        raise ValueError("Live streams and premieres can't be saved until they end.")
    if (info.get("duration") or 0) > config.MAX_DURATION_SEC:
        raise ValueError(f"Video is longer than the {config.MAX_DURATION_SEC // 60}-minute limit.")


def with_self_healing(fn, on_note=lambda m: None, is_cancelled=lambda: False):
    """Run fn(); retry once; if YouTube keeps failing, update yt-dlp and retry once more."""
    attempt, updated = 0, False
    while True:
        attempt += 1
        try:
            return fn()
        except Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            if is_cancelled():
                raise Cancelled() from exc
            msg = friendly_error(exc)
            if is_permanent(msg):
                raise
            if attempt < config.ATTEMPTS_BEFORE_UPDATE:
                time.sleep(2)
                continue
            if not updated:
                updated = True
                on_note(f'YouTube failed {attempt} times — running pip install -U "yt-dlp[default]"…')
                res = ytdlp.update()
                on_note(res["message"])
                if res.get("ok"):
                    continue
                logbook.error("yt-dlp update", res.get("message"))
            raise


# --------------------------------------------------------------------------
class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._save_lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(config.MAX_CONCURRENT_JOBS)

    # ---- state helpers ----
    def _set(self, jid: str, **fields) -> None:
        with self._lock:
            if jid in self._jobs:
                self._jobs[jid].update(fields, updated=time.time())

    def _note(self, jid: str, msg: str) -> None:
        with self._lock:
            if jid in self._jobs:
                self._jobs[jid]["notes"].append(msg)

    def _item(self, jid: str, idx: int, **fields) -> None:
        with self._lock:
            if jid in self._jobs:
                self._jobs[jid]["items"][idx].update(fields)

    def _cancelled(self, jid: str) -> bool:
        with self._lock:
            return bool(self._jobs.get(jid, {}).get("cancel"))

    def get(self, jid: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(jid)
            if not job:
                return None
            snap = {k: v for k, v in job.items() if k not in ("updated", "cancel", "options")}
            snap["items"] = [dict(i) for i in job["items"]]
            snap["notes"] = list(job["notes"])
            return snap

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for v in self._jobs.values() if v["status"] in ("queued", "running"))

    def cancel(self, jid: str) -> bool:
        with self._lock:
            if jid not in self._jobs:
                return False
            self._jobs[jid]["cancel"] = True
            return True

    def purge(self) -> None:
        cutoff = time.time() - config.JOB_TTL_SEC
        with self._lock:
            for jid in [j for j, v in self._jobs.items()
                        if v["status"] in ("done", "error", "cancelled") and v["updated"] < cutoff]:
                del self._jobs[jid]

    def start(self, target: dict, options: dict) -> str:
        self.purge()
        jid = uuid.uuid4().hex
        with self._lock:
            self._jobs[jid] = {"status": "queued", "mode": target["mode"], "title": None,
                               "total": 0, "index": 0, "phase": None, "progress": 0,
                               "items": [], "notes": [], "out_dir": None,
                               "saved": 0, "failed": 0, "cancel": False,
                               "options": options, "updated": time.time()}
        threading.Thread(target=self._run, args=(jid, target, options), daemon=True).start()
        return jid

    # ---- worker ----
    def _run(self, jid: str, target: dict, opts: dict) -> None:
        with self._slots:
            try:
                self._set(jid, status="running", phase="preparing")
                note = lambda m: self._note(jid, m)  # noqa: E731
                cancelled = lambda: self._cancelled(jid)  # noqa: E731

                if target["mode"] == "playlist":
                    pl = with_self_healing(lambda: self._resolve_playlist(target["list_id"]),
                                           note, cancelled)
                    entries, album = pl["entries"], pl["title"]
                    out_dir = Path(opts["save_dir"])
                    if opts["subfolder"]:
                        out_dir = out_dir / sanitize_filename(album, 100)
                    if pl["truncated"]:
                        note(f"Playlist has more than {config.MAX_PLAYLIST_ITEMS} videos; "
                             f"saving the first {config.MAX_PLAYLIST_ITEMS}.")
                else:
                    entries, album, out_dir = [{"id": target["video_id"], "title": None}], None, Path(opts["save_dir"])

                total = len(entries)
                with self._lock:
                    self._jobs[jid].update(title=album, total=total, out_dir=str(out_dir),
                                           items=[{"title": e.get("title"), "status": "pending"}
                                                  for e in entries])
                if not total:
                    raise ValueError("This playlist has no saveable videos.")

                for idx, entry in enumerate(entries):
                    if cancelled():
                        raise Cancelled()
                    # Options changed while a playlist is running apply from the next song
                    # (the save folder stays the same for the whole playlist).
                    live = settings.load()
                    opts = {**opts, **{k: live[k] for k in settings.LIVE_KEYS}}
                    self._set(jid, index=idx + 1, progress=0, phase="downloading")
                    self._item(jid, idx, status="working")
                    try:
                        res = with_self_healing(
                            lambda: self._save_one(jid, idx, entry["id"], out_dir, opts, album,
                                                   f"{idx + 1}/{total}" if total > 1 else None),
                            note, cancelled)
                        self._item(jid, idx, status="saved", **res)
                        with self._lock:
                            self._jobs[jid]["saved"] += 1
                    except Cancelled:
                        self._item(jid, idx, status="cancelled")
                        raise
                    except Exception as exc:  # noqa: BLE001 - keep going through the playlist
                        self._item(jid, idx, status="error", error=friendly_error(exc))
                        logbook.error("save", f"{entry['id']} ({opts['format']}): {friendly_error(exc)}")
                        with self._lock:
                            self._jobs[jid]["failed"] += 1

                job = self.get(jid) or {}
                status = "done" if job.get("saved") else "error"
                self._set(jid, status=status, phase=None, progress=100,
                          error=None if job.get("saved") else "Nothing could be saved.")
            except Cancelled:
                self._set(jid, status="cancelled", phase=None)
            except Exception as exc:  # noqa: BLE001
                self._set(jid, status="error", phase=None, error=friendly_error(exc))
                logbook.error("save job", f"{target.get('list_id') or target.get('video_id')}: {friendly_error(exc)}")

    def _resolve_playlist(self, list_id: str) -> dict:
        with ytdlp.use() as yt_dlp:
            o = base_opts() | {"noplaylist": False, "extract_flat": "in_playlist",
                               "playlistend": config.MAX_PLAYLIST_ITEMS + 1}
            with yt_dlp.YoutubeDL(o) as ydl:
                info = ydl.extract_info(playlist_url(list_id), download=False)
        entries = [{"id": e["id"], "title": e.get("title"), "duration": e.get("duration")}
                   for e in (info.get("entries") or [])
                   if e and isinstance(e.get("id"), str) and VIDEO_ID_RE.match(e["id"])
                   and e.get("title") not in ("[Private video]", "[Deleted video]")]
        return {"title": info.get("title") or list_id, "uploader": info.get("uploader"),
                "entries": entries[:config.MAX_PLAYLIST_ITEMS],
                "truncated": len(entries) > config.MAX_PLAYLIST_ITEMS}

    def _save_one(self, jid: str, idx: int, video_id: str, out_dir: Path,
                  opts: dict, album: str | None, track: str | None) -> dict:
        tmp = make_work_dir()
        warnings: list[str] = []
        want_video = opts["format"] in ("mp4", "both")
        want_mp3 = opts["format"] in ("mp3", "both")
        cancelled = lambda: self._cancelled(jid)  # noqa: E731
        try:
            def hook(d: dict) -> None:
                if cancelled():
                    raise Cancelled()
                if d.get("status") == "downloading":
                    total = d.get("total_bytes") or d.get("total_bytes_estimate")
                    if total:
                        self._set(jid, progress=min(99.0, round((d.get("downloaded_bytes") or 0) * 100 / total, 1)))

            if want_video:
                # Best stream at or below the chosen resolution, no re-encoding. Prefer H.264 + AAC
                # so the MP4 plays everywhere (incl. Windows); fall back to any codec, then any file.
                h = int(opts["video_quality"])
                fmt = (f"bv*[height<={h}][vcodec^=avc1]+ba[ext=m4a]/bv*[height<={h}][ext=mp4]+ba/"
                       f"bv*[height<={h}]+ba/b[height<={h}]/bv*+ba/b")
            else:
                fmt = "bestaudio/best"

            src = video_url(video_id)
            with ytdlp.use() as yt_dlp:
                o = base_opts() | {"format": fmt, "outtmpl": str(tmp / "%(id)s.%(ext)s"),
                                   "progress_hooks": [hook]}
                if want_video:
                    o["merge_output_format"] = "mp4"
                with ExitStack() as stack:
                    ydl = stack.enter_context(yt_dlp.YoutubeDL(o))
                    try:
                        info = ydl.extract_info(src, download=False)
                    except Exception as exc:  # noqa: BLE001
                        if not format_missing(exc):
                            raise
                        # The chosen video/audio quality isn't offered for this video: use the
                        # quality it was posted with (yt-dlp's default choice) instead (4.1).
                        logbook.info("quality", f"{video_id}: chosen quality not offered, "
                                                f"using the posted default ({friendly_error(exc)})")
                        stack.close()
                        ydl = stack.enter_context(yt_dlp.YoutubeDL(
                            {k: v for k, v in o.items() if k != "format"}))
                        info = ydl.extract_info(src, download=False)
                        warnings.append("chosen quality not offered - saved the posted default quality")
                    check_downloadable(info)
                    title = info.get("title") or video_id
                    self._item(jid, idx, title=title)
                    ydl.process_ie_result(info, download=True)
                    lyrics = None
                    # The video's image is ALWAYS embedded as the song's artwork; the "cover"
                    # option only decides whether a separate <title>.jpg is saved as well.
                    cover = media.fetch_cover(ydl, info, tmp)
                    if not cover:
                        warnings.append("no cover image")
                    if opts["lyrics"]:
                        try:
                            lyrics = media.fetch_lyrics(ydl, info)
                        except Exception:  # noqa: BLE001
                            lyrics = None
                        if not lyrics:
                            warnings.append("no captions available")

            vid_id = info.get("id", video_id)
            downloaded = tmp / f"{vid_id}.mp4"
            if not (want_video and downloaded.is_file()):
                downloaded = next((p for p in sorted(tmp.glob(f"{vid_id}.*"))
                                   if p.suffix not in (".part", ".ytdl", ".jpg", ".src")
                                   and ".f" not in p.stem[len(vid_id):]), None)
            if not downloaded:
                raise RuntimeError("Download failed")

            channel = media.channel_of(info)
            duration = info.get("duration")
            tags = media.build_tags(title=title, artist=media.artist_of(info),
                                    album=album or channel or title, channel=channel, track=track)
            prog = lambda p: self._set(jid, progress=p)  # noqa: E731
            made: dict[str, Path] = {}
            if want_video:
                self._set(jid, phase="converting", progress=0)
                made[".mp4"] = tmp / "out.mp4"
                media.make_mp4(downloaded, made[".mp4"], tags, 0, opts["bitrate"],
                               duration, prog, cancelled, cover=cover)
            if want_mp3:
                self._set(jid, phase="converting", progress=0)
                made[".mp3"] = tmp / "out.mp3"
                media.encode_mp3(downloaded, made[".mp3"], opts["bitrate"], tags, cover,
                                 duration, prog, cancelled)
                media.add_id3_extras(made[".mp3"], src, lyrics)

            out_dir.mkdir(parents=True, exist_ok=True)
            with self._save_lock:        # reserve names atomically
                stem = unique_stem(out_dir, sanitize_filename(title))
                files = []
                for ext in (".mp3", ".mp4"):
                    if ext in made:
                        place_file(made[ext], out_dir / f"{stem}{ext}")
                        files.append(f"{stem}{ext}")
                if cover and opts["cover"]:
                    shutil.copyfile(cover, out_dir / f"{stem}.jpg")
                    files.append(f"{stem}.jpg")
                if lyrics:
                    (out_dir / f"{stem}-lyric.txt").write_text(lyrics + "\n", encoding="utf-8-sig")
                    files.append(f"{stem}-lyric.txt")
            self._set(jid, phase="downloading")
            return {"title": title, "filename": files[0], "path": str(out_dir / files[0]),
                    "files": files, "warnings": warnings, "error": None}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


jobs = JobStore()
