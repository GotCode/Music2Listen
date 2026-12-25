"""
Music2Listen — local web app.

Paste a YouTube video or playlist URL, play it, and save each song as an MP3
(192–320 kbps) and/or MP4 video, with cover art, lyrics/captions and file properties filled in.

Runs only on your own computer (binds to 127.0.0.1). See ARCHITECTURE.md.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, abort, g, jsonify, redirect, request, send_from_directory
from werkzeug.exceptions import HTTPException

import config
import desktop
import logbook
import library
import media
import settings
import tracks as tracklib
from jobs import base_opts, friendly_error, jobs, with_self_healing
from updater import ytdlp
from urls import parse_youtube_url, playlist_url, sanitize_filename, video_url

LOCAL_HOSTNAMES = {"127.0.0.1", "localhost", config.HOST, config.PAGE_HOST}
# Shown when a YouTube link can't be looked up or played (the details go to Music2Listen.log)
NO_RIGHTS = "No right to this downloadable media"
BASE_DIR = Path(__file__).resolve().parent
app = Flask(__name__, static_folder=str(BASE_DIR / "static"), static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024   # room for a long track list


# --------------------------------------------------------------------------
# Request guard: local-only, JSON-only POSTs (blocks DNS rebinding & CSRF)
# --------------------------------------------------------------------------
@app.before_request
def guard_request():
    hostname = request.host.rsplit(":", 1)[0].strip("[]")
    if hostname not in LOCAL_HOSTNAMES:
        abort(403)
    # YouTube refuses to embed many music videos (error 150) on a page served from a bare IP
    # address, but plays them on http://localhost. Send the page itself there.
    if request.method == "GET" and request.path == "/" and hostname == "127.0.0.1" \
            and config.PAGE_HOST == "localhost":
        return redirect(f"http://localhost:{config.PORT}/", code=302)
    if request.method == "POST":
        origin = request.headers.get("Origin")
        if origin and urlparse(origin).hostname not in LOCAL_HOSTNAMES:
            abort(403)
        if not request.is_json:
            abort(415)


@app.after_request
def security_headers(resp):
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' https://www.youtube.com https://s.ytimg.com; "
        "frame-src https://www.youtube.com https://www.youtube-nocookie.com; "
        "img-src 'self' data: https://i.ytimg.com; "
        "style-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'"
    )
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"  # YouTube embeds need it
    # Never show a stale page after an update
    resp.headers["Cache-Control"] = "no-store"
    # Diagnostics: every failed API operation is written to Music2Listen.log
    if resp.status_code >= 400 and request.path.startswith("/api/") and not g.get("logged"):
        data = resp.get_json(silent=True) if resp.is_json else None
        msg = data.get("error") if isinstance(data, dict) else resp.status
        logbook.error("api", f"{request.method} {request.path} -> {resp.status_code}: {msg}")
    return resp


@app.errorhandler(Exception)
def unexpected_error(err):
    if isinstance(err, HTTPException):
        return jsonify(error=getattr(err, "description", "Request error")), err.code
    logbook.error("server", f"{request.method} {request.path}: unexpected error", err)
    g.logged = True
    return jsonify(error="Unexpected error (details in Music2Listen.log)"), 500


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(413)
@app.errorhandler(415)
def json_error(err):
    return jsonify(error=getattr(err, "description", "Request error")), err.code


# --------------------------------------------------------------------------
# Input parsing
# --------------------------------------------------------------------------
def body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def parse_target(data: dict) -> dict:
    """Decide single video vs playlist from the URL and the 'playlist' flag."""
    parsed = parse_youtube_url(data.get("url"))
    if not parsed:
        abort(400, description="Please enter a valid YouTube video or playlist URL.")
    # The app sorts it out: a saveable playlist id means "playlist" (starting at the
    # video if one is given); otherwise it is a single video.
    if parsed["list_id"]:
        return {"mode": "playlist", **parsed}
    if not parsed["video_id"]:
        abort(400, description="This playlist type (mix / private list) can't be saved.")
    return {"mode": "video", **parsed}


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------
@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/health")
def health():
    return jsonify(
        yt_dlp=ytdlp.module is not None,
        yt_dlp_version=ytdlp.version,
        ffmpeg=media.ffmpeg_available(),
        js_runtime=shutil.which("deno") is not None,   # yt-dlp's default JS runtime
        version=config.VERSION,
        save_dir=settings.load()["save_dir"],
        last_update=ytdlp.last_result,
    )


@app.post("/api/info")
def info():
    target = parse_target(body())
    notes: list[str] = []

    def lookup() -> dict:
        with ytdlp.use() as yt_dlp:
            if target["mode"] == "playlist":
                o = base_opts() | {"noplaylist": False, "extract_flat": "in_playlist",
                                   "playlistend": config.MAX_PLAYLIST_ITEMS}
                with yt_dlp.YoutubeDL(o) as ydl:
                    return ydl.extract_info(playlist_url(target["list_id"]), download=False)
            with yt_dlp.YoutubeDL(base_opts() | {"skip_download": True}) as ydl:
                return ydl.extract_info(video_url(target["video_id"]), download=False)

    try:
        data = with_self_healing(lookup, notes.append)
    except Exception as exc:  # noqa: BLE001
        g.logged = True
        logbook.error("lookup", f"{target.get('list_id') or target.get('video_id')}: {friendly_error(exc)}")
        return jsonify(error=NO_RIGHTS, notes=notes), 502

    if target["mode"] == "playlist":
        entries = [{"video_id": e.get("id"), "title": e.get("title"), "duration": e.get("duration")}
                   for e in (data.get("entries") or []) if e and e.get("id")]
        ids = [e["video_id"] for e in entries]
        return jsonify(
            type="playlist", list_id=target["list_id"], title=data.get("title"),
            uploader=data.get("uploader"), count=len(entries), entries=entries,
            video_id=target["video_id"] or (ids[0] if ids else None),
            start_index=ids.index(target["video_id"]) if target["video_id"] in ids else 0,
            folder=sanitize_filename(data.get("title") or target["list_id"], 100), notes=notes)
    return jsonify(
        type="video", video_id=target["video_id"], list_id=target["list_id"],
        title=data.get("title"), uploader=data.get("uploader"), duration=data.get("duration"),
        chapters=tracklib.normalize(data.get("chapters")),
        filename=sanitize_filename(data.get("title") or target["video_id"]) + ".mp3", notes=notes)


@app.post("/api/download")
def download():
    target = parse_target(body())
    options = settings.load()          # one source of truth: the saved Settings
    try:
        settings.validate_dir(options["save_dir"])
    except settings.SettingsError as exc:
        return jsonify(error=f"Save folder problem: {exc}"), 400
    if ytdlp.module is None or not media.ffmpeg_available():
        return jsonify(error="yt-dlp and ffmpeg must be installed (see README)."), 500
    return jsonify(job_id=jobs.start(target, options)), 202


def video_and_tracks(data: dict) -> tuple[str, list[dict]]:
    video_id = parse_target(data)["video_id"]
    if not video_id:
        abort(400, description="Load a single video first.")
    track_list = tracklib.normalize(data.get("tracks"))
    if not track_list:
        abort(400, description="No tracks found. Use one time per track, e.g. 03:28 Song name.")
    return video_id, track_list


@app.post("/api/tracks/parse")
def parse_tracks():
    return jsonify(tracklib.parse(body().get("text")))


@app.post("/api/tracks/status")
def track_status():
    """Is there a saved MP3 to split, and which of these tracks are saved already?"""
    video_id, track_list = video_and_tracks(body())
    s = settings.load()
    folders = {s["save_dir"], str(config.DOWNLOAD_DIR)}
    done = tracklib.saved_tracks(folders, video_id)
    return jsonify(
        has_mp3=tracklib.find_source(folders, video_id) is not None,
        saved=[any(name == t["title"] for _, name in done.get(t["start"], [])) for t in track_list])


@app.post("/api/tracks/save")
def save_tracks():
    data = body()
    video_id, track_list = video_and_tracks(data)
    only = data.get("only")
    if only is not None and (type(only) is not int or not 0 <= only < len(track_list)):
        abort(400, description="Unknown track.")
    options = settings.load()
    try:
        settings.validate_dir(options["save_dir"])
    except settings.SettingsError as exc:
        return jsonify(error=f"Save folder problem: {exc}"), 400
    if ytdlp.module is None or not media.ffmpeg_available():
        return jsonify(error="yt-dlp and ffmpeg must be installed (see README)."), 500
    folders = {options["save_dir"], str(config.DOWNLOAD_DIR)}
    if only is None and tracklib.find_source(folders, video_id) is None:
        return jsonify(error="Save the MP3 first, then split it."), 409
    return jsonify(job_id=jobs.start_tracks(video_id, options, track_list, only)), 202


@app.get("/api/jobs/<job_id>")
def job_status(job_id: str):
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        abort(404)
    job = jobs.get(job_id)
    if not job:
        abort(404, description="Job not found")
    return jsonify(job)


@app.post("/api/jobs/<job_id>/cancel")
def job_cancel(job_id: str):
    if not re.fullmatch(r"[0-9a-f]{32}", job_id) or not jobs.cancel(job_id):
        abort(404, description="Job not found")
    return jsonify(ok=True)


lifecycle = desktop.Lifecycle(busy=lambda: jobs.active_count() > 0)


@app.get("/manifest.webmanifest")
def manifest():
    data = {
        "name": config.APP_NAME, "short_name": config.APP_NAME,
        "start_url": "/", "display": "standalone",
        "background_color": "#0f1115", "theme_color": "#0f1115",
        "icons": [{"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"}],
    }
    return app.response_class(json.dumps(data), mimetype="application/manifest+json")


@app.post("/api/client-error")
def client_error():
    """The page reports its own errors here (YouTube player errors, script errors)."""
    data = body()
    where = re.sub(r"[^a-z0-9 _-]", "", str(data.get("where", "page")).lower())[:40] or "page"
    logbook.error(f"page {where}", str(data.get("message", ""))[:500])
    g.logged = True
    return jsonify(ok=True)


@app.post("/api/ping")
def ping():
    lifecycle.ping()
    return jsonify(ok=True)


@app.post("/api/shutdown")
def shutdown():
    """Used by a newer copy to replace this one. Refuses while saving unless forced."""
    data = body()
    if jobs.active_count() and data.get("force") is not True:
        return jsonify(ok=False, error="Busy saving files"), 409
    threading.Timer(0.5, lambda: os._exit(0)).start()
    return jsonify(ok=True)


@app.get("/api/settings")
def get_settings():
    return jsonify(settings=settings.load(), defaults=settings.defaults(),
                   choices={"format": list(settings.FORMATS),
                            "bitrate": list(config.ALLOWED_BITRATES),
                            "video_quality": list(settings.VIDEO_QUALITIES)})


@app.post("/api/settings")
def put_settings():
    try:
        return jsonify(settings=settings.save(body()))
    except settings.SettingsError as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/settings/reset")
def reset_settings():
    return jsonify(settings=settings.reset())


@app.post("/api/pick-folder")
def pick_folder():
    try:
        chosen = settings.pick_folder(settings.load()["save_dir"])
    except settings.SettingsError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(path=chosen)


@app.post("/api/fix-songs")
def fix_songs():
    s = settings.load()
    return jsonify(library.fix_saved_songs({s["save_dir"], str(config.DOWNLOAD_DIR)}, save_jpg=s["cover"]))


@app.post("/api/repair-permissions")
def repair_permissions():
    s = settings.load()
    fixed = desktop.repair_permissions({s["save_dir"], str(config.DOWNLOAD_DIR)})
    return jsonify(fixed=fixed)


@app.post("/api/update-ytdlp")
def update_ytdlp():
    res = ytdlp.update(cooldown=60)  # manual: allow once a minute
    return jsonify(res | {"version": ytdlp.version}), (200 if res.get("ok") or res.get("skipped") else 500)


def refresh_windows_path() -> None:
    """Pick up PATH changes (e.g. FFmpeg/Deno just installed) without signing out."""
    if sys.platform != "win32":
        return
    import winreg
    entries = []
    for root, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, r"Environment")):
        try:
            with winreg.OpenKey(root, key) as k:
                entries += os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]).split(";")
        except OSError:
            pass
    links = os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links")   # winget portable apps
    current = os.environ.get("PATH", "").split(";")
    seen = {p.lower().rstrip("\\") for p in current if p}
    for p in entries + [links]:
        if p and p.lower().rstrip("\\") not in seen and os.path.isdir(p):
            current.append(p)
            seen.add(p.lower().rstrip("\\"))
    os.environ["PATH"] = ";".join(x for x in current if x)


def running_version(url: str):
    """Version string of a Music2Listen already on this port, "old" for v1-v3.0, None if none."""
    try:
        with urllib.request.urlopen(url + "/api/health", timeout=2) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    if "yt_dlp" not in data:
        return None
    return data.get("version") or "old"


def replace_running(url: str) -> bool:
    """Ask an older copy to shut down; True if the port is free afterwards."""
    try:
        req = urllib.request.Request(url + "/api/shutdown", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=3).close()
    except Exception:  # noqa: BLE001
        pass
    for _ in range(20):
        time.sleep(0.25)
        if running_version(url) is None:
            return True
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Music2Listen")
    parser.add_argument("--window", action="store_true",
                        help="desktop-app mode: own window, no console, exit when closed")
    args = parser.parse_args()
    desktop.hide_child_consoles()      # no FFmpeg/Deno pop-up windows
    if args.window:
        desktop.redirect_output_if_windowless()
    refresh_windows_path()
    url = f"http://{config.HOST}:{config.PORT}"          # API calls between copies of the app
    page_url = f"http://{config.PAGE_HOST}:{config.PORT}"  # the page (YouTube player) - see config.PAGE_HOST
    show = desktop.open_app_window if args.window else webbrowser.open

    running = running_version(url)
    if running == config.VERSION:
        show(page_url)                  # already running: just open another window
        return
    if running is not None and not replace_running(url):
        desktop.message_box(
            f"An older Music2Listen ({running}) is still running.\n\n"
            "Close its black console window, then open Music2Listen again.")
        return

    logbook.trim()
    logbook.info("start", f"{config.APP_NAME} {config.VERSION} at {page_url}")
    print(f"{config.APP_NAME} {config.VERSION} running at {page_url}")
    print(f"Files will be saved to: {settings.load()['save_dir']}")
    # Background maintenance of earlier saves: fix owner-only permissions (Windows), then
    # add missing cover art / clear comments in MP3s made by Music2Listen.
    def maintenance() -> None:
        time.sleep(5)
        try:
            s = settings.load()
            dirs = {s["save_dir"], str(config.DOWNLOAD_DIR)}
            if sys.platform == "win32":
                print(f"Permission repair: fixed {desktop.repair_permissions(dirs)} file(s)")
            print(f"Saved songs: {library.fix_saved_songs(dirs, save_jpg=s['cover'])}")
        except Exception as exc:  # noqa: BLE001
            logbook.error("start-up maintenance", exc, exc)
    threading.Thread(target=maintenance, daemon=True).start()
    if args.window:
        lifecycle.start_watchdog()
    else:
        print("Keep this window open while using the app. Close it to stop Music2Listen.")
    if config.OPEN_BROWSER:
        threading.Timer(1.0, lambda: show(page_url)).start()
    app.run(host=config.HOST, port=config.PORT, debug=False, threaded=True)


if __name__ == "__main__":
    main()
