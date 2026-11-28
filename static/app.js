// Music2Listen front end. All text is written with textContent (no innerHTML) to avoid XSS.
"use strict";

const $ = (sel) => document.querySelector(sel);
let player = null, apiReady = false, pendingLoad = null;
let current = null;          // last /api/info result + the URL it came from
let activeJob = null;        // job id being shown

// ---------- helpers ----------
async function api(path, body) {
  const opts = body === undefined ? { method: "GET" }
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const res = await fetch(path, opts);
  let data = {};
  try { data = await res.json(); } catch (_) { /* not JSON */ }
  if (!res.ok) { const e = new Error(data.error || `Request failed (${res.status})`); e.data = data; throw e; }
  return data;
}
function setMsg(el, text, kind = "") { el.textContent = text; el.className = "msg" + (kind ? " " + kind : ""); }
function fmtDuration(sec) {
  if (!sec && sec !== 0) return "";
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = Math.floor(sec % 60);
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s).padStart(2, "0");
}
function li(text, cls) { const el = document.createElement("li"); el.textContent = text; if (cls) el.className = cls; return el; }

// ---------- settings (stored on this computer by the app) ----------
const SETTING_KEYS = ["save_dir", "format", "bitrate", "video_bitrate", "author", "lyrics", "cover", "subfolder", "autosave"];
const BOOL_KEYS = ["lyrics", "cover", "subfolder", "autosave"];
const NUM_KEYS = ["bitrate", "video_bitrate"];
let settings = null;

function fillSettings(s) {
  settings = s;
  for (const k of SETTING_KEYS) {
    const el = $("#opt-" + k);
    if (BOOL_KEYS.includes(k)) el.checked = !!s[k]; else el.value = String(s[k]);
  }
  $("#opt-save_dir").classList.remove("invalid");
  $("#save-dir-label").textContent = s.save_dir;
  syncVideoControls();
}
function fmtLabel(s) {
  const f = { mp3: "MP3", mp4: "MP4", both: "MP3 + MP4" }[s.format];
  const vb = s.format !== "mp3" ? (s.video_bitrate ? `, video ${s.video_bitrate} kbps` : ", original video") : "";
  return `${f} · ${s.bitrate} kbps${vb.replace(",", " ·")}`;
}
function syncVideoControls() {
  $("#opt-video_bitrate").disabled = $("#opt-format").value === "mp3";
}
function readSetting(k) {
  const el = $("#opt-" + k);
  if (BOOL_KEYS.includes(k)) return el.checked;
  if (NUM_KEYS.includes(k)) return Number(el.value);
  return el.value.trim();
}
async function saveSetting(k) {
  const msg = $("#settings-msg");
  try {
    const r = await api("/api/settings", { [k]: readSetting(k) });
    fillSettings(r.settings);
    setMsg(msg, "Saved ✓", "ok");
    setTimeout(() => { if (msg.textContent === "Saved ✓") setMsg(msg, ""); }, 1500);
  } catch (err) {
    if (k === "save_dir") $("#opt-save_dir").classList.add("invalid");
    setMsg(msg, err.message, "error");
  }
}
async function loadSettings() {
  try { fillSettings((await api("/api/settings")).settings); }
  catch (err) { setMsg($("#settings-msg"), "Couldn't load settings: " + err.message, "error"); }
}
// Every change is saved on this computer right away, so it is kept for the next session.
const dirty = new Set();
let authorTimer = null;
SETTING_KEYS.forEach((k) => $("#opt-" + k).addEventListener("change", () => {
  if (k === "format") syncVideoControls();
  dirty.delete(k);
  saveSetting(k);
}));
// Author: save while typing (short pause). The folder is saved when you leave the box or press Enter,
// so half-typed paths are never created as folders.
$("#opt-author").addEventListener("input", () => {
  dirty.add("author");
  clearTimeout(authorTimer);
  authorTimer = setTimeout(() => { dirty.delete("author"); saveSetting("author"); }, 700);
});
$("#opt-save_dir").addEventListener("input", () => dirty.add("save_dir"));
$("#opt-save_dir").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); e.target.blur(); } });
// Window closing with unsaved typing: send it anyway
window.addEventListener("pagehide", () => {
  if (!dirty.size) return;
  const data = {};
  dirty.forEach((k) => { data[k] = readSetting(k); });
  try { navigator.sendBeacon("/api/settings", new Blob([JSON.stringify(data)], { type: "application/json" })); } catch (_) {}
});

$("#repair-btn").addEventListener("click", async () => {
  const btn = $("#repair-btn");
  btn.disabled = true;
  setMsg($("#settings-msg"), "Checking your saved files…");
  try {
    const r = await api("/api/repair-permissions", {});
    setMsg($("#settings-msg"), r.fixed ? `Fixed ${r.fixed} file(s) ✓` : "All files are fine ✓", "ok");
  } catch (err) { setMsg($("#settings-msg"), err.message, "error"); }
  finally { btn.disabled = false; }
});

