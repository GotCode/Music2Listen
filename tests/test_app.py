"""Smoke tests for Music2Listen 4.1 (run by CI: pytest -q)."""
from pathlib import Path

import pytest

import app as m2l
import config
import jobs
import logbook
from conftest import FakeYDL

ROOT = Path(__file__).resolve().parents[1]
GOOD = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


@pytest.fixture()
def client():
    m2l.app.config["TESTING"] = True
    return m2l.app.test_client()


def log_text() -> str:
    return Path(logbook.LOG_FILE).read_text(encoding="utf-8") if Path(logbook.LOG_FILE).exists() else ""


def test_version_is_consistent():
    assert config.VERSION == "4.1.0"
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    assert "4.0.0" not in html and html.count("4.1.0") == 6
    assert '#define AppVersion   "4.1.0"' in (ROOT / "installer" / "Music2Listen.iss").read_text(encoding="utf-8")


def test_page_opens_on_localhost(client):
    assert config.PAGE_HOST == "localhost"
    r = client.get("/", base_url="http://127.0.0.1:5000")
    assert r.status_code == 302 and r.headers["Location"] == "http://localhost:5000/"
    assert client.get("/", base_url="http://localhost:5000").status_code == 200
    # API calls on 127.0.0.1 are not redirected
    assert client.get("/api/health", base_url="http://127.0.0.1:5000").status_code == 200


def test_foreign_host_rejected(client):
    assert client.get("/", base_url="http://evil.example:5000").status_code == 403


def test_lookup_failure_reports_no_rights_and_logs_reason(client, monkeypatch):
    def fail(opts, url):
        raise RuntimeError("ERROR: [youtube] dQw4w9WgXcQ: Private video. Sign in if you've been granted access")
    monkeypatch.setattr(FakeYDL, "extract", staticmethod(fail))
    r = client.post("/api/info", json={"url": GOOD})
    assert r.status_code == 502
    assert r.get_json()["error"] == "No right to this downloadable media"
    text = log_text()
    assert "ERROR [lookup] dQw4w9WgXcQ: Private video" in text


def test_lookup_ok(client):
    r = client.post("/api/info", json={"url": GOOD})
    assert r.status_code == 200 and r.get_json()["video_id"] == "dQw4w9WgXcQ"


def test_bad_link_keeps_its_message_and_is_logged(client):
    r = client.post("/api/info", json={"url": "https://example.com/x"})
    assert r.status_code == 400 and "valid YouTube" in r.get_json()["error"]
    assert "POST /api/info -> 400" in log_text()


def test_page_errors_are_logged(client):
    r = client.post("/api/client-error", json={"where": "player", "message": "YouTube player error 150"})
    assert r.status_code == 200
    assert "ERROR [page player] YouTube player error 150" in log_text()


def test_unexpected_error_is_logged_with_traceback(client, monkeypatch):
    def boom():
        raise ValueError("disk on fire")
    monkeypatch.setattr(m2l.settings, "load", boom)
    r = client.get("/api/settings")
    assert r.status_code == 500 and "Music2Listen.log" in r.get_json()["error"]
    text = log_text()
    assert "ERROR [server] GET /api/settings: unexpected error" in text and "ValueError: disk on fire" in text


@pytest.mark.parametrize("fmt", ["mp4", "mp3"])
def test_falls_back_to_posted_default_quality(monkeypatch, tmp_path, fmt):
    FakeYDL.opened.clear()

    def extract(opts, url):
        if "format" in opts:
            raise RuntimeError("ERROR: [youtube] dQw4w9WgXcQ: Requested format is not available")
        return {"id": "dQw4w9WgXcQ", "title": "Song", "duration": 10}

    class Reached(Exception):
        pass

    def stop(info):
        raise Reached()

    monkeypatch.setattr(FakeYDL, "extract", staticmethod(extract))
    monkeypatch.setattr(jobs, "check_downloadable", stop)
    store = jobs.JobStore()
    jid = "0" * 32
    store._jobs[jid] = {"items": [{}], "notes": [], "status": "running", "cancel": False}
    opts = {"format": fmt, "video_quality": 720, "bitrate": 192, "lyrics": False, "cover": False}
    with pytest.raises(Reached):
        store._save_one(jid, 0, "dQw4w9WgXcQ", tmp_path, opts, None, None)
    assert "format" in FakeYDL.opened[0] and "format" not in FakeYDL.opened[-1]
    assert "chosen quality not offered" in log_text()


def test_other_errors_do_not_trigger_fallback():
    assert jobs.format_missing(RuntimeError("Requested format is not available"))
    assert not jobs.format_missing(RuntimeError("Private video"))


def test_installers_ship_every_app_module():
    """Every top-level .py module must be copied by both installers (Setup.exe and Setup.cmd)."""
    modules = sorted(p.name for p in ROOT.glob("*.py"))
    iss = (ROOT / "installer" / "Music2Listen.iss").read_text(encoding="utf-8")
    ps1 = (ROOT / "installer" / "install.ps1").read_text(encoding="utf-8")
    missing_iss = [m for m in modules if f'Source: "..\\{m}"' not in iss]
    missing_ps1 = [m for m in modules if f"'{m}'" not in ps1]
    assert not missing_iss, f"Music2Listen.iss [Files] is missing {missing_iss}"
    assert not missing_ps1, f"install.ps1 $files is missing {missing_ps1}"
