"""Central configuration. Override any value with the environment variable shown."""
import os

APP_NAME = "Music2Listen"
VERSION = "4.1.0"
from pathlib import Path

HOST = os.environ.get("M2L_HOST", "127.0.0.1")
PORT = int(os.environ.get("M2L_PORT", "5000"))
# Address the page is opened at. YouTube refuses to embed many music videos (error 150) on a
# page served from a bare IP such as 127.0.0.1, but plays them on "localhost" (4.1).
PAGE_HOST = os.environ.get("M2L_PAGE_HOST", "localhost" if HOST in ("127.0.0.1", "localhost") else HOST)
# Default save folder (changeable in the app's Settings)
DOWNLOAD_DIR = Path(os.environ.get("M2L_DOWNLOAD_DIR", str(Path.home() / "Downloads"))).expanduser()
OPEN_BROWSER = os.environ.get("M2L_OPEN_BROWSER", "1") == "1"

# Project rule: save at least 192 kbps
ALLOWED_BITRATES = (192, 224, 256, 320)
DEFAULT_BITRATE = 192
ENCODED_BY = "Music2Listen"

MAX_DURATION_SEC = int(os.environ.get("M2L_MAX_DURATION", str(3 * 60 * 60)))   # per video
MAX_PLAYLIST_ITEMS = int(os.environ.get("M2L_MAX_PLAYLIST", "300"))
MAX_CONCURRENT_JOBS = 2
JOB_TTL_SEC = 60 * 60

# Self-healing: after this many failed attempts on one video, run
#   pip install -U "yt-dlp[default]"   then try once more.
ATTEMPTS_BEFORE_UPDATE = 2
UPDATE_COOLDOWN_SEC = 10 * 60          # never auto-update more than once per 10 min
UPDATE_TIMEOUT_SEC = 5 * 60

MAX_COVER_BYTES = 10 * 1024 * 1024
MAX_CAPTION_BYTES = 5 * 1024 * 1024
FFMPEG_TIMEOUT_SEC = 30 * 60
VIDEO_ENCODE_TIMEOUT_SEC = 4 * 60 * 60
