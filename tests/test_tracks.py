"""Media Tracks, Split Song Track and chapter downloads (4.2)."""
import shutil
import subprocess
import time
from pathlib import Path

import pytest

import app as m2l
import id3lite
import jobs
import media
import settings
import tracks

VIDEO = "zoAX4kfd0Ps"
URL = f"https://www.youtube.com/watch?v={VIDEO}"
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg not installed")


def link(stamp: str, extra: str = "") -> str:
    return f"[{stamp}]({URL}{extra})"


SAMPLE = (
    f"Time Track {link('00:00')} - Track 1 - La balançoire rouillée "
    f"{link('03:28', '&t=208s')} - Track 2 - Un dernier jour, rien qu'un "
    f"{link('07:04', '&t=424s&pp=0gcJCWYAwfN6Pr3D')} - Track 3 - Les lettres que je n'envoie pas "
    f"{link('10:42', '&t=642s')} - Track 4 - Le bal des lampions "
    f"{link('13:59', '&t=839s')} - Track 5 - Le vieux cahier d'école "
    f"{link('17:26', '&t=1046s')} - Track 6 - Le fauteuil vide "
    f"{link('21:01', '&t=1261s')}"
)


def test_parses_pasted_markdown_track_list():
    result = tracks.parse(SAMPLE)
    assert result["video_id"] == VIDEO
    assert [(t["start"], t["title"]) for t in result["tracks"]] == [
        (0, "La balançoire rouillée"), (208, "Un dernier jour, rien qu'un"),
        (424, "Les lettres que je n'envoie pas"), (642, "Le bal des lampions"),
        (839, "Le vieux cahier d'école"), (1046, "Le fauteuil vide"), (1261, "Track 7")]
    assert result["tracks"][0]["end"] == 208 and result["tracks"][-1]["end"] is None


@pytest.mark.parametrize("text", [
    "00:00 Intro\n03:28 Song (Live)\n1:02:03 Finale",
    "1. 00:00 - Intro\n2. 03:28 - Song (Live)\n3. 1:02:03 - Finale",
    "[00:00] Intro\n(03:28) Song (Live)\n[1:02:03] Finale",
    "Intro - 00:00\nSong (Live) - 03:28\nFinale - 1:02:03",
    "00:00\nIntro\n03:28\nSong (Live)\n1:02:03\nFinale",
])
def test_parses_other_common_layouts(text):
    got = tracks.parse(text)["tracks"]
    assert [(t["start"], t["title"]) for t in got] == [(0, "Intro"), (208, "Song (Live)"), (3723, "Finale")]


def test_a_time_inside_a_title_is_not_a_new_track():
    got = tracks.parse("00:00 Wake up\n05:00 Call me at 3:15\n09:00 End")["tracks"]
    assert [t["title"] for t in got] == ["Wake up", "Call me at 3:15", "End"]


def test_youtube_chapter_names_lose_their_track_number():
    got = tracks.normalize([{"start_time": 0, "title": "Track 1 - La balançoire"}, {"start_time": 9, "title": "Track 2"}])
    assert [t["title"] for t in got] == ["La balançoire", "Track 2"]


def test_normalize_rejects_bad_entries():
    bad = [{"start": -1}, {"start": "5"}, {"start": True}, {"start": 10**9}, "x", None]
    assert tracks.normalize(bad) == [] and tracks.normalize("nope") == []
    got = tracks.normalize([{"start_time": 9.7, "title": "B"}, {"start": 0, "title": "A\n\x00x"}])
    assert got == [{"start": 0, "end": 9, "title": "A x"}, {"start": 9, "end": None, "title": "B"}]


# ---------- API + splitting ----------
@pytest.fixture()
def client():
    m2l.app.config["TESTING"] = True
    return m2l.app.test_client()


@pytest.fixture()
def save_dir(tmp_path, monkeypatch):
    folder = tmp_path / "music"
    folder.mkdir()
    opts = settings.defaults() | {"save_dir": str(folder)}
    monkeypatch.setattr(settings, "load", lambda: dict(opts))
    monkeypatch.setattr(jobs.config, "DOWNLOAD_DIR", folder)
    monkeypatch.setattr(jobs.tempfile, "gettempdir", lambda: str(tmp_path))
    return folder


