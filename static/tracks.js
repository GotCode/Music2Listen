// Media Tracks, Split Song Track and Download Chapters (4.2). Uses the helpers in app.js.
"use strict";

const trackTexts = new Map();      // video id -> pasted text (kept while the app is open)
let pasted = [];                   // tracks read from the Media Tracks box
let trackInfo = { key: "", has_mp3: false, saved: [] };   // what is on disk for the shown list
let parseTimer = null, parseSeq = 0, statusSeq = 0;
const chapterQueue = [];
const chapterState = new Map();    // "video|start|title" -> { text, cls }
let chapterBusy = false;

const videoId = () => (current && current.type === "video" ? current.video_id : null);
// The pasted Media Tracks win; without them, the video's own YouTube chapters are used.
const trackList = () => (!videoId() ? [] : pasted.length ? pasted : current.chapters || []);
const trackSource = () => (pasted.length ? "Media Tracks" : "YouTube chapters");
const trackKey = (vid, t) => `${vid}|${t.start}|${t.title}`;
const listKey = () => JSON.stringify([videoId(), trackList().map((t) => [t.start, t.title])]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function span(cls, text) { const el = document.createElement("span"); el.className = cls; el.textContent = text; return el; }

// ---------- what is on disk ----------
async function refreshStatus() {
  const seq = ++statusSeq, key = listKey(), list = trackList();
  if (list.length) {
    try {
      const r = await api("/api/tracks/status", { url: current.url, tracks: list });
      if (seq !== statusSeq) return;
      trackInfo = { key, has_mp3: r.has_mp3, saved: r.saved };
    } catch (err) { setMsg($("#chapters-msg"), err.message, "error"); }
  }
  renderTrackTools();
}

function renderTrackTools() {
  const list = trackList(), fresh = trackInfo.key === listKey();
  const hasMp3 = fresh && trackInfo.has_mp3;
  const btn = $("#split-btn");
  btn.disabled = !list.length || !hasMp3 || !!activeJob || chapterBusy;
  $("#split-hint").textContent = !list.length ? "To split: paste the track times in Media Tracks."
    : !hasMp3 ? "To split: save the MP3 first."
    : `Splits the saved MP3 into ${list.length} songs (${trackSource()}).`;
  renderChapters();
}

// ---------- Media Tracks ----------
function renderPreview() {
  $("#tracks-preview").replaceChildren(...pasted.map((t) => li(`${fmtDuration(t.start)}  ${t.title}`)));
}

async function parseTracks() {
  const seq = ++parseSeq, vid = videoId(), text = $("#tracks-text").value;
  const msg = $("#tracks-msg");
  try {
    const r = text.trim() ? await api("/api/tracks/parse", { text }) : { tracks: [], video_id: null };
    if (seq !== parseSeq || vid !== videoId()) return;
    pasted = r.tracks;
    renderPreview();
    if (!text.trim()) setMsg(msg, "");
    else if (!pasted.length) setMsg(msg, "No track times found. Use one time per track, e.g. 03:28 Song name.", "warn");
    else if (r.video_id && r.video_id !== vid) setMsg(msg, `${pasted.length} tracks found, but these links are for a different video than the one loaded.`, "warn");
    else setMsg(msg, `${pasted.length} tracks found.`, "ok");
    await refreshStatus();
  } catch (err) { setMsg(msg, err.message, "error"); }
}

$("#tracks-text").addEventListener("input", () => {
  trackTexts.set(videoId(), $("#tracks-text").value);
  clearTimeout(parseTimer);
  pasted = [];                      // never split with a list that is being edited
  renderPreview();
  renderTrackTools();
  parseTimer = setTimeout(parseTracks, 400);
});

function togglePanel(panel, btn, open) {
  panel.hidden = !open;
  btn.setAttribute("aria-expanded", String(open));
}
$("#tracks-btn").addEventListener("click", () => {
  const panel = $("#tracks-panel");
  togglePanel(panel, $("#tracks-btn"), panel.hidden);
  if (!panel.hidden) $("#tracks-text").focus();
});
$("#chapters-btn").addEventListener("click", () => {
  const panel = $("#chapters-panel");
  togglePanel(panel, $("#chapters-btn"), panel.hidden);
  if (!panel.hidden) { setMsg($("#chapters-msg"), ""); refreshStatus(); }
});

// ---------- Split Song Track ----------
$("#split-btn").addEventListener("click", async () => {
  const list = trackList();
  if (!list.length || activeJob) return;
  $("#save-btn").disabled = true;
  $("#split-btn").disabled = true;
  activeJob = "starting";
  $("#cancel-btn").hidden = false; $("#cancel-btn").disabled = false;
  $("#items").replaceChildren();
  setMsg($("#result"), "");
  $("#progress-wrap").hidden = false;
  updateProgress(0, "Splitting…");
  try {
    const { job_id } = await api("/api/tracks/save", { url: current.url, tracks: list });
    activeJob = job_id;
    await pollJob(job_id);
  } catch (err) {
    $("#progress-wrap").hidden = true;
    setMsg($("#result"), err.message, "error");
  } finally {
    activeJob = null;
    $("#save-btn").disabled = false;
    refreshSaveBtn();
    $("#cancel-btn").hidden = true;
    refreshStatus();
  }
});

// ---------- chapters ----------
function renderChapters() {
  const list = trackList(), vid = videoId(), fresh = trackInfo.key === listKey();
  $("#chapters-source").textContent = list.length ? `${list.length} · ${trackSource()}` : "";
  $("#chapters-empty").hidden = !!list.length;
  const total = (current && current.duration) || 0;
  const focused = document.activeElement && document.activeElement.dataset.index;
  $("#chapters").replaceChildren(...list.map((t, i) => {
    const row = document.createElement("li"), btn = document.createElement("button");
    btn.type = "button";
    btn.className = "song";
    btn.dataset.index = String(i);
    const state = chapterState.get(trackKey(vid, t));
    const saved = fresh && trackInfo.saved[i];
    const end = t.end || total;
    btn.append(span("num", fmtDuration(t.start)), span("name", t.title),
      span("dur", end > t.start ? fmtDuration(end - t.start) : ""),
      span("state " + (saved ? "ok" : state ? state.cls : ""), saved ? "✓ Saved" : state ? state.text : "⬇"));
    if (saved) btn.classList.add("saved");
    btn.title = saved ? "Saved already. Click to play." : "Play and download this chapter";
    btn.addEventListener("click", () => pickChapter(i));
    row.appendChild(btn);
    return row;
  }));
  if (focused !== undefined && focused !== null) {
    const again = document.querySelector(`#chapters .song[data-index="${focused}"]`);
    if (again) again.focus({ preventScroll: true });
  }
  highlightChapter();
}

function pickChapter(index) {
  const list = trackList(), t = list[index], vid = videoId();
  if (!t) return;
  if (player && typeof player.seekTo === "function") { player.seekTo(t.start, true); player.playVideo(); }
  const key = trackKey(vid, t), state = chapterState.get(key);
  const saved = trackInfo.key === listKey() && trackInfo.saved[index];
  if (saved || (state && state.cls !== "error")) return;       // already saved or on its way
  chapterState.set(key, { text: "Waiting…", cls: "working" });
  chapterQueue.push({ url: current.url, list, index, key });
  renderChapters();
  runChapterQueue();
}

// Chapters are downloaded one after another, in the order they were clicked.
async function runChapterQueue() {
  if (chapterBusy) return;
  chapterBusy = true;
  renderTrackTools();
  while (chapterQueue.length) {
    const next = chapterQueue.shift();
    const show = (text, cls) => { chapterState.set(next.key, { text, cls }); renderChapters(); };
    try {
      while (activeJob) await sleep(1000);      // a running save gives us the MP3 to cut from
      show("Downloading…", "working");
      const { job_id } = await api("/api/tracks/save", { url: next.url, tracks: next.list, only: next.index });
      let job;
      for (;;) {
        job = await api("/api/jobs/" + job_id);
        if (["done", "error", "cancelled"].includes(job.status)) break;
        if (job.phase === "downloading" && job.progress) show(`Downloading ${Math.round(job.progress)}%`, "working");
        await sleep(700);
      }
      const item = job.items[0] || {};
      if (job.status !== "done") throw new Error(item.error || job.error || "Save failed");
      chapterState.delete(next.key);
      setMsg($("#chapters-msg"), "Saved: " + item.path, "ok");
    } catch (err) {
      show("✗ Retry", "error");
      setMsg($("#chapters-msg"), err.message, "error");
    }
    await refreshStatus();
  }
  chapterBusy = false;
  renderTrackTools();
}

// Mark the chapter that is playing
function highlightChapter() {
  if ($("#chapters-panel").hidden || !videoId() || currentVideoId() !== videoId()) return;
  let now;
  try { now = player.getCurrentTime(); } catch (_) { return; }
  let playing = -1;
  trackList().forEach((t, i) => { if (t.start <= now + 0.5) playing = i; });
  document.querySelectorAll("#chapters .song").forEach((b, i) => {
    b.classList.toggle("playing", i === playing);
    b.setAttribute("aria-current", i === playing ? "true" : "false");
  });
}
setInterval(highlightChapter, 1000);

// ---------- called by app.js when a link is loaded ----------
function showTrackTools(info) {
  const isVideo = info.type === "video";
  clearTimeout(parseTimer);
  $("#track-tools").hidden = !isVideo;
  togglePanel($("#tracks-panel"), $("#tracks-btn"), false);
  togglePanel($("#chapters-panel"), $("#chapters-btn"), false);
  pasted = [];
  trackInfo = { key: "", has_mp3: false, saved: [] };
  $("#tracks-text").value = (isVideo && trackTexts.get(info.video_id)) || "";
  setMsg($("#tracks-msg"), "");
  setMsg($("#chapters-msg"), "");
  renderPreview();
  if (!isVideo) return;
  if ($("#tracks-text").value) parseTracks(); else refreshStatus();
}