// ---------- Options tab ----------
function showOptions(open) {
  document.body.classList.toggle("show-options", open);
  $("#options-tab").hidden = !open;
  $("#options-btn").setAttribute("aria-expanded", String(open));
  $("#options-btn").classList.toggle("active", open);
  if (!open && dirty.has("save_dir")) { dirty.delete("save_dir"); saveSetting("save_dir"); }
  window.scrollTo({ top: 0 });
}
$("#options-btn").addEventListener("click", () => showOptions(!document.body.classList.contains("show-options")));
$("#options-done").addEventListener("click", () => showOptions(false));
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && document.body.classList.contains("show-options")) showOptions(false); });

// ---------- URL clear (X) button ----------
function syncClear() { $("#clear-url").hidden = !$("#url").value; }
$("#url").addEventListener("input", syncClear);
$("#clear-url").addEventListener("click", () => {
  $("#url").value = "";
  syncClear();
  setMsg($("#form-msg"), "");
  $("#url").focus();
});
$("#browse-btn").addEventListener("click", async () => {
  const btn = $("#browse-btn");
  btn.disabled = true;
  setMsg($("#settings-msg"), "A folder window opened on your computer (it may be behind the browser)…");
  try {
    const r = await api("/api/pick-folder", {});
    if (r.path) { $("#opt-save_dir").value = r.path; await saveSetting("save_dir"); }
    else setMsg($("#settings-msg"), "");
  } catch (err) { setMsg($("#settings-msg"), err.message, "error"); }
  finally { btn.disabled = false; }
});
$("#dir-reset-btn").addEventListener("click", async () => {
  try {
    const d = (await api("/api/settings")).defaults;
    $("#opt-save_dir").value = d.save_dir;
    await saveSetting("save_dir");
  } catch (err) { setMsg($("#settings-msg"), err.message, "error"); }
});
$("#settings-reset-btn").addEventListener("click", async () => {
  try { fillSettings((await api("/api/settings/reset", {})).settings); setMsg($("#settings-msg"), "Defaults restored ✓", "ok"); }
  catch (err) { setMsg($("#settings-msg"), err.message, "error"); }
});

// ---------- YouTube player ----------
window.onYouTubeIframeAPIReady = () => { apiReady = true; if (pendingLoad) play(pendingLoad); };

function play(info) {
  if (!apiReady) { pendingLoad = info; return; }
  const isList = info.type === "playlist";
  if (player) {
    if (isList) player.loadPlaylist({ list: info.list_id, listType: "playlist", index: info.start_index || 0 });
    else player.loadVideoById(info.video_id);
    return;
  }
  const vars = { autoplay: 1, playsinline: 1, rel: 0, origin: location.origin };
  if (isList) Object.assign(vars, { listType: "playlist", list: info.list_id, index: info.start_index || 0 });
  player = new YT.Player("player", {
    videoId: isList ? undefined : info.video_id,
    playerVars: vars,
    events: {
      onReady: (e) => e.target.playVideo(),
      onError: (e) => {
        const reasons = { 2: "invalid video ID", 5: "HTML5 player error", 100: "video not found or private",
          101: "owner doesn't allow embedding", 150: "owner doesn't allow embedding", 153: "player configuration error" };
        setMsg($("#result"), `Can't play here (${reasons[e.data] || "error " + e.data}). Saving still works.`, "warn");
      },
    },
  });
}

// ---------- health / update ----------
async function checkHealth() {
  try {
    const h = await api("/api/health");
    $("#ver").textContent = h.yt_dlp_version || "not installed";
    if (h.version) $("#app-ver").textContent = h.version;
    const problems = [];
    if (!h.yt_dlp) problems.push("yt-dlp is not installed");
    if (!h.ffmpeg) problems.push("ffmpeg is not installed");
    if (!h.js_runtime) problems.push("Deno is not installed — some YouTube downloads may fail");
    const b = $("#health");
    b.hidden = !problems.length;
    b.textContent = problems.length ? "Setup check: " + problems.join("; ") + ". See README." : "";
  } catch (_) { /* reported on use */ }
}

$("#update-btn").addEventListener("click", async () => {
  const btn = $("#update-btn");
  btn.disabled = true; btn.textContent = "Updating…";
  try { const r = await api("/api/update-ytdlp", {}); alertNote(r.message); }
  catch (err) { alertNote(err.message); }
  finally { btn.disabled = false; btn.textContent = "Update yt-dlp"; checkHealth(); }
});
function alertNote(text) { $("#video-section").hidden = false; $("#notes").appendChild(li(text)); }

// ---------- load ----------
async function loadInfo(url) {
  const btn = $("#load-btn");
  btn.disabled = true;
  setMsg($("#form-msg"), "Looking up…");
  try {
    const info = await api("/api/info", { url });
    current = { ...info, url };
    showInfo(info);
    setMsg($("#form-msg"), "");
    play(info);
    if (settings && settings.autosave) {
      if (activeJob) setMsg($("#result"), "A save is still running — click Save when it finishes.", "warn");
      else startSave();
    }
  } catch (err) {
    setMsg($("#form-msg"), err.message, "error");
  } finally {
    btn.disabled = false;
    if (current && current.notes && current.notes.length) checkHealth();
  }
}