def make_song(folder: Path, title: str = "Mon album", seconds: int = 12) -> Path:
    """An MP3 as Music2Listen saves it: tags, cover art and the video link."""
    folder.mkdir(parents=True, exist_ok=True)
    cover = folder / "art.src.jpg"
    for args in (["-f", "lavfi", "-i", "color=c=red:s=64x64", "-frames:v", "1", str(cover)],
                 ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", str(folder / "tone.wav")]):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)
    out = folder / f"{title}.mp3"
    tags = media.build_tags(title=title, artist="Chanteur", album=title, channel="La chaîne", track=None)
    media.encode_mp3(folder / "tone.wav", out, 192, tags, cover)
    media.add_id3_extras(out, URL, None)
    (folder / "tone.wav").unlink()
    cover.unlink()
    return out


def finish(client, response) -> dict:
    assert response.status_code == 202, response.get_json()
    job_id = response.get_json()["job_id"]
    for _ in range(300):
        job = client.get(f"/api/jobs/{job_id}").get_json()
        if job["status"] in ("done", "error", "cancelled"):
            return job
        time.sleep(0.1)
    raise AssertionError("job did not finish")


THREE = [{"start": 0, "title": "Un"}, {"start": 4, "title": "Deux: 2/3"}, {"start": 8, "title": "Trois"}]


@needs_ffmpeg
def test_split_saved_mp3_into_named_tracks_in_a_folder(client, save_dir):
    make_song(save_dir)
    body = {"url": URL, "tracks": THREE}
    status = client.post("/api/tracks/status", json=body).get_json()
    assert status == {"has_mp3": True, "saved": [False, False, False]}

    job = finish(client, client.post("/api/tracks/save", json=body))
    assert job["status"] == "done" and job["saved"] == 3 and job["failed"] == 0, job
    folder = save_dir / "Mon album"
    assert sorted(p.name for p in folder.glob("*.mp3")) == ["Deux 23.mp3", "Trois.mp3", "Un.mp3"]
    assert (folder / "Un.jpg").is_file()
    for name in ("Un", "Deux 23", "Trois"):
        assert 3.8 < tracks.duration_of(folder / f"{name}.mp3") < 4.3
    frames = id3lite.frame_map(folder / "Deux 23.mp3")
    assert tracks.frame_text(frames, "TIT2") == "Deux: 2/3"
    assert tracks.frame_text(frames, "TALB") == "Mon album"
    assert tracks.frame_text(frames, "TRCK") == "2/3"
    assert tracks.frame_text(frames, "TPE1") == "Chanteur"
    assert "APIC" in frames

    # saved tracks are marked, the whole song is still the source, and nothing is saved twice
    assert client.post("/api/tracks/status", json=body).get_json()["saved"] == [True, True, True]
    again = finish(client, client.post("/api/tracks/save", json=body))
    assert [i["warnings"] for i in again["items"]] == [["already saved"]] * 3
    assert len(list(folder.glob("*.mp3"))) == 3


@needs_ffmpeg
def test_one_chapter_and_a_start_past_the_end(client, save_dir):
    make_song(save_dir)
    body = {"url": URL, "tracks": THREE + [{"start": 900, "title": "Trop loin"}]}
    job = finish(client, client.post("/api/tracks/save", json=body | {"only": 1}))
    assert job["status"] == "done" and [i["filename"] for i in job["items"]] == ["Deux 23.mp3"]
    assert client.post("/api/tracks/status", json=body).get_json()["saved"] == [False, True, False, False]
    job = finish(client, client.post("/api/tracks/save", json=body | {"only": 3}))
    assert job["status"] == "error" and "after the end" in job["items"][0]["error"]


@needs_ffmpeg
def test_chapter_without_a_saved_mp3_downloads_the_video_once(client, save_dir, monkeypatch):
    calls = []

    def fake_save(self, jid, idx, video_id, out_dir, opts, album, track):
        calls.append(opts["format"])
        return {"path": str(make_song(out_dir))}

    monkeypatch.setattr(jobs.JobStore, "_save_one", fake_save)
    body = {"url": URL, "tracks": THREE}
    for index in (0, 2):
        job = finish(client, client.post("/api/tracks/save", json=body | {"only": index}))
        assert job["status"] == "done", job
    assert calls == ["mp3"]
    assert sorted(p.name for p in (save_dir / "Mon album").glob("*.mp3")) == ["Trois.mp3", "Un.mp3"]


def test_split_needs_a_saved_mp3_and_valid_input(client, save_dir, monkeypatch):
    monkeypatch.setattr(m2l.media, "ffmpeg_available", lambda: True)
    r = client.post("/api/tracks/save", json={"url": URL, "tracks": THREE})
    assert r.status_code == 409 and "Save the MP3 first" in r.get_json()["error"]
    for body in ({"url": URL, "tracks": []}, {"url": URL, "tracks": THREE, "only": 3},
                 {"url": URL, "tracks": THREE, "only": True}, {"url": "https://example.com", "tracks": THREE}):
        assert client.post("/api/tracks/save", json=body).status_code == 400


def test_parse_endpoint_accepts_a_long_list(client):
    text = "\n".join(f"{i // 60}:{i % 60:02d} {'song ' * 15}{i}" for i in range(0, 300))
    r = client.post("/api/tracks/parse", json={"text": text})
    assert r.status_code == 200 and len(r.get_json()["tracks"]) == 300


def test_video_lookup_returns_youtube_chapters(client, monkeypatch):
    from conftest import FakeYDL
    info = {"id": VIDEO, "title": "A", "chapters": [{"start_time": 0.0, "end_time": 60.0, "title": "One"}]}
    monkeypatch.setattr(FakeYDL, "extract", staticmethod(lambda opts, url: info))
    r = client.post("/api/info", json={"url": URL})
    assert r.get_json()["chapters"] == [{"start": 0, "end": None, "title": "One"}]
