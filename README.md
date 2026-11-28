# Music2Listen

Develop 11/27/2026 - Version 3.3.2

A local web app: paste a YouTube **video or playlist** URL → it plays in the page → each item is saved as **MP3 audio, MP4 video, or both**, with cover art, lyrics and file properties filled in.

Runs entirely on your own computer at `http://127.0.0.1:5000`.

*2026 created by Code4Food - enjoy!*

## Options (click **⚙ Options** at the top right; saved on your computer)

| Setting | Default | Notes |
|---|---|---|
| Save folder | system **Downloads** folder | Type a full path or click **Browse…** (opens a folder window on your computer — it may appear behind the browser). **Downloads** button restores the default. A missing folder is created if its parent exists. |
| Playlist folder | on | Creates `<save folder>\<Playlist name>\` for all files from a playlist |
| Save as | MP3 audio | MP3 · MP4 video · MP3 + MP4 |
| MP3 / audio bitrate | 192 kbps | 192 · 224 · 256 · 320 (project rule: at least 192). Also used for the MP4's audio when re-encoding. |
| Video bitrate (MP4) | Original | **Original** = YouTube's own video, no re-encoding (fast, best quality, H.264 up to 1080p for compatibility). Or 1,000 / 2,500 / 5,000 / 8,000 / 12,000 kbps = re-encode to H.264 at that target (slower; uses CPU). |
| Author | Code4Food | Written into file properties |
| Save lyrics | on | `<title>-lyric.txt` from the video's captions (also embedded in the MP3) |
| Save cover image | on | `<title>.jpg` from the video's main image (also embedded in the MP3) |
| Auto-save | on | Saving starts as soon as a video/playlist loads |

Options are saved the moment you change them (typed text after a short pause or when you leave the box) and stored in `settings.json` in the app folder (`%LOCALAPPDATA%\\Programs\\Music2Listen` when installed). **Reset all to defaults** clears them.

## What gets saved (per video)

| File | When |
|---|---|
| `<title>.mp3` | Save as MP3 or MP3 + MP4 |
| `<title>.mp4` | Save as MP4 or MP3 + MP4 |
| `<title>.jpg` | Save cover image on |
| `<title>-lyric.txt` | Save lyrics on and the video has captions |

**MP3 properties** (right-click → Properties → Details): Title · Contributing artists & Album artist = Author · Album = playlist or channel · Year = today · # = track number · Publisher = channel · Encoded by = Music2Listen · Comments = source link · Lyrics and cover embedded.
**MP4 properties**: Title, Artist/Album artist = Author, Album, Year = today, Track, Comment, Lyrics.

If a file name already exists, a number is added (`Song (1).mp3`) — nothing is overwritten.

## 1. Install (Windows 10/11)

Run **Music2Listen-Setup-3.3.2.exe** (in `dist\`) — a standard Windows setup wizard:

1. **Welcome → Install folder** (default `%LOCALAPPDATA%\Programs\Music2Listen`, no administrator rights needed).
2. **Additional tasks**
   - *Download and install missing components (Python, FFmpeg, Deno)* — checked by default; uses **winget** and their official sources (you accept their licenses).
   - *Create a desktop shortcut*.
3. **Install** — copies the app, then checks components and sets up the app's Python packages (progress bar keeps moving; first time can take a few minutes). Any running Music2Listen is closed first.
4. **Finish** — tick *Launch Music2Listen*.

You get Start Menu entries (**Music2Listen**, **Uninstall Music2Listen**), an optional Desktop icon and an entry in **Settings → Apps** (standard uninstall). Running a newer Setup upgrades in place and keeps your options. Uninstalling removes the app and its Python environment; your saved music is never touched, and Python/FFmpeg/Deno stay installed. If component setup fails, Setup shows where the log is (`%TEMP%\Music2Listen-install.log`).

Silent install: `Music2Listen-Setup-3.3.2.exe /SILENT` (or `/VERYSILENT`; add `/TASKS="installdeps"` to choose tasks).

**Alternative (script installer):** `Setup.cmd` does the same from a Command Prompt, with Y/N questions in the console.

**Building the installer:** open `installer\Music2Listen.iss` in Inno Setup Compiler (6.3+) and press **Ctrl+F9**, or run `ISCC.exe installer\Music2Listen.iss`. Output: `dist\Music2Listen-Setup-<version>.exe`. When releasing a new version, update the version in `config.py`, `installer\install.ps1` and `installer\Music2Listen.iss`.

## 2. Start the app

Click the **Music2Listen** icon (Start Menu or Desktop; right-click → *Pin to taskbar* if you like). It opens in **its own window** with the Music2Listen icon — no browser tabs and no console window. Clicking the icon again opens another window. Closing the window stops the app (it waits until any saving has finished). If an older copy is still running, it is replaced automatically, or you're told which window to close.

macOS / Linux / manual: install Python, FFmpeg and Deno, then `./run.sh` (or `run.bat` on Windows).

## 3. Use it

1. Optionally click **⚙ Options** (top right) to open the Options tab; **Done** (or Esc) returns. Every change is saved immediately and kept for the next session. The bottom of the Options tab shows the save folder, app and yt-dlp versions, and the **Update yt-dlp** link.
2. Paste any YouTube link (the **×** in the box clears the old one) and click **Load & play** — the app sorts it out: a playlist link (or a video link that includes `&list=…`) saves the whole playlist, starting playback at that video; a plain video link saves just that video. Auto "Mix" lists (`list=RD…`), Watch later and Liked are treated as the single video.
3. While saving, a progress bar shows each item (Downloading → Encoding video → Converting); it disappears when done. **Cancel** stops after/inside the current step.

## Self-healing when YouTube changes

If an item fails twice for a reason an update could fix, the app automatically runs `pip install -U "yt-dlp[default]"` in its own environment, reloads yt-dlp without restarting, and tries once more (at most once per 10 minutes). **Options → Update yt-dlp** does it on demand.

## Advanced (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `M2L_DOWNLOAD_DIR` | `~/Downloads` | default save folder (before Settings change it) |
| `M2L_AUTHOR` | `Code4Food` | default author |
| `M2L_SETTINGS` | `settings.json` in app folder | settings file location |
| `M2L_PORT` | `5000` | local port |
| `M2L_MAX_DURATION` | `10800` | longest video allowed (seconds) |
| `M2L_MAX_PLAYLIST` | `300` | most items from one playlist |
| `M2L_OPEN_BROWSER` | `1` | `0` = don't auto-open the browser |

## Troubleshooting

- **"Save folder problem"** — the saved folder was removed or is read-only; pick another in Options.
- **Browse… does nothing visible** — the folder window may be behind the browser; check the taskbar. If unavailable, type the path.
- **Video encoding is slow** — choose *Original* video bitrate (no re-encoding).
- **"Sign in to confirm you're not a bot"** — YouTube rate-limiting; wait a while.
- **"no captions available"** — the video has no captions; other files are still saved.
- **iTunes (or another app) says "no permission to open" an MP3** — fixed in 3.3.1. Files saved by earlier versions running on Python 3.13+ got owner-only Windows permissions. The app repairs them automatically each time it starts (save folder and Downloads, plus one level of subfolders); **Options → Repair file permissions** does it on demand.
- **Black FFmpeg windows popping up** — fixed in 3.3: all helper programs run hidden.

## Notes

- Bitrate choices are targets: H.264 uses less on very simple video; YouTube's source audio is ~128–160 kbps, so higher audio bitrates preserve but can't add quality.
- "Original" MP4 prefers H.264 (max 1080p on YouTube) so it plays on Windows without extra codecs.
- Captions may be auto-generated and aren't always real lyrics.
- Only save content you own or have permission to download; downloading may be against YouTube's Terms of Service for some content.

The icon (an ear with music notes flying into it) is original artwork; sources are in `installer/icon.svg`.

See **ARCHITECTURE.md** for the design and technology.
