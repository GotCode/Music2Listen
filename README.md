# Music2Listen

A local web app: paste a YouTube **video or playlist** URL → it plays in the page → each item is saved as **MP3 audio, MP4 video, or both**, with cover art, lyrics and file properties filled in.

Runs entirely on your own computer at `http://localhost:5000` (the server only listens on this PC, 127.0.0.1).

*Version 4.2.0 - 2026 created by Code4Food - enjoy!*

## Options (click **⚙ Options** at the top right; saved on your computer)

| Setting | Default | Notes |
|---|---|---|
| Save folder | system **Downloads** folder | Type a full path or click **Browse…** (opens a folder window on your computer — it may appear behind the browser). **Use Download Folder** button restores the default. A missing folder is created if its parent exists. |
| Auto create playlist name folder for saved files | on | Creates `<save folder>\<Playlist name>\` for all files from a playlist |
| Save as | MP3 audio | MP3 · MP4 video · MP3 + MP4 |
| MP3 bitrate | 192 kbps | 192 · 224 · 256 · 320 (project rule: at least 192). If YouTube doesn't offer an audio-only stream for a video, the audio is taken from the video's default (as-posted) stream instead |
| Video quality (MP4) | HD (1080p) | SD (360p) · Standard (480p) · High (720p) · HD (1080p) — the best video at or below that resolution, saved as-is (no re-encoding). H.264 is preferred so it plays on Windows without extra codecs. If the chosen quality isn't offered for a video, the video's default (as-posted) quality is saved and the item shows a note |
| Save lyrics | on | `<title>-lyric.txt` from the video's captions (also embedded in the MP3) |
| Save the cover image as an additional file | on | Also save the video's image as `<title>.jpg`. The image is **always** embedded as the MP3/MP4 artwork, whatever this option says |
| Auto-save | on | Saving starts as soon as a video/playlist loads |

Options are saved the moment you change them (typed text after a short pause or when you leave the box) and stored in `settings.json` in the app folder (`%LOCALAPPDATA%\\Programs\\Music2Listen` when installed). **Reset all to defaults** clears them.

## What gets saved (per video)

| File | When |
|---|---|
| `<title>.mp3` | Save as MP3 or MP3 + MP4 |
| `<title>.mp4` | Save as MP4 or MP3 + MP4 |
| `<title>.jpg` | Save cover image on (the artwork is embedded in the MP3/MP4 either way) |
| `<title>-lyric.txt` | Save lyrics on and the video has captions |

**MP3 properties** (right-click → Properties → Details): Title · Contributing artists & Album artist = the video's artist (YouTube Music data) or, if none, the channel name · Album = playlist or channel · Year = today · # = track number · Publisher = channel · Encoded by = Music2Listen · Comments left empty · cover art and lyrics embedded (the video link is stored in the source-URL field, used to add missing art later).
**MP4 properties**: Title, Artist/Album artist = artist or channel, Album, Year = today, Track.

If a file name already exists, a number is added (`Song (1).mp3`) — nothing is overwritten.

## 1. Install (Windows 10/11)

Run **Music2Listen-Setup-4.2.0.exe** (in `dist\`) — a standard Windows setup wizard:

1. **Welcome → Install folder** (default `%LOCALAPPDATA%\Programs\Music2Listen`, no administrator rights needed).
2. **Additional tasks**
   - *Download and install missing components (Python, FFmpeg, Deno)* — checked by default; uses **winget** and their official sources (you accept their licenses).
   - *Create a desktop shortcut*.
3. **Install** — copies the app, then checks components and sets up the app's Python packages (progress bar keeps moving; first time can take a few minutes). Any running Music2Listen is closed first.
4. **Finish** — tick *Launch Music2Listen*.

You get Start Menu entries (**Music2Listen**, **Uninstall Music2Listen**), an optional Desktop icon and an entry in **Settings → Apps** (standard uninstall). Running a newer Setup upgrades in place and keeps your options. Uninstalling removes the app and its Python environment; your saved music is never touched, and Python/FFmpeg/Deno stay installed. If component setup fails, Setup shows where the log is (`%TEMP%\Music2Listen-install.log`).

Silent install: `Music2Listen-Setup-4.2.0.exe /SILENT` (or `/VERYSILENT`; add `/TASKS="installdeps"` to choose tasks).

**Alternative (script installer):** `Setup.cmd` does the same from a Command Prompt, with Y/N questions in the console.

**Building the installer:** open `installer\Music2Listen.iss` in Inno Setup Compiler (6.3+) and press **Ctrl+F9**, or run `ISCC.exe installer\Music2Listen.iss`. Output: `dist\Music2Listen-Setup-<version>.exe`. When releasing a new version, update the version in `config.py`, `installer\install.ps1` and `installer\Music2Listen.iss`.

## 2. Start the app

Click the **Music2Listen** icon (Start Menu or Desktop; right-click → *Pin to taskbar* if you like). It opens in **its own window** with the Music2Listen icon — no browser tabs and no console window. Clicking the icon again opens another window. Closing the window stops the app (it waits until any saving has finished). If an older copy is still running, it is replaced automatically, or you're told which window to close.

macOS / Linux / manual: install Python, FFmpeg and Deno, then `./run.sh` (or `run.bat` on Windows).

## 3. Use it

1. Optionally click **⚙ Options** (top right) to open the Options view. The **Options** button is hidden while it is open; **Done** (or Esc) closes it. Every change is saved immediately and kept for the next session. **Update yt-dlp** is at the bottom of the Options view.
2. Paste any YouTube link (the **×** in the box clears the old one) and click **Load & Play** — the app sorts it out: a playlist link (or a video link that includes `&list=…`) saves the whole playlist, starting playback at that video; a plain video link saves just that video. Auto "Mix" lists (`list=RD…`), Watch later and Liked are treated as the single video.
3. For a playlist, the **Playlist** panel under the player lists every song with its length. The song playing is highlighted ("Playing 3 of 12") and kept in view; **click any song to jump to it**. Private/deleted videos are greyed out. A link that includes a song (`watch?v=…&list=…`) starts at that song.
4. While saving, a progress bar shows each item (Downloading → Encoding video → Converting); it disappears when done. **Cancel** stops after/inside the current step.
5. If a link can't be looked up or played, the app shows **No right to this downloadable media**; the exact reason is written to `Music2Listen.log`.
6. Once everything is saved, the **Save** button turns grey and reads **Saved ✓**, so the same file can't be saved twice. Load a different link, or change **Save as** (MP3 / MP4 / both) in Options, to save again. After a cancel or a failed song the button stays active so you can retry.

## Tracks and chapters (single videos)

For a long video that holds several songs. The buttons are under **Save MP3**.

- **Media Tracks** opens a box where you paste a time and a name for each song. Plain lines (`03:28 Song name`), "Name 03:28" lines and pasted link lists (`[03:28](https://…&t=208s) - Track 2 - Song name`) all work. "Track N -" is left out of the names. The list shown under the box is what will be used; a time with no name is called "Track N". Each song runs to the next time, and the last one to the end of the video.
- **✂ Split Song Track** cuts the MP3 you saved into one MP3 per song. Save the MP3 first. Without a pasted list it uses the video's YouTube chapters.
- **Download Chapters** lists the songs (your pasted list, or else the YouTube chapters). Click one to play it from there and save just that song. Saved songs are marked **✓ Saved**, also the next time you load the video. If the whole MP3 isn't saved yet, the audio is downloaded once and kept in the temporary folder for a day.

The songs are saved as `<song name>.mp3` in `<save folder>\<video title>\` (directly in the save folder if "Auto create playlist name folder" is off), with the video's cover art and artist, the video title as album, and the track number. They are always MP3, cut without re-encoding. The pasted list is forgotten when the app closes, so keep a copy if you want to use it again.

## Testing

`powershell -ExecutionPolicy Bypass -File ci.ps1` runs the local checks (lint, JavaScript syntax, tests). Run it before opening or merging a pull request.

## Self-healing when YouTube changes

If an item fails twice for a reason an update could fix, the app automatically runs `pip install -U "yt-dlp[default]"` in its own environment, reloads yt-dlp without restarting, and tries once more (at most once per 10 minutes). **Options → Update yt-dlp** does it on demand.

## Advanced (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `M2L_DOWNLOAD_DIR` | `~/Downloads` | default save folder (before Settings change it) |
| `M2L_SETTINGS` | `settings.json` in app folder | settings file location |
| `M2L_PORT` | `5000` | local port |
| `M2L_PAGE_HOST` | `localhost` | address the page opens at (YouTube refuses many music videos on `127.0.0.1`) |
| `M2L_MAX_DURATION` | `21600` | longest video allowed (seconds) |
| `M2L_MAX_PLAYLIST` | `300` | most items from one playlist |
| `M2L_OPEN_BROWSER` | `1` | `0` = don't auto-open the browser |

## Troubleshooting

- **Where are the error details?** — every failed operation (lookups, saves, server errors, yt-dlp updates, YouTube player errors) is written with a time stamp to `Music2Listen.log` in the app folder (`D:\Programs\Music2Listen` or wherever you installed it; `%LOCALAPPDATA%\Music2Listen` if that folder can't be written). It is cleared when it passes 1 MB.
- **Music video shows "This video is unavailable" in the player** — fixed in 4.1: YouTube refuses to play many record-label videos in a page at `127.0.0.1`, so the app now opens at `http://localhost:5000` (old `127.0.0.1` bookmarks are redirected).
- **"Save folder problem"** — the saved folder was removed or is read-only; pick another in Options.
- **Browse… does nothing visible** — the folder window may be behind the browser; check the taskbar. If unavailable, type the path.
- **MP4 is lower resolution than expected** — the video may not exist at that quality, or only in a codec Windows can't play without extras; choose a lower quality or check the source.
- **"Sign in to confirm you're not a bot"** — YouTube rate-limiting; wait a while.
- **"no captions available"** — the video has no captions; other files are still saved.
- **iTunes (or another app) says "no permission to open" an MP3** — fixed in 3.3.1. Files saved by earlier versions running on Python 3.13+ got owner-only Windows permissions. The app repairs them automatically each time it starts (save folder and Downloads, plus one level of subfolders); **Options → Repair file permissions** does it on demand.
- **MP3 shows no cover art in iTunes/Explorer** — fixed in 3.4: the app now tries every picture YouTube offers (the largest sizes often don't exist). For songs already saved by 3.x, **Options → Update saved songs** (also runs automatically at start-up) adds the missing art, moves lyrics into the real lyrics field and clears comments. Version 1 files don't store their video link — save those songs again.
- **Changing options during a playlist** — from 3.6, changes (format, bitrates, video quality, lyrics, image file) apply from the next song; the save folder stays the same for that playlist.
- **No artwork when "Save cover image" is off** — fixed in 3.5.2: the video's image is now always embedded; the option only controls the extra `.jpg` file.
- **Playlist doesn't play / clicking a song does nothing** — fixed in 3.5.1 (the player was created without a start song, which YouTube rejects).
- **Black FFmpeg windows popping up** — fixed in 3.3: all helper programs run hidden.

## Notes

- Bitrate choices are targets: H.264 uses less on very simple video; YouTube's source audio is ~128–160 kbps, so higher audio bitrates preserve but can't add quality.
- "Original" MP4 prefers H.264 (max 1080p on YouTube) so it plays on Windows without extra codecs.
- Captions may be auto-generated and aren't always real lyrics.
- Only save content you own or have permission to download; downloading may be against YouTube's Terms of Service for some content.

The icon (an ear with music notes flying into it) is original artwork; sources are in `installer/icon.svg`.

See **ARCHITECTURE.md** for the design and technology.
