"""Test setup: a stand-in yt_dlp module, so the tests never touch YouTube."""
import os
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("M2L_SETTINGS", str(Path(tempfile.mkdtemp()) / "settings.json"))
os.environ.setdefault("M2L_DOWNLOAD_DIR", tempfile.mkdtemp())
os.environ["M2L_OPEN_BROWSER"] = "0"


class FakeYDL:
    """Behaviour is chosen per test through FakeYDL.extract."""
    extract = staticmethod(lambda opts, url: {"id": "dQw4w9WgXcQ", "title": "Song"})
    opened: list = []

    def __init__(self, opts):
        self.opts = opts
        FakeYDL.opened.append(opts)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        return FakeYDL.extract(self.opts, url)


fake = types.ModuleType("yt_dlp")
fake.YoutubeDL = FakeYDL
fake.version = types.SimpleNamespace(__version__="test")
sys.modules["yt_dlp"] = fake