function saveWhat() {
  return settings ? { mp3: "MP3", mp4: "MP4", both: "MP3 + MP4" }[settings.format] : "MP3";
}

function showInfo(info) {
  const isList = info.type === "playlist";
  $("#title").textContent = info.title || "(untitled)";
  $("#details").textContent = isList
    ? ["Playlist", info.uploader, `${info.count} videos`].filter(Boolean).join(" · ")
    : [info.uploader, fmtDuration(info.duration)].filter(Boolean).join(" · ");
  $("#save-btn").textContent = info.type === "playlist" ? `Save all ${info.count}` : `Save ${saveWhat()}`;
  (info.notes || []).forEach((n) => $("#notes").appendChild(li(n)));
  $("#video-section").hidden = false;
}

$("#url-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  $("#notes").replaceChildren(); $("#items").replaceChildren(); setMsg($("#result"), "");
  $("#progress-wrap").hidden = true;
  loadInfo($("#url").value.trim());
});

// ---------- save ----------
$("#save-btn").addEventListener("click", () => startSave());
$("#cancel-btn").addEventListener("click", async () => {
  if (!activeJob) return;
  $("#cancel-btn").disabled = true;
  try { await api(`/api/jobs/${activeJob}/cancel`, {}); } catch (_) {}
});

async function startSave() {
  if (!current || activeJob) return;
  $("#save-btn").disabled = true;
  $("#cancel-btn").hidden = false; $("#cancel-btn").disabled = false;
  $("#items").replaceChildren();
  setMsg($("#result"), "");
  $("#progress-wrap").hidden = false;
  updateProgress(0, "Starting…");
  try {
    const { job_id } = await api("/api/download", { url: current.url });
    activeJob = job_id;
    await pollJob(job_id);
  } catch (err) {
    $("#progress-wrap").hidden = true;
    setMsg($("#result"), err.message, "error");
  } finally {
    activeJob = null;
    $("#save-btn").disabled = false;
    $("#cancel-btn").hidden = true;
    checkHealth();
  }
}

function updateProgress(pct, text) {
  $("#progress-bar").style.width = Math.max(0, Math.min(100, pct)) + "%";
  $("#progress-text").textContent = text;
}

function renderJob(job) {
  // notes (e.g. auto-update messages)
  const notes = $("#notes");
  while (notes.children.length < job.notes.length) notes.appendChild(li(job.notes[notes.children.length]));
  // items
  const ol = $("#items");
  ol.replaceChildren(...job.items.map((it) => {
    const name = it.title || "…";
    if (it.status === "saved") {
      const extra = (it.files || []).slice(1).join(", ");
      const warn = (it.warnings || []).length ? ` (${it.warnings.join(", ")})` : "";
      return li(`✓ ${it.filename}${extra ? "  + " + extra : ""}${warn}`, "ok");
    }
    if (it.status === "error") return li(`✗ ${name} — ${it.error}`, "error");
    if (it.status === "working") return li(`… ${name}`, "working");
    if (it.status === "cancelled") return li(`– ${name} (cancelled)`, "muted");
    return li(name, "muted");
  }));
  // overall progress
  const total = job.total || 1, done = Math.max(0, (job.index || 1) - 1);
  const overall = job.total > 1 ? ((done + (job.progress || 0) / 100) / total) * 100 : (job.progress || 0);
  const phase = { preparing: "Preparing…", downloading: "Downloading", converting: "Converting…",
                  "encoding video": "Encoding video" }[job.phase] || "";
  const prefix = job.total > 1 ? `Song ${job.index} of ${job.total}: ` : "";
  updateProgress(overall, `${prefix}${phase}${["downloading", "encoding video", "converting"].includes(job.phase) ? " " + (job.progress || 0) + "%" : ""}`);
}

async function pollJob(jobId) {
  for (;;) {
    const job = await api("/api/jobs/" + jobId);
    renderJob(job);
    if (job.status === "done" || job.status === "error" || job.status === "cancelled") {
      $("#progress-wrap").hidden = true;          // the bar only shows while saving
      const where = job.out_dir ? ` in ${job.out_dir}` : "";
      if (job.status === "done") {
        const items = job.items.filter((i) => i.status === "saved");
        const msg = job.total > 1 ? `Saved ${job.saved} of ${job.total} songs${where}.` : "Saved: " + items[0].path;
        setMsg($("#result"), msg + (job.failed ? ` ${job.failed} failed (see list).` : ""), job.failed ? "warn" : "ok");
      } else if (job.status === "cancelled") {
        setMsg($("#result"), `Cancelled. ${job.saved} song(s) saved${where}.`, "warn");
      } else {
        throw new Error(job.error || (job.items[0] && job.items[0].error) || "Save failed");
      }
      return;
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
}

// Tell the app this window is open (the installed app closes itself when no window is open)
const ping = () => fetch("/api/ping", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).catch(() => {});
ping();
setInterval(ping, 20000);

loadSettings();
checkHealth();
