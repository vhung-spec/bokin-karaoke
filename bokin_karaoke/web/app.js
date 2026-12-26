// BOKIN Karaoke Studio: the editor page. No framework, no network outside 127.0.0.1.
// Text that comes from files or people only goes into the page as text (textContent, value), never as HTML.
"use strict";

const $ = (id) => document.getElementById(id);
const TOKEN = (() => {
  const m = location.hash.match(/[#&]t=([A-Za-z0-9_\-]+)/);
  if (m) {
    sessionStorage.setItem("bokin-token", m[1]);
    history.replaceState(null, "", location.pathname + location.search);
  }
  return sessionStorage.getItem("bokin-token");
})();

const ROLE_NAMES = { backing: "Nhạc đệm", vocal_guide: "Giọng", mix: "Có giọng", lyrics: "Lời", timing: "Mốc",
  beats: "Phách", background: "Nền", logo: "Logo", sung_lyrics: "Lời Suno đổi chữ" };
const SOURCES = ["backing", "vocal_guide", "mix"];

const S = {
  state: null, key: null, view: null, p: null, rev: null, sel: null, cursor: null, active: "backing", playing: false,
  loop: null, pxPerSec: 120, viewStart: 0, peaks: {}, pending: new Map(), queue: Promise.resolve(), inflight: 0,
  hold: null, drag: null, latency: Number(localStorage.getItem("bokin-latency") || 0), dir: null, release: null,
  rv: { line: null, ab: "a", taps: [], replay: false }, lastAct: {},
};

// --- helpers -----------------------------------------------------------------------------------------------------

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined && v !== false) e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids) if (c !== null && c !== undefined) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return e;
}
function fmt(ms) {
  if (ms === null || ms === undefined || isNaN(ms)) return "–";
  const neg = ms < 0; ms = Math.abs(ms);
  const m = Math.floor(ms / 60000), s = (ms % 60000) / 1000;
  return (neg ? "-" : "") + m + ":" + s.toFixed(3).padStart(6, "0");
}
let toastTimer = null;
function toast(msg, bad = false) {
  const t = $("toast");
  t.textContent = msg; t.className = "show" + (bad ? " bad" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.className = ""; }, bad ? 6000 : 2500);
}
async function api(path, body) {
  const opt = { headers: { "X-Bokin-Token": TOKEN } };
  if (body !== undefined) { opt.method = "POST"; opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  let data = null;
  try { data = await r.json(); } catch (e) { data = { error: "trả lời không đọc được" }; }
  return { ok: r.ok, status: r.status, data };
}
function mediaUrl(path) { return path + (path.includes("?") ? "&" : "?") + "t=" + encodeURIComponent(TOKEN); }
function q(params) { return Object.entries(params).map(([k, v]) => k + "=" + encodeURIComponent(v)).join("&"); }

// --- start --------------------------------------------------------------------------------------------------------

async function start() {
  if (!TOKEN) { $("noToken").hidden = false; return; }
  const r = await api("/api/state");
  if (!r.ok) { $("noToken").hidden = false; return; }
  S.state = r.data;
  const want = sessionStorage.getItem("bokin-open");
  if (want) { const ok = await openProject(want); if (ok) return; }
  showHome();
}

// --- home ---------------------------------------------------------------------------------------------------------

const LISTEN_SHORT = { waiting: "chờ nghe", approved: "đạt", rejected: "chưa đạt", stale: "nghe lại" };

async function showHome() {
  stopAll();
  S.key = null; sessionStorage.removeItem("bokin-open");
  $("editor").hidden = true; $("home").hidden = false;
  $("homeInfo").textContent = "phiên bản " + S.state.version + (S.state.ffmpeg && S.state.ffmpeg.ass_filter ? " · FFmpeg sẵn sàng" : " · CHƯA CÓ FFmpeg có libass");
  const tb = $("projects").querySelector("tbody");
  tb.replaceChildren();
  const r = await api("/api/projects");
  const list = (r.data && r.data.projects) || [];
  $("noProjects").hidden = list.length > 0;
  for (const p of list) {
    const pct = p.tokens ? Math.round(100 * p.timed / p.tokens) + "%" : "–";
    tb.append(el("tr", {}, el("td", { text: p.title || "(chưa đặt tên)" }), el("td", { text: p.folder, class: "path" }),
      el("td", { text: pct + " (" + p.timed + "/" + p.tokens + ")" }), el("td", { text: String(p.revision) }),
      el("td", { text: LISTEN_SHORT[(p.listening || {}).state] || "–", title: (p.listening || {}).text || "" }),
      el("td", {}, el("button", { type: "button", text: "Mở", onclick: () => openProject(p.key) }))));
  }
  const rs = $("rootSel");
  if (!rs.options.length) {
    for (const root of S.state.roots) rs.append(el("option", { value: root.key, text: root.name }));
    for (const t of S.state.templates) { $("newTemplate").append(el("option", { value: t.id, text: t.name + " (" + t.id + ")" })); }
  }
  browse(S.dir || rs.value);
}

async function browse(key) {
  const r = await api("/api/folder?" + q({ key }));
  if (!r.ok) { toast(r.data.error, true); return; }
  const d = r.data; S.dir = d.key; S.release = null;
  $("curDir").textContent = d.key.replace(/^\d+\//, "/");
  $("upDir").disabled = !d.parent;
  $("upDir").onclick = () => d.parent && browse(d.parent);
  $("dirWarn").hidden = !d.warnings.length; $("dirWarn").textContent = d.warnings.join("\n");
  $("readRelease").hidden = !d.is_release; $("releaseInfo").textContent = "";
  const ul = $("dirs"); ul.replaceChildren();
  for (const sub of d.dirs) ul.append(el("li", { text: sub.name, onclick: () => browse(sub.key) }));
  const tb = $("files").querySelector("tbody"); tb.replaceChildren();
  for (const f of d.files) {
    const sel = el("select", { "data-key": f.key });
    sel.append(el("option", { value: "", text: "—" }));
    for (const [role, name] of Object.entries(ROLE_NAMES)) sel.append(el("option", { value: role, text: name }));
    sel.value = f.role || "";
    tb.append(el("tr", {}, el("td", { text: f.rel }), el("td", { text: f.kind, class: "muted" }), el("td", {}, sel)));
  }
}

function chosenFiles() {
  const files = {};
  for (const sel of $("files").querySelectorAll("select")) {
    if (!sel.value) continue;
    if (files[sel.value]) throw new Error("hai tệp cùng làm " + ROLE_NAMES[sel.value] + ": chọn một");
    files[sel.value] = sel.getAttribute("data-key");
  }
  return files;
}

async function readRelease() {
  const r = await api("/api/release", { dir: S.dir });
  if (!r.ok) { toast(r.data.error, true); return; }
  S.release = r.data;
  const roleOf = {}; for (const [role, key] of Object.entries(r.data.roles)) roleOf[key] = role;
  for (const sel of $("files").querySelectorAll("select")) sel.value = roleOf[sel.getAttribute("data-key")] || "";
  $("releaseInfo").textContent = "Bản duyệt: " + (r.data.title || "") + " · " + (r.data.release_id || "") + " · " + (r.data.state || "") +
    ((r.data.problems || []).length ? " · " + r.data.problems.join("; ") : "") + ((r.data.notes || []).length ? " · " + r.data.notes.join("; ") : "");
  if (!$("newTitle").value && r.data.title) $("newTitle").value = r.data.title;
  $("releaseInfo").textContent += " · Bản duyệt chỉ đọc: dự án sẽ lưu ở thư mục karaoke/ của thư mục làm việc.";
}

async function createProject() {
  let files;
  try { files = chosenFiles(); } catch (e) { toast(e.message, true); return; }
  if (S.release) files.release = S.release.dir;
  const title = $("newTitle").value.trim();
  if (!title) { toast("cần tên bài", true); return; }
  if (!files.backing && !files.release) toast("chưa chọn nhạc đệm: lưu nháp được, chưa xuất được");
  $("createMsg").textContent = "Đang tạo (kiểm mã băm, đồng bộ)…";
  const r = await api("/api/create", { dir: S.dir, folder: $("newFolder").value.trim() || title, title, files,
    lyrics_text: files.lyrics ? null : $("newLyrics").value, key_label: $("newKey").value.trim(), template: $("newTemplate").value,
    offset_ms: Number($("newOffset").value || 0), trust: $("newHint").checked ? "hint" : "take" });
  $("createMsg").textContent = "";
  if (!r.ok) { toast(r.data.error || "không tạo được", true); return; }
  const rep = r.data.report || {};
  const msgs = [...(rep.warnings || []), ...(rep.notes || [])];
  if (rep.timing) msgs.unshift("Nhập mốc: " + rep.timing.tokens_with_times + "/" + rep.timing.tokens + " tiếng có mốc");
  if (msgs.length) toast(msgs.slice(0, 6).join("\n"));
  await openProject(r.data.key, r.data);
}

// --- editor: load and show ---------------------------------------------------------------------------------------

async function openProject(key, view) {
  if (!view) {
    const r = await api("/api/project?" + q({ key }));
    if (!r.ok) { toast(r.data.error, true); return false; }
    view = r.data;
  }
  S.key = key; sessionStorage.setItem("bokin-open", key);
  S.rv = { line: null, ab: "a", taps: [], replay: false };
  activity("open");
  S.peaks = {}; S.sel = null; S.cursor = null; S.loop = null; S.pending.clear();
  $("home").hidden = true; $("editor").hidden = false;
  for (const role of SOURCES) {
    const a = $("a_" + role);
    a.pause();
    if (view.media[role]) { a.src = mediaUrl("/media/" + role + "?" + q({ key })); } else { a.removeAttribute("src"); a.load(); }
  }
  S.active = view.media.backing ? "backing" : (view.media.mix ? "mix" : "vocal_guide");
  $("alignSel").replaceChildren(...(S.state.aligners || []).map((a) => el("option", { value: a.id, text: a.name })));
  for (const id of ["expTemplate", "tplSel"]) {
    const sel = $(id); sel.replaceChildren();
    for (const t of view.templates || S.state.templates) sel.append(el("option", { value: t.id, text: t.name + " (" + t.id + ")" + (t.base ? " · mẫu kênh" : "") }));
  }
  setView(view);
  const first = firstUntimed() || allTokens()[0];
  if (first) select(first.id, false);
  drawSources();
  loadPeaks();
  resize();
  return true;
}

function setView(v) {
  S.view = v; S.p = v.project; S.rev = v.project.revision;
  $("songTitle").textContent = S.p.title || "";
  $("undo").disabled = !v.stack.can_undo; $("redo").disabled = !v.stack.can_redo;
  $("undo").title = "Hoàn tác (Ctrl+Z)" + (v.stack.last ? ": " + v.stack.last : "");
  setSave(S.inflight ? "busy" : "ok");
  const ic = $("issueCount");
  ic.textContent = v.errors ? v.errors + " lỗi chặn · " + v.warnings + " cần nghe" : (v.warnings ? v.warnings + " cần nghe" : "đủ để xuất");
  ic.className = "pill " + (v.errors ? "bad" : "ok");
  for (const n of v.notes || []) toast(n);
  if (document.activeElement !== $("tplSel")) $("tplSel").value = v.template;
  drawLines(); drawToken(); drawIssues(); drawStatus(); drawReview();
}

function drawStatus() {
  const st = S.view.status; if (!st) return;
  $("stTech").textContent = st.technical.text; $("stTech").className = st.technical.ok ? "ok" : "bad";
  const l = st.listening;
  $("stListen").textContent = l.text; $("stListen").className = l.state === "approved" ? "ok" : (l.state === "rejected" ? "bad" : "wait");
  const ul = $("gates"); ul.replaceChildren();
  const g = S.view.gates;
  if (!g || g.error) { ul.append(el("li", { class: "muted", text: "Cổng giao: " + ((g && g.error) || "chưa tính được") })); return; }
  for (const [k, v] of Object.entries(g.gates)) {
    const sub = el("ul");
    for (const b of v.blockers.slice(0, 4)) sub.append(el("li", { text: b }));
    for (const n of v.notes.slice(0, 2)) sub.append(el("li", { text: n }));
    ul.append(el("li", {}, el("b", { class: v.ok ? "ok" : "bad", text: (v.ok ? "✓ " : "✗ ") + g.names[k] }), sub));
  }
}

// --- review by line (K7): the lines to hear, four choices, nudges, the old times, count-in taps -----------------------

const RV_STATE = { waiting: "chờ nghe", stale: "đã đổi, nghe lại", ok: "Đúng", early: "Chữ chạy sớm", late: "Chữ chạy muộn", unclear: "Chưa rõ" };
function rvItems() { return S.view.review || []; }
function rvItem() { return rvItems().find((x) => x.line_id === S.rv.line) || null; }
function rvNeeds(x) { return x.state !== "ok" && (x.reasons.length > 0 || ["stale", "early", "late", "unclear"].includes(x.state)); }
function rvNext(after) {
  const items = rvItems(); const i = items.findIndex((x) => x.line_id === after);
  const later = items.slice(i + 1).find(rvNeeds) || items.slice(0, Math.max(0, i)).find(rvNeeds);
  return later ? later.line_id : null;
}
function drawReview() {
  const sm = S.view.review_summary; if (!sm) return;
  $("rvSummary").textContent = sm.left ? "Còn " + sm.left + "/" + sm.to_hear + " câu cần nghe" + (sm.open_verdicts ? " (" + sm.open_verdicts + " câu đánh dấu chưa đạt)" : "")
    : (sm.to_hear ? "Đã nghe hết " + sm.to_hear + " câu cần nghe" : "Không có câu nào cần nghe thêm");
  if (!rvItem()) S.rv.line = sm.first_left || (rvItems()[0] && rvItems()[0].line_id) || null;
  const x = rvItem(); $("rvBox").hidden = !x; if (!x) return;
  $("rvId").textContent = x.line_id + " · " + x.text;
  $("rvState").textContent = (RV_STATE[x.state] || x.state) + (x.via === "song" ? (x.state === "ok" ? " (duyệt cả bài)" : " (sau lời duyệt cả bài)") : "");
  $("rvState").className = "pill " + (x.state === "ok" ? "ok" : (["early", "late", "unclear"].includes(x.state) ? "bad" : "busy"));
  $("rvTime").textContent = x.from_ms === null ? "chưa có mốc" : fmt(x.from_ms) + " – " + fmt(x.to_ms) + (x.by ? " · " + x.by : "");
  const ul = $("rvReasons"); ul.replaceChildren();
  for (const r of x.reasons.slice(0, 6)) ul.append(el("li", { text: r.where + ": " + r.message }));
  const line = S.p.lines.find((l) => l.id === x.line_id);
  const strip = $("rvStrip"); strip.replaceChildren();
  if (line) for (const t of line.tokens) strip.append(el("span", { "data-id": t.id, class: t.before_ai ? "old" : "", text: t.text }));
  $("rvAB").hidden = !x.has_old; $("rvKeep").hidden = !x.has_old;
  if (!x.has_old) S.rv.ab = "a";
  $("rvA").className = S.rv.ab === "a" ? "on" : ""; $("rvB").className = S.rv.ab === "b" ? "on" : "";
  const needsDots = x.reasons.some((r) => r.message.includes("chấm báo vào"));
  $("rvTap").hidden = !needsDots;
  $("rvTap").textContent = S.rv.taps.length ? "Gõ chấm báo vào (" + S.rv.taps.length + "/3)" : "Gõ chấm báo vào";
  if (S.rv.replay) { S.rv.replay = false; rvPlay(); }
}
function rvTimes(t) {  // the times the strip lights by: now, or before the machine's proposal ("bản cũ")
  if (S.rv.ab === "b" && t.before_ai) return { start_ms: t.before_ai.start_ms, end_ms: t.before_ai.end_ms };
  return times(t);
}
function rvLight(now) {
  const x = rvItem(); if (!x || $("rvBox").hidden) return;
  const line = S.p.lines.find((l) => l.id === x.line_id); if (!line) return;
  for (const span of $("rvStrip").children) {
    const t = line.tokens.find((k) => k.id === span.dataset.id); if (!t) continue;
    const tm = rvTimes(t); const lit = tm.start_ms !== null && now >= tm.start_ms;
    if (span.classList.contains("lit") !== lit) span.classList.toggle("lit", lit);
  }
}
function rvPlay() {
  const x = rvItem(); if (!x || x.from_ms === null) { toast("câu chưa có mốc", true); return; }
  const line = S.p.lines.find((l) => l.id === x.line_id);
  let a = x.from_ms, b = x.to_ms;
  if (S.rv.ab === "b" && line) for (const t of line.tokens) { const tm = rvTimes(t); if (tm.start_ms !== null) { a = Math.min(a, tm.start_ms); b = Math.max(b, tm.end_ms ?? tm.start_ms); } }
  if (!S.view.media.mix && !S.view.media.vocal_guide) toast("dự án chưa có bản có giọng: đang nghe nhạc đệm", false);
  else if (S.active === "backing") switchSource(S.view.media.mix ? "mix" : "vocal_guide");
  S.rv.taps = [];
  seekTo(Math.max(0, a - 1800)); S.stopAt = b + 900; play();
}
function rvVerdict(v) {
  const x = rvItem(); if (!x) return;
  const by = $("lsName").value.trim();
  if (!by) { toast("ghi tên người nghe (ô Tên người nghe)", true); $("lsName").focus(); return; }
  localStorage.setItem("bokin-listener", by);
  const note = $("lsNote").value.trim();
  send([{ op: "review_line", line_id: x.line_id, verdict: v, by, note, hash: x.hash }], x.line_id + ": " + RV_STATE[v]).then((ok) => {
    if (ok && v === "ok") { const n = rvNext(x.line_id); if (n) { S.rv.line = n; S.rv.ab = "a"; drawReview(); } }
  });
  $("lsNote").value = "";
}
function rvNudge(d) {
  const x = rvItem(); if (!x) return;
  send([{ op: "nudge_line", line_id: x.line_id, delta_ms: d }], x.line_id + ": nhích " + (d > 0 ? "+" : "") + d + " ms").then((ok) => {
    if (ok) { S.rv.ab = "a"; rvPlay(); }
  });
}
function rvKeep() {
  const x = rvItem(); if (!x) return;
  send([{ op: "restore_line", line_id: x.line_id }], x.line_id + ": giữ bản cũ").then((ok) => { if (ok) { S.rv.ab = "a"; rvPlay(); } });
}
function rvTap() {  // three taps on the beats before the line comes in, while it plays: a hand-placed count-in
  const x = rvItem(); if (!x) return;
  if (!S.playing) { toast("bấm Nghe câu rồi gõ 3 phách trước chỗ vào hát", true); return; }
  S.rv.taps.push(tapAt());
  if (S.rv.taps.length < 3) { $("rvTap").textContent = "Gõ chấm báo vào (" + S.rv.taps.length + "/3)"; return; }
  const ticks = S.rv.taps.slice(0, 3); S.rv.taps = [];
  send([{ op: "set_countin", line_id: x.line_id, ticks_ms: ticks }], x.line_id + ": chấm báo vào gõ tay").then((ok) => { if (ok) rvPlay(); });
}
function activity(event, extra) {  // what happens between saves, for the time per stage (cong-doan); never in the way
  const now = Date.now();
  if (event === "here" && now - (S.lastAct.here || 0) < 60000) return;
  S.lastAct[event] = now;
  if (S.key) api("/api/activity", { key: S.key, event, ...(extra || {}) }).catch(() => {});
}
function listen(ok) {
  const by = $("lsName").value.trim();
  if (!by) { toast("ghi tên người nghe", true); $("lsName").focus(); return; }
  localStorage.setItem("bokin-listener", by);
  send([{ op: "listen", ok, by, note: $("lsNote").value.trim() }], ok ? "nghe: đạt" : "nghe: chưa đạt");
  $("lsNote").value = "";
}
function anchor(toEnd) {
  const t = S.sel && tokenById(S.sel); if (!t) return;
  const at = tapAt();
  send([{ op: "anchor_section", id: t.id, start_ms: at, to_end: !!toEnd }], (toEnd ? "neo tới hết bài tại " : "neo đoạn tại ") + t.text);
}

function setSave(st, msg) {
  const s = $("saveState");
  if (st === "busy") { s.textContent = "đang lưu…"; s.className = "pill busy"; }
  else if (st === "bad") { s.textContent = msg || "chưa lưu"; s.className = "pill bad"; }
  else { s.textContent = "đã lưu · bản " + S.rev; s.className = "pill ok"; }
}

function allTokens() { const out = []; for (const line of S.p.lines) for (const t of line.tokens) out.push(t); return out; }
function lineOf(id) { return S.p.lines.find((l) => l.tokens.some((t) => t.id === id)); }
function tokenById(id) { for (const l of S.p.lines) for (const t of l.tokens) if (t.id === id) return t; return null; }
function times(t) { const o = S.pending.get(t.id); return o ? o : { start_ms: t.start_ms, end_ms: t.end_ms }; }
function firstUntimed() { return allTokens().find((t) => t.start_ms === null || t.end_ms === null); }
function neighbour(id, d) { const all = allTokens(); const i = all.findIndex((t) => t.id === id); return all[i + d] || null; }
function slotOf(lineId) { const lp = S.view.layout.lines[lineId]; return lp ? lp.slot : 0; }

function drawSources() {
  const box = $("sources"); box.replaceChildren();
  SOURCES.forEach((role, i) => {
    if (!S.view.media[role]) return;
    box.append(el("button", { type: "button", class: role === S.active ? "on" : "", title: "phím " + (i + 1),
      text: ROLE_NAMES[role], onclick: () => switchSource(role) }));
  });
}

function drawLines() {
  const box = $("lines"); box.replaceChildren();
  const labels = {}; for (const s of S.p.sections || []) labels[s.id] = s.label;
  let lastSec = null;
  const selLine = S.sel ? lineOf(S.sel) : null;
  for (const line of S.p.lines) {
    if (line.section_id && line.section_id !== lastSec) { box.append(el("div", { class: "line" }, el("span", { class: "sec", text: labels[line.section_id] || "" }))); }
    lastSec = line.section_id;
    const chips = el("div", { class: "chips" });
    for (const t of line.tokens) {
      const tm = times(t);
      let cls = "chip";
      if (tm.start_ms === null || tm.end_ms === null) cls += " untimed";
      else if ((t.review_reasons || []).length) cls += " review";
      if (t.locked) cls += " locked";
      if (t.id === S.cursor) cls += " cursor";
      if (t.id === S.sel) cls += " sel";
      chips.append(el("span", { class: cls, "data-id": t.id, text: t.text, title: fmt(tm.start_ms) + " → " + fmt(tm.end_ms),
        onclick: () => select(t.id, true) }));
    }
    box.append(el("div", { class: "line" + (line === selLine ? " sel" : ""), "data-line": line.id },
      el("span", { class: "lid", text: line.id + (slotOf(line.id) ? " ↓" : " ↑") }), roleBadge(line), chips));
  }
}

const SINGERS = { solo: "·", male: "NAM", female: "NỮ", both: "CÙNG", harmony: "BÈ" };
function roleBadge(line) {  // one click: đơn ca → nam → nữ → cùng hát → đơn ca
  const role = line.role || "solo", next = { solo: "male", male: "female", female: "both" }[role] || "solo";
  const b = el("button", { type: "button", class: "singer" + (role === "solo" ? " none" : ""), text: SINGERS[role] || "?", "data-role": role,
    title: "Ai hát: " + SINGER_NAMES[role] + ". Bấm để đổi thành " + SINGER_NAMES[next], onclick: () => setRole([line.id], next) });
  if (role !== "solo") b.style.color = S.view.role_colours[role] || "";
  return b;
}
const SINGER_NAMES = { solo: "đơn ca (màu thường)", male: "nam", female: "nữ", both: "cùng hát", harmony: "hát bè" };
function setRole(ids, role) { send([{ op: "set_role", ids, role }], "vai " + SINGER_NAMES[role] + ": " + (ids.length > 1 ? ids[0] + "–" + ids[ids.length - 1] : ids[0])); }
function setRoleHere(role) {  // the selected line, or the whole run of its section around it
  const l = lineOf(S.sel); if (!l) return;
  let ids = [l.id];
  if ($("singAll").checked && l.section_id) ids = S.p.lines.filter((x) => x.section_id === l.section_id).map((x) => x.id);
  setRole(ids, role);
}

function select(id, seek) {
  S.sel = id; S.cursor = id;
  const ln = lineOf(id); if (ln && ln.id !== S.rv.line) { S.rv.line = ln.id; S.rv.ab = "a"; S.rv.taps = []; if (S.view) drawReview(); }
  const t = tokenById(id);
  if (seek && t && times(t).start_ms !== null && !S.playing) seekTo(Math.max(0, times(t).start_ms - 800));
  drawLines(); drawToken();
  const chip = $("lines").querySelector('[data-id="' + CSS.escape(id) + '"]');
  if (chip) chip.scrollIntoView({ block: "nearest" });
  if (t && times(t).start_ms !== null) ensureVisible(times(t).start_ms);
}

function drawToken() {
  const t = S.sel ? tokenById(S.sel) : null;
  $("tokEmpty").hidden = !!t; $("tokBox").hidden = !t;
  if (!t) return;
  const tm = times(t);
  $("tokText").textContent = t.text; $("tokId").textContent = t.id;
  $("tokSrc").textContent = { manual: "đặt tay", import: "nhập", suno: "Suno", lrc: "LRC", ai: "máy căn", tap: "bấm" }[t.source] || t.source;
  if (document.activeElement !== $("tokStart")) $("tokStart").value = tm.start_ms ?? "";
  if (document.activeElement !== $("tokEnd")) $("tokEnd").value = tm.end_ms ?? "";
  $("tokLock").checked = !!t.locked;
  const ul = $("tokReasons"); ul.replaceChildren();
  for (const r of t.review_reasons || []) ul.append(el("li", { text: r }));
  const line = lineOf(t.id);
  for (const b of $("sing").querySelectorAll("button")) {
    const on = !!line && (line.role || "solo") === b.dataset.role;
    b.className = on ? "on" : ""; b.setAttribute("aria-pressed", String(on));
    b.style.boxShadow = b.dataset.role === "solo" ? "" : "inset 0 -3px 0 " + (S.view.role_colours[b.dataset.role] || "transparent");
  }
  if (document.activeElement !== $("lineText")) $("lineText").value = line ? line.tokens.map((x) => x.text).join(" ") : "";
}

function drawIssues() {
  const ol = $("risky"); ol.replaceChildren();
  for (const g of S.view.riskiest) {
    const a = Math.max(0, g.start_ms - 3000), b = Math.min(S.p.duration_ms, Math.max(g.end_ms + 4000, a + 12000), a + 20000);
    ol.append(el("li", {}, el("b", { text: fmt(g.start_ms) + " · " }), g.reasons.join(" · "),
      el("button", { type: "button", class: "mini", text: "Nghe", onclick: () => listenAt(g.start_ms) }),
      el("button", { type: "button", class: "mini", text: "Xem thử", onclick: () => previewHere(a, b) })));
  }
  if (!S.view.riskiest.length) ol.append(el("li", { class: "muted", text: "Không có vùng nào cần nghe thêm." }));
  const ul = $("allIssues"); ul.replaceChildren();
  $("allCount").textContent = String(S.view.issues.length);
  for (const i of S.view.issues) {
    ul.append(el("li", { class: i.level, onclick: () => { if (tokenById(i.where)) select(i.where, true); else if (i.start_ms !== null) listenAt(i.start_ms); } },
      i.where + ": " + i.message));
  }
}

// --- sound --------------------------------------------------------------------------------------------------------

function audio() { return $("a_" + S.active); }
function nowMs() { return Math.round(audio().currentTime * 1000); }
function seekTo(ms) {
  ms = Math.max(0, Math.min(ms, S.p.duration_ms || ms));
  for (const role of SOURCES) { const a = $("a_" + role); if (a.src) { try { a.currentTime = ms / 1000; } catch (e) { /* not loaded yet */ } } }
}
function play() {
  const a = audio(); if (!a.src) { toast("chưa có tệp tiếng cho nguồn này", true); return; }
  a.playbackRate = Number($("rate").value);
  a.play().then(() => { S.playing = true; $("play").textContent = "❚❚"; activity("play", { role: S.active, ms: nowMs() }); }).catch((e) => toast("không phát được: " + e.message, true));
}
function pause() {
  const was = S.playing;
  for (const role of SOURCES) $("a_" + role).pause(); S.playing = false; $("play").textContent = "▶"; S.stopAt = null;
  if (was) activity("pause", { ms: nowMs() });
}
function stopAll() { pause(); }
function switchSource(role) {
  if (!S.view.media[role]) return;
  const t = audio().currentTime, was = S.playing;
  pause(); S.active = role;
  const a = audio(); a.currentTime = t; a.playbackRate = Number($("rate").value);
  if (was) play();
  drawSources(); loadPeaks();
}
function listenAt(ms) { seekTo(Math.max(0, ms - 1000)); play(); }
function listenToken() {
  const t = S.sel && tokenById(S.sel); if (!t) return;
  const tm = times(t); if (tm.start_ms === null) { toast("tiếng chưa có đầu", true); return; }
  seekTo(Math.max(0, tm.start_ms - 1000)); S.stopAt = (tm.end_ms ?? tm.start_ms + 600) + 400; play();
}

async function loadPeaks() {
  const role = S.view.media.vocal_guide ? "vocal_guide" : (S.view.media[S.active] ? S.active : "backing");
  if (!S.view.media[role]) return;
  if (S.peaks[role]) { S.peakRole = role; return; }
  const r = await api("/api/peaks?" + q({ key: S.key, role }));
  if (r.ok) { S.peaks[role] = r.data.peaks; S.peakRole = role; }
}

// --- edits: queued, one request at a time, each on the newest revision ---------------------------------------

function send(ops, label, optimistic) {
  if (optimistic) for (const [id, tm] of Object.entries(optimistic)) S.pending.set(id, tm);
  S.inflight++; setSave("busy"); drawLines(); drawToken();
  S.queue = S.queue.then(async () => {
    const r = await api("/api/edit", { key: S.key, base_revision: S.rev, ops, label });
    S.inflight--;
    if (optimistic) for (const id of Object.keys(optimistic)) S.pending.delete(id);
    if (r.ok) { setView(r.data); return true; }
    if (r.status === 409) { toast("Bản trên máy đã đổi (mở ở cửa sổ khác?): tải lại bản mới nhất.", true); await reload(); return false; }
    toast(r.data.error || "không lưu được", true); setSave("bad", "lỗi: chưa lưu thao tác cuối");
    drawLines(); drawToken(); return false;
  });
  return S.queue;
}
async function reload() { const r = await api("/api/project?" + q({ key: S.key })); if (r.ok) setView(r.data); }
async function jump(how) {
  await S.queue;
  const r = await api("/api/" + how, { key: S.key, base_revision: S.rev });
  if (r.ok) { setView(r.data); toast(how === "undo" ? "Đã hoàn tác" : "Đã làm lại"); } else toast(r.data.error, true);
}

function tapAt() { return S.playing ? nowMs() - S.latency : nowMs(); }

function tapStart() {  // T: the cursor syllable starts now; the one before ends here if it has no end yet
  const t = S.cursor && tokenById(S.cursor); if (!t) return;
  const at = tapAt();
  if (t.locked) { advance(); return; }
  const ops = [], opt = {};
  const prev = neighbour(t.id, -1);
  if (prev && !prev.locked && lineOf(prev.id) === lineOf(t.id)) {
    const pt = times(prev);
    if (pt.start_ms !== null && at - pt.start_ms >= 20 && (pt.end_ms === null || pt.end_ms > at)) {
      ops.push({ op: "set_token", id: prev.id, end_ms: at, source: "tap" }); opt[prev.id] = { start_ms: pt.start_ms, end_ms: at };
    }
  }
  const tm = times(t);
  const end = tm.end_ms !== null && tm.end_ms > at + 10 ? tm.end_ms : null;
  ops.push({ op: "set_token", id: t.id, start_ms: at, end_ms: end, source: "tap" }); opt[t.id] = { start_ms: at, end_ms: end };
  send(ops, "bấm đầu " + t.text, opt);
  advance();
}
function holdDown() { const t = S.cursor && tokenById(S.cursor); if (!t || t.locked) { advance(); return; } S.hold = { id: t.id, at: tapAt() }; }
function holdUp() {
  if (!S.hold) return;
  const { id, at } = S.hold; S.hold = null;
  const end = tapAt();
  if (end - at < 20) { toast("nhả phím quá nhanh", true); return; }
  send([{ op: "set_token", id, start_ms: at, end_ms: end, source: "tap" }], "giữ phím", { [id]: { start_ms: at, end_ms: end } });
  advance();
}
function advance() { const n = neighbour(S.cursor, 1); if (n) { S.cursor = n.id; S.sel = n.id; drawLines(); drawToken(); } }
function setEdge(which) {
  const t = S.sel && tokenById(S.sel); if (!t) return;
  if (t.locked) { toast("tiếng đã khóa (K để mở)", true); return; }
  const at = tapAt(), tm = times(t);
  const op = { op: "set_token", id: t.id, source: "manual" }, opt = { ...tm };
  if (which === "start") { op.start_ms = at; opt.start_ms = at; if (tm.end_ms !== null && tm.end_ms <= at + 10) { op.end_ms = null; opt.end_ms = null; } }
  else { op.end_ms = at; opt.end_ms = at; if (tm.start_ms !== null && tm.start_ms >= at - 10) { toast("đuôi phải sau đầu", true); return; } }
  send([op], (which === "start" ? "đặt đầu " : "đặt đuôi ") + t.text, { [t.id]: opt });
}
function nudge(d) {  // Alt+arrows: move where the syllable comes in; a touching previous syllable ends there too
  const t = S.sel && tokenById(S.sel); if (!t) return;
  if (t.locked) { toast("tiếng đã khóa (K để mở)", true); return; }
  const tm = times(t); if (tm.start_ms === null) return;
  const s = Math.max(0, tm.start_ms + d);
  if (tm.end_ms !== null && s > tm.end_ms - 20) { toast("đầu phải trước đuôi", true); return; }
  const ops = [{ op: "set_token", id: t.id, start_ms: s, source: "manual" }], opt = { [t.id]: { start_ms: s, end_ms: tm.end_ms } };
  const prev = neighbour(t.id, -1), pt = prev && times(prev);
  if (pt && pt.end_ms !== null && (pt.end_ms === tm.start_ms || pt.end_ms > s)) {
    if (prev.locked) { toast("tiếng trước đã khóa", true); return; }
    if (pt.start_ms !== null && s < pt.start_ms + 20) { toast("chạm đầu tiếng trước", true); return; }
    ops.push({ op: "set_token", id: prev.id, end_ms: s, source: "manual" }); opt[prev.id] = { start_ms: pt.start_ms, end_ms: s };
  }
  send(ops, "dời " + t.text + " " + (d > 0 ? "+" : "") + d + " ms", opt);
}
function toggleLock() {
  const t = S.sel && tokenById(S.sel); if (!t) return;
  send([{ op: "lock", ids: [t.id], locked: !t.locked }], (t.locked ? "mở khóa " : "khóa ") + t.text);
}
function lockLine() {
  // after listening to the whole line (L): lock every timed syllable of it, the way a gold standard is made
  const l = lineOf(S.sel); if (!l) return;
  const ids = l.tokens.filter((t) => !t.locked && t.start_ms !== null && t.end_ms !== null).map((t) => t.id);
  if (!ids.length) { toast("dòng không còn tiếng nào để khóa (tiếng chưa đủ mốc không khóa được)", true); return; }
  send([{ op: "lock", ids, locked: true }], "khóa dòng " + l.id);
}
async function alignNow() {
  await S.queue;
  const method = $("alignSel").value; if (!method) return;
  $("bAlign").disabled = true; $("alignMsg").textContent = "Máy đang đề xuất…";
  const r = await api("/api/align", { key: S.key, method, mode: $("alignMode").value });
  if (!r.ok) { $("alignMsg").textContent = r.data.error; $("bAlign").disabled = false; return; }
  const j = await waitJob(r.data.job);
  $("bAlign").disabled = false;
  if (j.state !== "done") { $("alignMsg").textContent = "Không đề xuất được: " + (j.error || j.state); return; }
  $("alignMsg").textContent = j.result.proposed + " đề xuất · " + j.result.notes.join(" · ") + (j.result.missing ? " · " + j.result.missing + " tiếng máy không đặt được" : "") + " · nghe các tiếng có lý do mới; Ctrl+Z bỏ cả lượt";
  await reload();
}
function toggleLoop() {
  if (S.loop) { S.loop = null; $("loopBtn").classList.remove("on"); $("mode").textContent = ""; return; }
  const line = S.sel && lineOf(S.sel); if (!line) return;
  const ts = line.tokens.map(times).filter((x) => x.start_ms !== null);
  if (!ts.length) { toast("dòng chưa có mốc nào", true); return; }
  const a = Math.min(...ts.map((x) => x.start_ms)) - 700, b = Math.max(...ts.map((x) => x.end_ms ?? x.start_ms + 800)) + 500;
  S.loop = { a: Math.max(0, a), b }; $("mode").textContent = "Đang lặp " + line.id + " (L để thôi)";
  seekTo(S.loop.a); if (!S.playing) play();
}

// --- timeline -----------------------------------------------------------------------------------------------------

const cv = $("timeline"), ctx = cv.getContext("2d");
const LANE_Y = [130, 178], LANE_H = 40, WAVE_H = 100;
function resize() { const r = cv.getBoundingClientRect(); cv.width = Math.max(300, Math.round(r.width * devicePixelRatio)); cv.height = 230 * devicePixelRatio; }
function x2ms(x) { return S.viewStart + (x / (cv.width / devicePixelRatio)) * spanMs(); }
function ms2x(ms) { return ((ms - S.viewStart) / spanMs()) * (cv.width / devicePixelRatio); }
function spanMs() { return (cv.width / devicePixelRatio) / S.pxPerSec * 1000; }
function ensureVisible(ms) { const sp = spanMs(); if (ms < S.viewStart || ms > S.viewStart + sp * 0.9) S.viewStart = Math.max(0, ms - sp * 0.25); }

function draw() {
  if (!S.p) return;
  const W = cv.width / devicePixelRatio;
  ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
  ctx.fillStyle = "#0b1118"; ctx.fillRect(0, 0, W, 230);
  const a = S.viewStart, b = a + spanMs();
  // seconds grid
  ctx.fillStyle = "#56677a"; ctx.font = "11px sans-serif";
  for (let s = Math.ceil(a / 1000); s * 1000 <= b; s++) {
    const x = ms2x(s * 1000); ctx.fillRect(x, 0, 1, 6);
    if (S.pxPerSec >= 60 || s % 5 === 0) ctx.fillText(fmt(s * 1000).replace(/\.000$/, ""), x + 2, 11);
  }
  // waveform
  const pk = S.peaks[S.peakRole];
  if (pk) {
    ctx.fillStyle = S.peakRole === "vocal_guide" ? "#3f7fbf" : "#4a5b6d";
    const mid = 14 + WAVE_H / 2;
    for (let x = 0; x < W; x++) {
      const i0 = Math.floor(x2ms(x) / 10), i1 = Math.max(i0 + 1, Math.floor(x2ms(x + 1) / 10));
      let m = 0; for (let i = i0; i < i1 && i < pk.length; i++) if (i >= 0 && pk[i] > m) m = pk[i];
      const h = (m / 255) * WAVE_H / 2; ctx.fillRect(x, mid - h, 1, 2 * h);
    }
  }
  // beats
  ctx.fillStyle = "rgba(255,217,87,.35)";
  for (const bt of S.p.beats_ms || []) { if (bt < a || bt > b) continue; ctx.fillRect(ms2x(bt), 14, 1, WAVE_H); }
  // count-ins
  for (const c of S.view.layout.countins || []) for (const t of c.ticks_ms || []) {
    if (t < a || t > b) continue; ctx.fillStyle = "#ffd957"; ctx.beginPath(); ctx.arc(ms2x(t), 120, 3, 0, 7); ctx.fill();
  }
  // loop
  if (S.loop) { ctx.fillStyle = "rgba(74,163,255,.12)"; ctx.fillRect(ms2x(S.loop.a), 0, ms2x(S.loop.b) - ms2x(S.loop.a), 230); }
  // syllables in two lanes (the two rows on screen)
  ctx.font = "13px 'Noto Sans', sans-serif"; ctx.textBaseline = "middle";
  for (const line of S.p.lines) {
    const lane = slotOf(line.id) ? 1 : 0, y = LANE_Y[lane];
    for (const t of line.tokens) {
      const tm = times(t);
      if (tm.start_ms === null) continue;
      const e = tm.end_ms ?? tm.start_ms + 250;
      if (e < a || tm.start_ms > b) continue;
      const x0 = ms2x(tm.start_ms), x1 = ms2x(e);
      ctx.fillStyle = t.id === S.sel ? "#2f6fb0" : (tm.end_ms === null ? "#6b2a2a" : ((t.review_reasons || []).length ? "#6b4e1f" : "#2a3a4c"));
      ctx.fillRect(x0, y, Math.max(2, x1 - x0), LANE_H);
      ctx.fillStyle = t.locked ? "#ffd957" : "#9fb3c8"; ctx.fillRect(x0, y, 2, LANE_H);
      if (tm.end_ms !== null) ctx.fillRect(x1 - 2, y, 2, LANE_H);
      if (line.role && line.role !== "solo") { ctx.fillStyle = S.view.role_colours[line.role] || "#9fb3c8"; ctx.fillRect(x0, y + LANE_H - 3, Math.max(2, x1 - x0), 3); }
      if (x1 - x0 > 14) { ctx.fillStyle = "#e8eef4"; ctx.save(); ctx.beginPath(); ctx.rect(x0 + 3, y, x1 - x0 - 6, LANE_H); ctx.clip(); ctx.fillText(t.text, x0 + 4, y + LANE_H / 2); ctx.restore(); }
    }
  }
  // playhead
  const ph = ms2x(nowMs()); ctx.fillStyle = "#ff6b6b"; ctx.fillRect(ph, 0, 2, 230);
}

function hit(x, y) {
  const lane = y >= LANE_Y[1] && y <= LANE_Y[1] + LANE_H ? 1 : (y >= LANE_Y[0] && y <= LANE_Y[0] + LANE_H ? 0 : -1);
  if (lane < 0) return null;
  for (const line of S.p.lines) {
    if ((slotOf(line.id) ? 1 : 0) !== lane) continue;
    for (const t of line.tokens) {
      const tm = times(t); if (tm.start_ms === null) continue;
      const x0 = ms2x(tm.start_ms), x1 = ms2x(tm.end_ms ?? tm.start_ms + 250);
      if (x >= x0 - 5 && x <= x1 + 5) {
        const part = Math.abs(x - x0) <= 6 ? "start" : (tm.end_ms !== null && Math.abs(x - x1) <= 6 ? "end" : "body");
        return { t, part };
      }
    }
  }
  return null;
}
cv.addEventListener("mousedown", (ev) => {
  if (!S.p) return;
  const r = cv.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
  const h = hit(x, y);
  if (!h) { seekTo(Math.round(x2ms(x))); return; }
  select(h.t.id, false);
  if (h.t.locked) { toast("tiếng đã khóa (K để mở)"); return; }
  const tm = times(h.t);
  S.drag = { id: h.t.id, part: h.part, x0: x, s0: tm.start_ms, e0: tm.end_ms, moved: false };
});
window.addEventListener("mousemove", (ev) => {
  if (!S.drag) {
    if (S.p && ev.target === cv) { const r = cv.getBoundingClientRect(); const h = hit(ev.clientX - r.left, ev.clientY - r.top); cv.style.cursor = h ? (h.part === "body" ? "grab" : "ew-resize") : "crosshair"; }
    return;
  }
  const r = cv.getBoundingClientRect(), x = ev.clientX - r.left;
  const d = Math.round((x - S.drag.x0) / S.pxPerSec * 1000);
  if (Math.abs(x - S.drag.x0) > 2) S.drag.moved = true;
  let s = S.drag.s0, e = S.drag.e0;
  if (S.drag.part === "start") s = Math.min(s + d, (e ?? Infinity) - 20);
  else if (S.drag.part === "end") e = Math.max(e + d, s + 20);
  else { s += d; if (e !== null) e += d; }
  S.pending.set(S.drag.id, { start_ms: Math.max(0, s), end_ms: e });
});
window.addEventListener("mouseup", () => {
  if (!S.drag) return;
  const dr = S.drag; S.drag = null;
  const tm = S.pending.get(dr.id);
  if (!dr.moved || !tm) { S.pending.delete(dr.id); return; }
  const t = tokenById(dr.id);
  send([{ op: "set_token", id: dr.id, start_ms: tm.start_ms, end_ms: tm.end_ms, source: "manual" }], "kéo " + (t ? t.text : ""), { [dr.id]: tm });
});
cv.addEventListener("wheel", (ev) => {
  ev.preventDefault();
  if (ev.ctrlKey) {
    const r = cv.getBoundingClientRect(), at = x2ms(ev.clientX - r.left);
    S.pxPerSec = Math.max(20, Math.min(600, S.pxPerSec * (ev.deltaY < 0 ? 1.15 : 1 / 1.15)));
    $("zoom").value = String(Math.round(S.pxPerSec));
    S.viewStart = Math.max(0, at - (ev.clientX - r.left) / S.pxPerSec * 1000);
  } else {
    S.viewStart = Math.max(0, S.viewStart + (ev.deltaX || ev.deltaY) / S.pxPerSec * 1000);
  }
}, { passive: false });

function tick() {
  if (S.p) {
    const now = nowMs();
    if (S.playing) {
      if (S.loop && now >= S.loop.b) seekTo(S.loop.a);
      if (S.stopAt && now >= S.stopAt) pause();
      const sp = spanMs(); if (now > S.viewStart + sp * 0.85 || now < S.viewStart) S.viewStart = Math.max(0, now - sp * 0.2);
      if (audio().ended) pause();
    }
    $("clock").textContent = fmt(now);
    rvLight(now);
    // syllable being sung now
    const cur = allTokens().find((t) => { const tm = times(t); return tm.start_ms !== null && tm.start_ms <= now && now < (tm.end_ms ?? tm.start_ms + 300); });
    const id = cur ? cur.id : null;
    if (id !== S.nowId) {
      const old = S.nowId && $("lines").querySelector('[data-id="' + CSS.escape(S.nowId) + '"]'); if (old) old.classList.remove("now");
      const nw = id && $("lines").querySelector('[data-id="' + CSS.escape(id) + '"]'); if (nw) { nw.classList.add("now"); if (S.playing) nw.scrollIntoView({ block: "nearest" }); }
      S.nowId = id;
    }
    draw();
  }
  requestAnimationFrame(tick);
}

// --- keys ---------------------------------------------------------------------------------------------------------

function typing(ev) { const t = ev.target; return t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT"); }
window.addEventListener("keydown", (ev) => {
  if ($("editor").hidden || typing(ev) || $("exportDlg").open) return;
  if (S.calib) { if (ev.code === "Space") { ev.preventDefault(); S.calib.taps.push(S.calib.ctx.currentTime); } return; }
  const k = ev.key.toLowerCase();
  if ((ev.ctrlKey || ev.metaKey) && k === "z" && !ev.shiftKey) { ev.preventDefault(); jump("undo"); return; }
  if ((ev.ctrlKey || ev.metaKey) && (k === "y" || (k === "z" && ev.shiftKey))) { ev.preventDefault(); jump("redo"); return; }
  if (ev.ctrlKey || ev.metaKey) return;
  if (ev.code === "Space") { ev.preventDefault(); S.playing ? pause() : play(); return; }
  if (ev.altKey && (ev.key === "ArrowLeft" || ev.key === "ArrowRight")) { ev.preventDefault(); nudge((ev.key === "ArrowLeft" ? -1 : 1) * (ev.shiftKey ? 50 : 10)); return; }
  if (ev.key === "ArrowLeft" || ev.key === "ArrowRight") { ev.preventDefault(); seekTo(nowMs() + (ev.key === "ArrowLeft" ? -2000 : 2000)); return; }
  if (ev.repeat) return;
  if (k === "t") tapStart();
  else if (k === "h") holdDown();
  else if (ev.key === "[") setEdge("start");
  else if (ev.key === "]") setEdge("end");
  else if (k === "n") { const n = neighbour(S.sel, 1); if (n) select(n.id, !S.playing); }
  else if (k === "b") { const n = neighbour(S.sel, -1); if (n) select(n.id, !S.playing); }
  else if (k === "l") toggleLoop();
  else if (k === "k") ev.shiftKey ? lockLine() : toggleLock();
  else if (k === "a") anchor(ev.shiftKey);
  else if (k === "p") listenToken();
  else if (k === "g") rvPlay();
  else if (k === "j") { const n = rvNext(S.rv.line); if (n) { S.rv.line = n; S.rv.ab = "a"; drawReview(); rvPlay(); } }
  else if (k === "d") rvVerdict("ok");
  else if (k === "s") rvVerdict("early");
  else if (k === "m") rvVerdict("late");
  else if (k === "r") rvVerdict("unclear");
  else if (k === "c") rvTap();
  else if (ev.key === "." || ev.key === ">") rvNudge(ev.shiftKey ? 50 : 20);
  else if (ev.key === "," || ev.key === "<") rvNudge(ev.shiftKey ? -50 : -20);
  else if (k === "escape") { S.loop = null; $("mode").textContent = ""; }
  else if (["1", "2", "3"].includes(k)) switchSource(SOURCES[Number(k) - 1]);
});
window.addEventListener("keyup", (ev) => { if (ev.key.toLowerCase() === "h" && !typing(ev)) holdUp(); });

// --- buttons ------------------------------------------------------------------------------------------------------

function bind() {
  $("readRelease").onclick = readRelease;
  $("rootSel").onchange = () => browse($("rootSel").value);
  $("create").onclick = createProject;
  $("backHome").onclick = showHome;
  $("undo").onclick = () => jump("undo"); $("redo").onclick = () => jump("redo");
  $("play").onclick = () => (S.playing ? pause() : play());
  $("rate").onchange = () => { audio().playbackRate = Number($("rate").value); };
  $("latency").value = String(S.latency);
  $("latency").onchange = () => { S.latency = Math.max(0, Math.min(400, Number($("latency").value) || 0)); localStorage.setItem("bokin-latency", String(S.latency)); };
  $("zoom").oninput = () => { const c = S.viewStart + spanMs() / 2; S.pxPerSec = Number($("zoom").value); S.viewStart = Math.max(0, c - spanMs() / 2); };
  $("loopBtn").onclick = toggleLoop;
  $("bStart").onclick = () => setEdge("start"); $("bEnd").onclick = () => setEdge("end");
  $("bListen").onclick = listenToken; $("tokLock").onchange = toggleLock;
  $("bClear").onclick = () => { const t = tokenById(S.sel); if (t) send([{ op: "set_token", id: t.id, start_ms: null, end_ms: null }], "xóa mốc " + t.text); };
  $("bMergeTok").onclick = () => { const t = tokenById(S.sel), n = t && neighbour(t.id, 1); if (n) send([{ op: "merge_tokens", ids: [t.id, n.id] }], "gộp tiếng"); };
  $("bSplitTok").onclick = () => { const t = tokenById(S.sel); if (t) send([{ op: "split_token", id: t.id }], "tách tiếng"); };
  $("bSplitLine").onclick = () => { const l = lineOf(S.sel); if (l) send([{ op: "split_line", line_id: l.id, before: S.sel }], "chia dòng"); };
  $("bMergeLine").onclick = () => { const l = lineOf(S.sel); if (l) send([{ op: "merge_lines", line_id: l.id }], "gộp dòng"); };
  $("bLineText").onclick = () => { const l = lineOf(S.sel); if (l) send([{ op: "edit_line_text", id: l.id, text: $("lineText").value }], "sửa lời " + l.id); };
  for (const b of $("sing").querySelectorAll("button")) b.onclick = () => setRoleHere(b.dataset.role);
  $("bFillEnds").onclick = () => send([{ op: "fill_ends" }], "đuôi tạm");
  $("bAlign").onclick = alignNow;
  for (const [id, field] of [["tokStart", "start_ms"], ["tokEnd", "end_ms"]]) {
    $(id).onchange = () => {
      const t = tokenById(S.sel); if (!t) return;
      const v = $(id).value === "" ? null : Math.round(Number($(id).value));
      send([{ op: "set_token", id: t.id, [field]: v }], "sửa số " + t.text);
    };
  }
  $("previewBtn").onclick = () => previewHere();
  $("bAnchor").onclick = () => anchor(false); $("bAnchorEnd").onclick = () => anchor(true);
  $("lsName").value = localStorage.getItem("bokin-listener") || "";
  $("lsOk").onclick = () => listen(true); $("lsNo").onclick = () => listen(false);
  $("rvNext").onclick = () => { const n = rvNext(S.rv.line); if (n) { S.rv.line = n; S.rv.ab = "a"; drawReview(); } else toast("không còn câu nào cần nghe"); };
  $("rvPlay").onclick = rvPlay;
  $("rvOk").onclick = () => rvVerdict("ok"); $("rvEarly").onclick = () => rvVerdict("early");
  $("rvLate").onclick = () => rvVerdict("late"); $("rvUnclear").onclick = () => rvVerdict("unclear");
  for (const b of $("rvNudge").querySelectorAll("button[data-d]")) b.onclick = () => rvNudge(Number(b.dataset.d));
  $("rvKeep").onclick = rvKeep; $("rvTap").onclick = rvTap;
  $("rvA").onclick = () => { S.rv.ab = "a"; drawReview(); }; $("rvB").onclick = () => { S.rv.ab = "b"; drawReview(); };
  $("previewVideo").addEventListener("play", () => activity("watch")); $("previewVideo").addEventListener("pause", () => activity("watch_end"));
  document.addEventListener("visibilitychange", () => activity(document.hidden ? "away" : "here"));
  for (const ev of ["keydown", "pointerdown"]) window.addEventListener(ev, () => { if (S.key && !$("editor").hidden) activity("here"); }, { passive: true });
  $("tplSel").onchange = () => send([{ op: "set_meta", template: $("tplSel").value }], "đổi mẫu " + $("tplSel").value);
  $("exportBtn").onclick = () => { $("expResult").replaceChildren(); $("expLog").replaceChildren(); $("expProgress").hidden = true; $("expTemplate").value = S.view.template; $("expState").textContent = S.view.errors ? S.view.errors + " lỗi chặn: sửa trước khi xuất bản chính thức." : (S.view.warnings ? S.view.warnings + " mục cần nghe chưa xử lý: vẫn xuất được, danh sách ghi trong qc.json." : "Không còn mục cần nghe."); $("exportDlg").showModal(); };
  $("expClose").onclick = () => $("exportDlg").close();
  $("expGo").onclick = exportNow;
  $("expCancel").onclick = () => { if (S.exportJob) api("/api/jobs/" + S.exportJob + "/cancel", {}); };
  $("calib").onclick = () => { $("calibMsg").textContent = ""; $("calibDlg").showModal(); };
  $("calibClose").onclick = () => { S.calib = null; $("calibDlg").close(); };
  $("calibGo").onclick = calibrate;
  window.addEventListener("resize", resize);
}

async function waitJob(id, onTick) {
  for (;;) {
    const r = await api("/api/jobs/" + id);
    if (!r.ok) return { state: "failed", error: r.data.error };
    onTick && onTick(r.data);
    if (["done", "failed", "cancelled"].includes(r.data.state)) return r.data;
    await new Promise((res) => setTimeout(res, 500));
  }
}

async function previewHere(from, to) {
  await S.queue;
  const a = typeof from === "number" ? from : Math.max(0, nowMs() - 2000);
  const b = typeof to === "number" ? to : Math.min(S.p.duration_ms, a + 15000);
  const sound = S.active;
  $("previewCard").hidden = false; $("previewVideo").hidden = true;
  $("previewMsg").textContent = "Đang dựng " + fmt(a) + " – " + fmt(b) + " (cùng chữ, phông, bộ lọc như bản cuối)…";
  const r = await api("/api/preview", { key: S.key, start_ms: a, end_ms: b, audio: sound, template: $("tplSel").value });
  if (!r.ok) { $("previewMsg").textContent = r.data.error; return; }
  const j = await waitJob(r.data.job, (j) => { $("previewMsg").textContent = "Đang dựng… " + Math.round(100 * j.progress) + "%"; });
  if (j.state !== "done") { $("previewMsg").textContent = "Không dựng được: " + (j.error || j.state); return; }
  $("previewMsg").textContent = "Bản " + j.result.revision + " · " + "tiếng " + ROLE_NAMES[j.result.audio] + " · " + fmt(j.result.start_ms) + " – " + fmt(j.result.end_ms) + " · " + j.result.seconds + " s" + (j.result.checks_ok ? "" : " · KIỂM KHÔNG ĐẠT: " + j.result.problems.join("; "));
  const v = $("previewVideo"); v.src = mediaUrl(j.result.url + "?" + q({ key: S.key })); v.hidden = false; pause(); v.play().catch(() => {});
}

async function exportNow() {
  await S.queue;
  $("expResult").replaceChildren(); $("expLog").replaceChildren(); $("expProgress").hidden = false; $("expGo").disabled = true;
  const r = await api("/api/export", { key: S.key, with_guide: $("expGuide").checked, with_overlay: $("expOverlay").checked, template: $("expTemplate").value, official: !$("expDraft").checked, gate: $("expGate").value || null });
  if (!r.ok) { $("expResult").textContent = r.data.error; $("expGo").disabled = false; return; }
  S.exportJob = r.data.job;
  let seen = 0;
  const j = await waitJob(r.data.job, (j) => {
    $("expBar").value = j.progress; $("expPct").textContent = Math.round(100 * j.progress) + "%";
    for (; seen < j.log.length; seen++) $("expLog").append(el("li", { text: j.log[seen] }));
  });
  S.exportJob = null; $("expGo").disabled = false;
  const box = $("expResult");
  if (j.state !== "done") {
    box.append(el("p", { class: "warn", text: (j.state === "cancelled" ? "Đã dừng. " : "Chưa xuất được: ") + (j.error || "") }));
    return;
  }
  box.append(el("p", { text: "Xong: " + j.result.name + " (" + j.result.seconds.total + " s)" }));
  for (const [name, url] of Object.entries(j.result.outputs)) {
    box.append(el("p", {}, el("a", { href: mediaUrl(url + "?" + q({ key: S.key })), target: "_blank", rel: "noopener", text: "Mở " + name })));
  }
  for (const f of j.result.also || []) box.append(el("p", { text: "Có thêm " + f.name + (f.bytes > 1e6 ? " (" + (f.bytes / 1e6).toFixed(0) + " MB)" : "") }));
  box.append(el("p", { class: "muted small", text: "Thư mục: " + j.result.folder }));
}

async function calibrate() {
  const ctxA = new (window.AudioContext || window.webkitAudioContext)();
  const t0 = ctxA.currentTime + 0.6, step = 0.6, clicks = [];
  for (let i = 0; i < 8; i++) {
    const at = t0 + i * step; clicks.push(at);
    const o = ctxA.createOscillator(), g = ctxA.createGain();
    o.frequency.value = 1500; g.gain.setValueAtTime(0.0001, at); g.gain.exponentialRampToValueAtTime(0.5, at + 0.002); g.gain.exponentialRampToValueAtTime(0.0001, at + 0.05);
    o.connect(g).connect(ctxA.destination); o.start(at); o.stop(at + 0.06);
  }
  S.calib = { ctx: ctxA, taps: [] };
  $("calibMsg").textContent = "Nghe và nhấn Space theo từng tiếng tích…";
  await new Promise((res) => setTimeout(res, (0.6 + 8 * step + 0.8) * 1000));
  const taps = S.calib ? S.calib.taps : []; S.calib = null; ctxA.close();
  const d = [];
  for (const tp of taps) { const near = clicks.reduce((a, c) => (Math.abs(c - tp) < Math.abs(a - tp) ? c : a)); if (Math.abs(tp - near) < 0.3) d.push((tp - near) * 1000); }
  if (d.length < 5) { $("calibMsg").textContent = "Chỉ nhận " + d.length + " lần bấm khớp: thử lại."; return; }
  d.sort((x, y) => x - y);
  const med = Math.max(0, Math.round(d[Math.floor(d.length / 2)]));
  S.latency = med; $("latency").value = String(med); localStorage.setItem("bokin-latency", String(med));
  $("calibMsg").textContent = "Trễ trung vị " + med + " ms (" + d.length + " lần bấm). Đã đặt bù trễ " + med + " ms.";
}

bind();
requestAnimationFrame(tick);
start();
