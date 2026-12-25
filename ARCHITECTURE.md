# Music2Listen — Architecture Spec (v4.2.0)

*Version 4.2.0 - 2026 created by Code4Food - enjoy!*

## 1. Requirements

| # | Requirement | How it is met |
|---|---|---|
| R1 | Enter a YouTube URL in a web app | Single-page UI with URL form |
| R2 | Play the video | YouTube IFrame Player API (videos and playlists) |
| R3 | Save music as MP3, ≥ 192 kbps | yt-dlp downloads best audio → FFmpeg libmp3lame CBR |
| R4 | File name = video title | Title sanitized → `<title>.mp3` |
| R5 | Save to Downloads | `~/Downloads` (configurable) |
| E1 | Playlists: save every video automatically | Flat playlist extraction → sequential per-song pipeline in one job; optional subfolder; cap 300 |
| E2 | Auto-fix with `pip install -U "yt-dlp[default]"` after repeated failures | `with_self_healing()` retry policy + `YtDlpManager` hot-reload |
| E3 | Captions saved as `<filename>-lyric.txt` | Best caption track (manual > auto original-language) → WebVTT → plain text; also embedded (USLT) |
| E4 | Auto-save checkbox, default on | UI option; saving starts when a video/playlist loads |
| E5 | Choose bitrate | 192 / 224 / 256 / 320 kbps (project rule: ≥ 192) — validated server-side |
| E6 | Video image saved as song picture, same name | Thumbnail → JPEG → `<filename>.jpg` + embedded cover (APIC) |
| E7 | MP3 file properties | ID3v2.3: Title, Artist/Album artist = author (Code4Food), Album, Year = today, Track, Publisher, Encoded by, Comments, Source URL, Lyrics, Cover |
| V1 | Save as MP4 video | Format setting MP3 / MP4 / both; yt-dlp merges video+audio to MP4; FFmpeg remux (tags) or H.264 re-encode |
| V2 | Default save folder setting (default: system Downloads) | `settings.save_dir`, validated (absolute, exists/creatable, writable); OS folder picker via tkinter |
| V3 | MP3 bitrate setting (default 192) | `settings.bitrate` ∈ {192,224,256,320} |
| V4 | Lyrics + image setting (default on) | `settings.lyrics`, `settings.cover` |
| V5 | Playlist → folder under save folder | `settings.subfolder` (default on) |
| V6 | Video bitrate setting | `settings.video_bitrate` ∈ {0 = original, 1000, 2500, 5000, 8000, 12000} kbps |
| V7 | Footer label | "2026 created by Code4Food - enjoy!" |
| I1 | Windows installer that checks and installs components | `Setup.cmd` → `installer/install.ps1` (PowerShell 5.1): detect Python/FFmpeg/Deno, install missing via winget after consent |
| U1 | Keep the v1 interface | v1 layout (header, URL card, player card); Options collapsed under the URL box with a one-line summary; credit label in the footer; subtitle describes the features |
| U2 | Video or playlist URL — the app sorts it out | Saveable `list=` → playlist (starts at the given video); otherwise single video; no toggle |
| U3 | Installed as a Windows app with its icon | `pythonw app.py --window`: own Edge/Chrome app window, no console, taskbar icon via web manifest, exits when closed and idle |
| U4 | × button to clear the old URL | Clear button inside the URL box (shown when it has text) |
| U5 | Options in a tab, opened by a button at the top right of the title | Header `⚙ Options` toggles an Options tab that replaces the main view; Done / Esc returns; player keeps playing |
| U6 | All option changes kept for the next session | Saved to `settings.json` on every change: selects/checkboxes instantly, Author after 0.7 s, folder on Enter/leave/Done, unsaved typing flushed with `sendBeacon` on window close |
| U7 | No FFmpeg pop-up windows | `desktop.hide_child_consoles()` adds `CREATE_NO_WINDOW` to every child process (FFmpeg, Deno, pip, incl. yt-dlp's own) |
| F1 | Saved MP3s must open in iTunes / any app | Work folder made without owner-only ACL; finished files copied (not moved) into the save folder so they inherit its permissions; automatic + on-demand repair of affected files |
| U8 | Clean main screen | No summary/target lines; save folder, versions and *Update yt-dlp* live at the bottom of the Options tab; progress bar only while a save runs |
| I3 | Standard Windows installer (Setup.exe) | Inno Setup 6 script `installer/Music2Listen.iss` → `dist/Music2Listen-Setup-<ver>.exe` (wizard, per-user, shortcuts, Apps entry, uninstaller); reuses `install.ps1` for component/venv setup |
| R1 | "Author" option → "Owner"; Comments field empty | Setting `owner` (migrated from `author`), written as Artist + Album artist; no comment tag in MP3/MP4 |
| R2 | Cover art embedded in every MP3 | `cover_candidates()` tries yt-dlp's best thumbnail, all listed thumbnails, then `i.ytimg.com/vi/<id>/{maxres,sd,hq,mq}default.jpg` until one downloads; FFmpeg embeds it (APIC, front cover) |
| R3 | Repair songs saved earlier | `library.fix_saved_songs()`: for MP3s with Encoded by = Music2Listen — add missing APIC (video id from WOAS), convert FFmpeg's `TXXX:USLT` to a real USLT lyrics frame, remove COMM and `TXXX:comment`. Start-up pass + Options button |
| P3 | The video's image is always the song's artwork | Cover is fetched for every save (not gated by the `cover` option) and embedded: MP3 → APIC front cover; MP4 → attached picture (`covr`), with a no-cover fallback for sources that can't carry one. `cover` option = extra `<title>.jpg` file only |
| P4 | Options wording/layout (3.5.3) | "Load & Play"; "Auto create playlist name folder for saved files"; "Save lyrics (<title>-lyric.txt)"; "Save the cover image as an additional file (<title>.jpg)"; "Changes are saved automatically and applied to next run"; Owner field removed from the UI (value still used for the artist tag); *Reset to defaults* centred |
| Q1 | Video quality by standard names | `video_quality` ∈ {360 SD, 480 Standard, 720 High, 1080 HD} (default 1080; old `video_bitrate` migrated). yt-dlp format `bv*[height<=H][vcodec^=avc1]+ba[ext=m4a]/bv*[height<=H][ext=mp4]+ba/bv*[height<=H]+ba/b[height<=H]/bv*+ba/b`, merged to MP4, **no re-encoding** (the 3.x bitrate re-encode path is retired) |
| Q2 | Artist = video's artist, else channel | `media.artist_of(info)`: `artists`/`creators` lists, then `artist`/`creator`, else `channel_of()` (channel/uploader without " - Topic"). Owner/author setting removed. `library.fix_saved_songs` replaces the old fixed "Code4Food" in TPE1/TPE2 with the stored Publisher (channel) |
| Q3 | Option changes apply immediately during a playlist | Each song re-reads `settings.LIVE_KEYS` = format, bitrate, video_quality, lyrics, cover before it starts; save folder/subfolder fixed for the playlist |
| Q4 | Wording | "Changes are saved automatically for all sessions" |
| P1 | Footer "Version x.y.z - 2026 created by Code4Food - enjoy!" | Version filled from `/api/health` (`config.VERSION`) |
| P2 | Playlist: show the song list, highlight the playing song, click to jump | `/api/info` returns all entries (≤ 300); Playlist panel renders one button per song (number, title, length; private/deleted disabled). Click → `player.playVideoAt(index of video id in player.getPlaylist())`, or `loadVideoById` beyond the player's 200-song limit. `onReady`/`onStateChange` → `getVideoData().video_id` → highlight + scroll within the list; every load creates a fresh `YT.Player` with `videoId` = linked song (or the playlist's first song) and `playerVars {listType:'playlist', list}` — YouTube rejects an empty `videoId`, which in 3.5.0 stopped playlists from playing at all |
| S1 | Don't save the same file twice (4.0.0) | Front end only (`static/app.js`): a session `Set` of keys `<url>|<format>`; a key is added when a job ends `done` with `saved > 0` and `failed = 0`. `refreshSaveBtn()` (called on load, format change and job end) disables the button, adds class `saved` (grey, `cursor: not-allowed` in `style.css`) and shows "Saved ✓"; `startSave()` also refuses a saved key, which covers auto-save on reload. Cancelled/failed jobs leave the button active; a page reload clears the set |
| T1 | Music videos must play in the app window (4.1) | YouTube refuses to embed many record-label videos (player error 150, `errorCode: auth`) on a page whose origin is a bare IP (`http://127.0.0.1:5000`) but plays them on `http://localhost:5000`. `config.PAGE_HOST` (default `localhost`, env `M2L_PAGE_HOST`) is the address the window/browser opens; the server still binds to 127.0.0.1; `GET /` on host 127.0.0.1 is redirected (302) to localhost; API calls between copies keep using 127.0.0.1 |
| T2 | A YouTube URL that won't load reports "No right to this downloadable media" (4.1) | `/api/info` failures return `502 {error: NO_RIGHTS}`; YouTube player `onError` shows the same text. The real reason is logged (T3). Malformed links still get "Please enter a valid YouTube … URL" |
| T3 | All operation errors logged to `Music2Listen.log` (4.1) | `logbook.py`: timestamped `ERROR [where] message` lines (+ traceback for unexpected errors) in the app folder, fallback `%LOCALAPPDATA%\Music2Listen`; trimmed at start-up past 1 MB. Sources: lookup failures, every `/api/*` response ≥ 400 (`after_request`), unhandled exceptions (`errorhandler(Exception)` → 500), per-song and per-job save errors, failed yt-dlp self-updates, start-up maintenance, and page-side errors via `POST /api/client-error` (player error codes, script errors). The windowless app's console output goes to the same file |
| T4 | Fall back to the posted default quality (4.1) | If yt-dlp reports "Requested format is not available" for the chosen video quality (MP4) or for the audio-only stream (MP3), `_save_one` re-opens the video without a `format` (yt-dlp's default = best as posted, merged to MP4) and adds the note "chosen quality not offered - saved the posted default quality"; logged as INFO |
| T5 | Options view & footer (4.1) | Save-folder button renamed **Use Download Folder**; the "Saving to … · v… · yt-dlp …" line is hidden (kept in the DOM for scripts); *Update yt-dlp* moved to its own row; the **⚙ Options** button is hidden while Options is open and **Done** (or Esc) closes it; footer: "Respect copyright laws. Only download media that is free to use or that you have permission to download." centred |
| I2 | App icon: ear with music notes flying in | Original SVG → multi-size ICO (16–256 px; simplified art ≤ 32 px); favicon + page logo |
| M1 | Media Tracks: paste a track list (4.2) | `tracks.parse()` behind `POST /api/tracks/parse`: markdown links are reduced to their text, times must increase (a smaller one is part of a title), "Track N -" is dropped, `end` = next start. UI in `static/tracks.js` |
| M2 | Split Song Track (4.2) | `jobs._run_tracks`: source = newest saved MP3 whose `WOAS` link is this video without `&t=`; `tracks.cut()` copies each range (`-c:a copy`) into `<save folder>/<video title>/<track>.mp3` (same `subfolder` rule as playlists) |
| M3 | Download Chapters and saved marks (4.2) | Pasted tracks, else YouTube `chapters` from `/api/info`. One click = one job (`only`). Without a saved MP3 the audio is fetched once into `<temp>/Music2Listen/sources` (kept 24 h). Each cut file's `WOAS` is the video link plus `&t=<start>`; `POST /api/tracks/status` reads these to mark saved chapters (start and title must match), so there is no database |

## 2. Component diagram

```
┌──────────────────────────── Your computer ────────────────────────────┐
│ Browser  http://localhost:5000  (server bound to 127.0.0.1)           │
│ ┌──────────────────────────────┐     ┌──────────────────┐             │
│ │ index.html · app.js · css    │────▶│ YouTube IFrame   │─────────────┼─▶ youtube.com (playback)
│ │ options · player · progress  │     └──────────────────┘             │
│ └──────────────┬───────────────┘                                      │
│                │ JSON over fetch (poll job every 1 s)                  │
│ ┌──────────────▼───────────────┐                                      │
│ │ app.py   Flask routes + guard │
│ │ desktop.py  app window, life- │
│ │            cycle, log, msgbox │                                      │
│ ├───────────────────────────────┤                                      │
│ │ urls.py      validation       │                                      │
│ │ jobs.py      JobStore, retry  │──┐                                   │
│ │ updater.py   YtDlpManager ────┼──┼──▶ pip install -U "yt-dlp[default]"│
│ │ captions.py  VTT → text       │  │                                   │
│ │ media.py     cover, encode    │  │                                   │
│ │ settings.py  settings.json    │  │                                   │
│ │ config.py    defaults/limits  │  │                                   │
│ └───────────────────────────────┘  │                                   │
│        yt-dlp (+Deno) ◀────────────┘─────────────────────────────────┼─▶ youtube.com (audio, captions, image)
│        FFmpeg  ──▶  temp dir ──▶ <save folder>\[Playlist]\<Title>.mp3/.mp4/.jpg/-lyric.txt
└───────────────────────────────────────────────────────────────────────┘
```

## 3. Technology stack

| Layer | Technology | Role |
|---|---|---|
| UI | HTML5, CSS3, vanilla JS (no build step) | Form, Options tab, player, playlist song list, progress list, footer credit with version |
| Settings | JSON file (`settings.json`), atomic write, server-side validation | Persist save folder, format, bitrates, toggles |
| Folder picker | Python tkinter `askdirectory` (runs on the local machine) | Browse… button; fallback: typed path |
| Player | YouTube IFrame Player API | `loadVideoById` / `loadPlaylist` |
| Server | Python 3.10+, Flask 3 (threaded, 127.0.0.1 only) | REST API, static files |
| Extraction | yt-dlp `[default]` (incl. yt-dlp-ejs) + Deno | Metadata, playlists, audio, captions, thumbnails |
| Encoding & tags | FFmpeg (libmp3lame, ID3v2.3 + ID3v1) | MP3 CBR, cover (attached_pic), tags, lyrics (USLT) |
| Video | yt-dlp merge → MP4; FFmpeg stream copy or libx264 `-preset veryfast` ABR + AAC; `-movflags +faststart` | MP4 with tags; progress via `-progress pipe:1`; cancellable |
| Extra tags | `id3lite.py` (built-in, no dependency) | Real lyrics (USLT) and source URL (WOAS) after FFmpeg; tag repair of earlier saves |
| Concurrency | threads, bounded semaphore (2 jobs), RW-lock around yt-dlp | Background jobs; safe hot-reload |
| Self-update | `sys.executable -m pip install -U "yt-dlp[default]"` + `importlib` reload | Recover from YouTube changes without restart |

## 4. Per-item pipeline (`jobs.JobStore._save_one`)

Settings are read when a job starts; before each song the live options (`settings.LIVE_KEYS`) are re-read, so changes apply from the next song. The save folder stays fixed for the job.

1. `extract_info` (metadata) → reject live/premiere/over-length.
2. Download to a private temp dir (progress hook → UI; checks Cancel):
   - MP3 only → `bestaudio/best`
   - MP4, original → `bv*[vcodec^=avc1]+ba[ext=m4a]/bv*[ext=mp4]+ba/bv*+ba/b`, merged to MP4 (H.264 preferred for playback compatibility)
   - MP4, chosen bitrate → `bv*+ba/b` (best source, re-encoded later)
3. Cover (always): `cover_candidates()` best-first until one downloads → FFmpeg → `cover.jpg`; embedded in the MP3/MP4, saved as `<title>.jpg` only if the option is on.
4. Lyrics: `pick_caption_track` (creator captions in video language/English → any creator captions → auto-captions `*-orig` / video language / English; never a machine translation) → WebVTT → `vtt_to_text` (removes timing, markup, `[Music]`, rolling duplicates).
5. MP4 (if selected): FFmpeg `-c copy` remux with tags, or libx264 at `video_bitrate` (maxrate 1.5×, bufsize 2×, yuv420p) + AAC at the audio bitrate. Progress % from `-progress pipe:1`; Cancel kills FFmpeg.
   MP3 (if selected): FFmpeg pass from the downloaded file (audio or MP4): MP3 at chosen bitrate, all tags, cover, `-map_metadata -1`.
6. `id3lite` adds the real lyrics frame (USLT) and the video link (WOAS); FFmpeg's ignored `TXXX:USLT` copy is dropped. No comment is written.
7. Under a save lock: choose a stem free for `.mp3`, `.mp4`, `.jpg` and `-lyric.txt` → move/copy into the save folder (or playlist subfolder). Lyrics written UTF-8 with BOM (Notepad-friendly).
8. Temp dir always deleted.

Playlist job = resolve playlist (flat, max 300, skip private/deleted) → run the pipeline per song sequentially → per-song status; failures don't stop the playlist.

## 5. Self-healing policy (`jobs.with_self_healing`)

```
attempt 1 fails ──(permanent error?)──yes──▶ report, no retry
        │ no
        ▼ wait 2 s
attempt 2 fails ──▶ YtDlpManager.update()   (cooldown 10 min, timeout 5 min)
                        ├ waits for other yt-dlp users to finish (RW lock)
                        ├ runs  <venv python> -m pip install -U "yt-dlp[default]"
                        └ purges yt_dlp* from sys.modules, re-imports
                    ──ok──▶ attempt 3 ──▶ success or report
```
Permanent errors (no retry/update): private, unavailable, removed, members-only, age-restricted, copyright, region-blocked, live/premiere, too long. Applies to song saves, playlist resolution and lookups. Manual trigger: `POST /api/update-ytdlp` (cooldown 60 s).

## 6. API

| Method & path | Body | Response |
|---|---|---|
| `GET /api/health` | — | `{yt_dlp, yt_dlp_version, ffmpeg, js_runtime, save_dir, last_update}` |
| `GET /api/settings` | — | `{settings, defaults, choices}` |
| `POST /api/settings` | any subset of `{save_dir, format, bitrate, video_bitrate, author, lyrics, cover, subfolder, autosave}` | `{settings}` or `400 {error}` |
| `POST /api/settings/reset` | `{}` | `{settings}` (defaults) |
| `POST /api/pick-folder` | `{}` | `{path}` (null if cancelled) |
| `POST /api/info` | `{url}` | video: `{type:"video", video_id, list_id, title, uploader, duration, chapters[{start,end,title}], filename, notes}` · playlist: `{type:"playlist", list_id, video_id, start_index, title, uploader, count, entries[≤50], folder, notes}` |
| `POST /api/download` | `{url}` (options come from saved settings) | `202 {job_id}` |
| `POST /api/tracks/parse` | `{text}` | `{tracks[{start,end,title}], video_id}` |
| `POST /api/tracks/status` | `{url, tracks[]}` | `{has_mp3, saved[]}` |
| `POST /api/tracks/save` | `{url, tracks[], only?}` | `202 {job_id}` — split all, or one chapter; `409` if splitting without a saved MP3 |
| `GET /api/jobs/<id>` | — | `{status, mode, title, total, index, phase, progress, saved, failed, out_dir, notes[], items[{title,status,filename,path,files[],warnings[],error}], error?}` |
| `POST /api/jobs/<id>/cancel` | `{}` | `{ok}` |
| `POST /api/update-ytdlp` | `{}` | `{ok, message, version}` |
| `POST /api/fix-songs` | `{}` | `{scanned, covered, cleared, lyrics, no_cover, skipped}` |
| `POST /api/repair-permissions` | `{}` | `{fixed}` — number of files whose permissions were reset |
| `POST /api/client-error` | `{where, message}` | `{ok}` — page-side error (player/script) written to `Music2Listen.log` |
| `POST /api/ping` | `{}` | `{ok}` — sent every 20 s by each open window |
| `POST /api/shutdown` | `{force?}` | `{ok}`; `409` while saving unless forced — used by a newer copy to replace an older one |
| `GET /manifest.webmanifest` | — | web app manifest (name, icons 192/512) |

Job status: `queued → running (phase: preparing|downloading|encoding video|converting|splitting) → done | error | cancelled`.
All POSTs require `Content-Type: application/json`; errors are `{error}`.

## 7. Safety & security controls

| Risk | Control |
|---|---|
| Network access to the app | Binds to 127.0.0.1 |
| CSRF from websites | JSON-only POST (forces CORS preflight, never approved) + local `Origin` check |
| DNS rebinding | `Host` must be 127.0.0.1/localhost |
| SSRF / arbitrary sites | Only YouTube hosts; only regex-checked video/playlist IDs are used, in rebuilt canonical URLs |
| Runaway playlists | Mixes (RD…) and private lists rejected; max 300 songs; sequential; Cancel |
| Command injection | yt-dlp via Python API; FFmpeg and pip via argument lists (no shell); pip target fixed to `yt-dlp[default]` |
| Update loops | Retry only non-permanent errors; auto-update ≤ once / 10 min; 5-min timeout; RW lock prevents reloading under active downloads |
| Bad input values | Every setting validated server-side: format/bitrate whitelists, booleans typed, author cleaned (≤ 100 chars) |
| Save-folder abuse | Settings API is local-only + CSRF-guarded; folder must be absolute, existing (or one new level), writable; re-checked before each job; downloads never take a path from the request |
| Long video encodes | 4 h FFmpeg cap, Cancel kills the encoder, `-preset veryfast` |
| Path traversal / bad names | Sanitized titles (illegal/control chars, reserved names, length); fixed output dirs |
| Overwrites | Unique stem across `.mp3`/`.jpg`/`-lyric.txt` under a lock |
| Oversized downloads | Cover ≤ 10 MB, captions ≤ 5 MB, video ≤ 6 h, request ≤ 64 KB |
| XSS from titles/captions | UI uses `textContent` only; strict CSP; no inline script |
| Leftovers | Temp dirs always removed; finished jobs purged after 1 h |
| File permissions (Windows) | `tempfile.mkdtemp()` uses mode 0o700, which on Python ≥ 3.13 applies an owner-only ACL (SYSTEM, Administrators, OWNER RIGHTS) that moved files keep → iTunes "no permission". Fix: `make_work_dir()` uses `%TEMP%\Music2Listen\<uuid>` with default mode; `place_file()` copies into the destination (new file inherits the folder's ACL) then deletes the temp copy |
| Repairing affected files | `desktop.repair_permissions()` (hidden PowerShell via `-EncodedCommand`): in the save folder and Downloads (+1 subfolder level), media/lyric/image files whose DACL holds exactly SY + BA + OW are reset with `icacls /reset` to inherit normal permissions. Runs in the background at every app start and from **Options → Repair file permissions** |

## 8. File layout

```
music2listen/
├── app.py          Flask routes, request guard, input parsing
├── config.py       defaults & limits (env-overridable)
├── settings.py     user settings: validate, load/save settings.json, folder picker
├── urls.py         URL/ID validation, file-name sanitizing, unique names
├── jobs.py         JobStore, per-song pipeline, self-healing retry
├── updater.py      YtDlpManager: RW lock, pip upgrade, hot reload
├── captions.py     caption track choice, WebVTT → text
├── desktop.py      app window (Edge/Chrome --app), idle exit, log redirect, message box
├── id3lite.py      minimal ID3v2.3 reader/writer (USLT, WOAS, APIC, drop COMM)
├── library.py      'Update saved songs': add missing art, fix lyrics, clear comments
├── logbook.py      Music2Listen.log: timestamped operation errors (T3)
├── media.py        cover fetch, FFmpeg runner (progress/cancel), MP3 + MP4 creation, tags
├── tracks.py       track-list parsing, saved-MP3 lookup, cutting tracks/chapters (M1–M3)
├── static/         index.html, app.js, tracks.js, style.css
├── requirements.txt  flask, yt-dlp[default]
├── Setup.cmd       Windows installer entry point
├── installer/      Music2Listen.iss (Setup.exe), install.ps1, uninstall.ps1, music2listen.ico,
│                   wizard-*.bmp, icon SVG sources
├── dist/           built Music2Listen-Setup-<version>.exe
├── run.bat / run.sh  manual start (dev / macOS / Linux)
├── README.md
└── ARCHITECTURE.md
```

## 9. Windows installer & packaging

```
Music2Listen-Setup.zip
├── Setup.cmd                 double-click entry point (powershell -ExecutionPolicy Bypass, this process only)
├── installer/
│   ├── install.ps1           installer logic
│   ├── uninstall.ps1         copied into the install folder
│   ├── music2listen.ico      16,24,32,48,64,128,256 px
│   └── icon.svg, icon-small.svg   icon sources
└── app files (app.py, *.py, static/, requirements.txt, docs)
```

| Step | What install.ps1 does |
|---|---|
| 1. Detect | Python ≥ 3.10 with venv (`py -3`, `python`, common folders; ignores the Microsoft Store alias), `ffmpeg`, `deno`, `winget` |
| 2. Install missing | Shows the list + license notice, asks Y/N, then `winget install --id <id> --exact --silent --scope user` (retries without `--scope user`). IDs: `Python.Python.3.13`, `Gyan.FFmpeg`, `DenoLand.Deno`. No winget → opens official download pages |
| 3. Refresh PATH | Re-reads Machine + User PATH and the winget Links folder in-session |
| 4. Stop old copies | Stops python processes from the install folder; finds any `python … app.py` listening on port 5000 (e.g. an old run.bat window) and stops it after asking |
| 5. Copy | App files → `%LOCALAPPDATA%\Programs\Music2Listen` (per-user, no admin); `Unblock-File`; keeps existing `settings.json`, migrates one from the source folder |
| 6. Python env | `.venv` (recreated if broken) + `pip install -U -r requirements.txt` |
| 7. Shortcuts | Start Menu (app + uninstall) and Desktop → `.venv\Scripts\pythonw.exe app.py --window`, Music2Listen icon |
| 8. Register | `HKCU\…\Uninstall\Music2Listen` (name, version, publisher, icon, size, uninstall command) → appears in Settings → Apps |

Runtime support for installed use (`app.py --window`, launched by the shortcuts with `pythonw.exe`):
- **Own window**: `desktop.open_app_window()` starts Edge (or Chrome) with `--app=http://localhost:5000` (`config.PAGE_HOST`) and a private profile in `%LOCALAPPDATA%\Music2Listen\window` → a standalone window and taskbar button using the app icon (favicon + web manifest). Falls back to the default browser.
- **No console**: stdout/stderr go to `Music2Listen.log` in the install folder, alongside the error log (trimmed at 1 MB).
- **No pop-up windows**: in windowless mode Windows would open a console for each console program; `hide_child_consoles()` wraps `subprocess.Popen` to add `CREATE_NO_WINDOW` (unless a caller explicitly asks for a new/detached console).
- **Lifecycle**: each window pings `/api/ping` every 20 s; a watchdog exits the server when no ping for 180 s (minimized windows are throttled) and no job is queued/running; 120 s grace at startup.
- **Single instance, version-aware**: same version already running → just open another window; older copy → `POST /api/shutdown` then start; very old copies (v1, no shutdown endpoint) → a Windows message box says to close the old console window. The installer also stops any `python … app.py` holding port 5000 (after asking).
- `refresh_windows_path()` merges registry PATH + winget Links so tools installed moments ago are found without signing out.
- All responses are `Cache-Control: no-store` and assets carry `?v=<version>`, so an update never shows a stale page.

Uninstall (`uninstall.ps1`): confirms, stops the app, removes shortcuts, registry entry and only the expected `%LOCALAPPDATA%\Programs\Music2Listen` folder (path check). Downloads and shared tools are kept.

Safety: no admin rights; nothing installed without an explicit Y (or `-Yes`); packages only from winget's official sources; execution-policy bypass limited to the Setup process; full transcript in `%TEMP%\Music2Listen-install.log`.

## 9b. Setup.exe (Inno Setup)

| Part | How |
|---|---|
| Tool | Inno Setup 6.3+ (`Compil32.exe` GUI → Ctrl+F9, or `ISCC.exe`) |
| Identity | Fixed `AppId {269C31B1-BD4A-414F-8F6D-108E15793AAF}` → upgrades replace in place; version 4.2.0, publisher Code4Food |
| Scope | `PrivilegesRequired=lowest`, `{autopf}` = `%LOCALAPPDATA%\Programs\Music2Listen`; Windows 10+ |
| Look | Modern wizard, Music2Listen icon, side banner + corner image generated from the icon (`wizard-*.bmp`, 100 % and 200 % sizes) |
| Tasks | `installdeps` (checked: install missing Python/FFmpeg/Deno with winget — consent given in the wizard) and `desktopicon` |
| PrepareToInstall | Extracts `install.ps1` to `{tmp}` and runs `-StopOnly` (hidden) to close running copies — the installed one and any old `python … app.py` on port 5000 |
| Files | App `.py`, `static\*`, requirements, docs, icon, `installer\install.ps1` |
| Post-install | `install.ps1 -RuntimeOnly -TargetDir {app} -Yes [-SkipComponents]` (hidden, marquee progress): component check/install + `.venv` + `pip install -r requirements.txt`. Non-zero exit → error box with the log path; the "Launch" checkbox only appears when this succeeded |
| Shortcuts | Start Menu: Music2Listen (`.venv\Scripts\pythonw.exe app.py --window`), Uninstall; optional Desktop |
| Migration | Deletes the script installer's `HKCU\…\Uninstall\Music2Listen` key, `uninstall.ps1` and `Music2Listen.cmd`, so only one Apps entry remains |
| Uninstall | Stops the running app, removes app files, `.venv`, `settings.json`, log, `%LOCALAPPDATA%\Music2Listen` (window profile). Saved media and shared tools are kept |

`install.ps1` modes used by the wizard: `-StopOnly` (close running copies, exit), `-RuntimeOnly` (components + venv in `-TargetDir`, no copy/shortcuts/registry), `-SkipComponents` (never install; Python still required). Without these switches it is the full script installer behind `Setup.cmd`.

## 10. Limitations

- Captions ≠ guaranteed lyrics; auto-captions can be inaccurate or missing.
- Source audio ~128–160 kbps; higher MP3 bitrates preserve but don't add quality.
- Age-restricted / members-only videos need sign-in cookies — not supported by design.
- "Sign in to confirm you're not a bot" is YouTube rate-limiting; updating doesn't fix it.
- The cover is YouTube's thumbnail (the video's main image), not literally the first video frame.
- "Original" MP4 is limited to 1080p because it prefers H.264; re-encoding from the best source gives higher resolutions but takes CPU time.
- Video bitrate is an average target (ABR); simple content may use less.
- The folder picker opens on the computer running the app and may appear behind the browser.
- Setup.exe is not code-signed; Windows SmartScreen may show "Windows protected your PC" when it is downloaded from the internet (More info → Run anyway). Signing needs a code-signing certificate.
