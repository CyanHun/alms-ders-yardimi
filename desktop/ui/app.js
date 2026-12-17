"use strict";
// ---------------------------------------------------------------- anahtar ve API
const TOKEN = (() => {
  const m = location.hash.match(/t=([\w-]+)/);
  if (m) { sessionStorage.setItem("t", m[1]); history.replaceState(null, "", "#ozet"); return m[1]; }
  return sessionStorage.getItem("t") || "";
})();

window.TOKEN = TOKEN; // modul sayfalari (ayni kaynak iframe) API'ye bununla erisir

// ---------------------------------------------------------------- temalar
const THEMES = [
  { id: "galaksi", name: "Galaksi", note: "Cyan nebula, yıldızlar", bg: "radial-gradient(circle at 80% 10%,#0e7490,transparent 55%),radial-gradient(circle at 10% 100%,#4c1d95,transparent 55%),#050816", card: "rgba(17,25,52,.8)", acc: "#22d3ee" },
  { id: "gece", name: "Cyan Gece", note: "Sade ve düz", bg: "#0b1016", card: "#121a24", acc: "#22d3ee" },
  { id: "nebula", name: "Nebula", note: "Mor–cyan uzay", bg: "radial-gradient(circle at 85% 0%,#a21caf,transparent 55%),radial-gradient(circle at 0% 100%,#0891b2,transparent 55%),#0a0618", card: "rgba(32,18,66,.8)", acc: "#22d3ee" },
  { id: "okyanus", name: "Okyanus", note: "Koyu turkuaz", bg: "radial-gradient(circle at 90% 0%,#0f766e,transparent 55%),#021417", card: "#062a31", acc: "#2dd4bf" },
  { id: "amoled", name: "AMOLED", note: "Tam siyah", bg: "#000", card: "#0d1116", acc: "#22d3ee" },
  { id: "aydinlik", name: "Aydınlık", note: "Açık, cyan vurgulu", bg: "linear-gradient(135deg,#eef6fb,#d9eef7)", card: "#fff", acc: "#0891b2" },
];
function applyTheme(id) {
  id = THEMES.some((t) => t.id === id) ? id : "galaksi";
  document.documentElement.dataset.theme = id;
  localStorage.setItem("tema", id);
}
applyTheme(localStorage.getItem("tema") || "galaksi"); // acilista titreme olmasin
function renderThemes() {
  const cur = document.documentElement.dataset.theme;
  const html = THEMES.map((t) => `<button class="theme ${t.id === cur ? "on" : ""}" data-theme-pick="${t.id}">
      <div class="pv" style="background:${t.bg}"><u style="background:${t.card}"></u><i style="background:${t.acc};box-shadow:0 0 10px ${t.acc}"></i></div>
      <b>${esc(t.name)}</b><small>${esc(t.note)}</small></button>`).join("");
  if ($("#themes").innerHTML !== html) $("#themes").innerHTML = html;
}

async function api(path, method = "GET", body = null) {
  const opts = { method, headers: { "X-App-Token": TOKEN } };
  if (body !== null) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
  const r = await fetch(path, opts);
  const js = await r.json().catch(() => ({}));
  if (!r.ok || js.ok === false) throw new Error(js.error || ("HTTP " + r.status));
  return js;
}

// ---------------------------------------------------------------- yardimcilar
const $ = (s) => document.querySelector(s);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nowTr = () => Date.now() / 1000 + 3 * 3600; // ALMS saatleri Turkiye yerel (UTC+3)
function hms(s) {
  if (s == null) return "–";
  s = Math.max(0, Math.round(s)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(x).padStart(2, "0");
}
function dur(s) {
  s = Math.max(0, Math.round(s)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
  if (h) return `${h} sa ${m} dk`; if (m) return `${m} dk ${x} sn`; return `${x} sn`;
}
let toastTimer;
function toast(msg, ms = 3500) { const t = $("#toast"); t.textContent = msg; t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => t.hidden = true, ms); }
function confirmBox(text, yesLabel = "Kapat", danger = true) {
  return new Promise((res) => {
    const d = $("#confirm"); $("#confirm-text").textContent = text; $("#confirm-yes").textContent = yesLabel;
    $("#confirm-yes").className = "btn " + (danger ? "danger" : "primary");
    d.onclose = () => res(d.returnValue === "yes"); d.showModal();
  });
}
const almsChip = (l) => {
  const cls = l.almsResult === "Tamamladı" ? "ok" : l.almsResult === "Başarısız" ? "bad" : "blue";
  return `<span class="chip ${cls}">ALMS: ${esc(l.almsResult)}</span>`;
};

// ---------------------------------------------------------------- durum
let S = null;
let view = "ozet";

async function load() {
  try {
    S = await api("/api/state");
    render();
  } catch (e) {
    if (String(e.message).includes("yetkisiz")) document.body.innerHTML = "<p style='padding:30px'>Oturum anahtarı geçersiz. Uygulamayı yeniden açın.</p>";
  }
}

function render() {
  const loggedIn = S.app.loggedIn;
  $("#login-view").hidden = loggedIn;
  $("#app-view").hidden = !loggedIn;
  if (!loggedIn) return;
  $("#demo-banner").hidden = !S.app.demo;
  const err = S.account.error;
  $("#login-banner").hidden = !err; if (err) $("#login-banner").textContent = "ALMS'ye giriş yapılamadı: " + err;
  $("#app-ver").textContent = "Sürüm " + S.app.version;
  $("#loading-banner").hidden = !(S.summary.scanning || (!S.summary.lastScanTs && !err));
  $("#who-name").textContent = S.account.fullName || S.account.username || "—";
  $("#who-avatar").textContent = (S.account.fullName || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toLocaleUpperCase("tr");
  if (S.settings.theme && S.settings.theme !== document.documentElement.dataset.theme) applyTheme(S.settings.theme);
  $("#who-no").textContent = S.account.studentNo || "";
  const slots = Object.values(S.slots), open = slots.filter((x) => x.active).length;
  $("#nav-slots").textContent = open ? `${open}/${slots.length}` : "";
  $("#nav-todo").textContent = S.summary.incompleteReplayable || "";
  const dot = $("#run-dot"), txt = $("#run-text");
  dot.className = "dot " + (err ? "bad" : open ? "ok" : "warn");
  txt.textContent = err ? "ALMS hatası" : open ? `${open} ders izleniyor` : (S.settings.autoNext ? "Bekliyor" : "Otomatik kapalı");
  renderModulesNav();
  renderUpdateBanner();
  document.querySelectorAll(".nav").forEach((a) => a.classList.toggle("on", a.dataset.view === view));
  const page = view.startsWith("m-") ? "modul" : view;
  document.querySelectorAll("[data-page]").forEach((p) => p.hidden = p.dataset.page !== page);
  if (view.startsWith("m-")) {
    const src = `/modules/${encodeURIComponent(view.slice(2))}/index.html`;
    if (!$("#module-frame").src.endsWith(src)) $("#module-frame").src = src;
  }
  // Ders listesinde bolme secilirken (acilir menu odakta) yeniden cizme: secim sifirlanmasin
  if (view === "dersler" && document.activeElement && document.activeElement.tagName === "SELECT") return;
  ({ ozet: renderOzet, bolmeler: renderSlots, dersler: renderLessons, ayarlar: renderSettings, hesap: renderAccount,
     materyaller: renderMaterialsSettings }[view] || (() => {}))();
}

// ---------------------------------------------------------------- ozet
function renderOzet() {
  const s = S.summary, slots = Object.values(S.slots);
  $("#k-total").textContent = s.total; $("#k-done").textContent = s.completed;
  $("#k-todo").textContent = s.incompleteReplayable; $("#k-slots").textContent = `${slots.filter((x) => x.active).length} / ${slots.length}`;
  const lives = S.lessons.filter((l) => l.phase === "live" || l.phase === "upcoming").sort((a, b) => a.startTs - b.startTs);
  const nl = $("#next-live");
  if (!lives.length) nl.innerHTML = '<span class="muted">Planlanmış canlı ders yok.</span>';
  else {
    const l = lives[0], left = l.startTs - nowTr();
    nl.innerHTML = `<div class="live-next"><b>${esc(l.courseTitle)}</b><div>${esc(l.name)}</div>
      <div class="countdown">${l.phase === "live" ? "● Şu an canlı" : esc(dur(left)) + " sonra"}</div>
      <div class="muted">${esc(l.scheduleText)} · ${S.settings.autoLive ? "otomatik girilecek" : "otomatik giriş kapalı"}</div></div>`;
  }
  const st = S.settings;
  $("#auto-summary").innerHTML = [
    [st.autoNext, "7/24 otomatik izleme"], [st.autoLive, "Canlı derse otomatik giriş"],
    [!st.showWindows, "Pencereler gizli"], [true, `Hedef: ders kriteri${st.marginPct ? " + %" + st.marginPct : ""}`],
  ].map(([on, t]) => `<li class="${on ? "on" : ""}">${esc(t)}</li>`).join("");
  const by = {};
  for (const l of S.lessons) { (by[l.courseTitle] ||= { t: 0, d: 0 }).t++; if (l.isCompleted) by[l.courseTitle].d++; }
  $("#course-progress").innerHTML = Object.entries(by).map(([c, v]) => {
    const p = v.t ? Math.round(100 * v.d / v.t) : 0;
    return `<div class="cp-row"><span class="name">${esc(c)}</span><div class="bar"><i class="${p === 100 ? "ok" : ""}" style="width:${p}%"></i></div><span class="muted">${v.d}/${v.t}</span></div>`;
  }).join("") || '<span class="muted">Ders yok.</span>';
}

// ---------------------------------------------------------------- bolmeler
function renderSlots() {
  $("#slots").innerHTML = Object.values(S.slots).map((sl) => {
    if (!sl.active) return `<div class="slot empty"><div><b>Bölme ${sl.slot}</b></div><div>Boş</div></div>`;
    const l = sl.lesson, p = sl.player || {};
    const live = l.phase === "live" && !l.isCompleted;
    const pos = p.duration ? Math.min(100, 100 * p.position / p.duration) : 0;
    const tgt = l.target || 0, cur = l.isPctType ? l.replayProgress : null;
    return `<div class="slot on ${live ? "live" : ""}">
      <div class="slot-top"><b>Bölme ${sl.slot}</b>
        ${p.playing === false ? '<span class="chip warn">Duraklatıldı</span>' : live ? '<span class="chip live">Canlı</span>' : '<span class="chip ok">Oynuyor</span>'}
        <button class="btn sm danger" data-close="${sl.slot}" data-unsaved="${p.unsavedSeconds || 0}">Kapat</button></div>
      <div class="course">${esc(l.courseTitle)}</div><div class="lname" title="${esc(l.name)}">${esc(l.name)}</div>
      <div class="bar" title="Kayıttaki konum"><i style="width:${pos}%"></i></div>
      <div class="muted small">${hms(p.position)} / ${hms(p.duration)}</div>
      <div class="metrics">
        <div><span>Bu oturum</span>${hms(p.sessionSeconds)}</div>
        <div><span>Henüz sayılmayan</span>${hms(p.unsavedSeconds)}</div>
        <div><span>Tekrar / hedef</span>${cur == null ? "katılım" : `%${cur} / %${tgt}`}</div>
      </div>
      ${cur == null ? "" : `<div class="bar" title="Tekrar izleme oranı"><i class="${cur >= tgt ? "ok" : ""}" style="width:${Math.min(100, cur)}%"></i><div class="mark" style="left:${Math.min(99.5, tgt)}%"></div></div>`}
      <div>${almsChip(l)} <span class="muted small">${sl.elapsedMin} dk açık</span></div>
    </div>`;
  }).join("");
}

// ---------------------------------------------------------------- dersler
let lessonFilter = "todo";
function renderLessons() {
  const q = $("#lesson-q").value.trim().toLocaleLowerCase("tr");
  const openIn = {}; for (const sl of Object.values(S.slots)) if (sl.active) openIn[sl.lesson.activityId] = sl.slot;
  const list = S.lessons.filter((l) => {
    if (lessonFilter === "todo" && (l.isCompleted || l.phase === "upcoming")) return false;
    if (lessonFilter === "done" && !l.isCompleted) return false;
    if (lessonFilter === "upcoming" && !(l.phase === "upcoming" || l.phase === "live")) return false;
    return !q || (l.name + " " + l.courseTitle).toLocaleLowerCase("tr").includes(q);
  });
  const groups = {}; for (const l of list) (groups[l.courseTitle] ||= []).push(l);
  const slotOpts = Object.values(S.slots).sort((a, b) => a.active - b.active)
    .map((sl) => `<option value="${sl.slot}">Bölme ${sl.slot}${sl.active ? " (değiştir)" : ""}</option>`).join("");
  $("#lessons").innerHTML = Object.entries(groups).map(([c, ls]) => `<div class="course-block"><h3>${esc(c)} (${ls.length})</h3>${ls.map((l) => {
    const here = openIn[l.activityId];
    let line2;
    if (l.phase === "upcoming") line2 = `<span class="chip blue">${esc(l.scheduleText)}</span> <span class="muted">henüz yapılmadı</span>`;
    else if (l.isPctType) line2 = `Sayılan %${l.progress} (canlı %${l.liveProgress}, tekrar %${l.replayProgress}) · hedef %${l.target}` +
      (l.replayNeeded > 0 ? ` · <span style="color:var(--warn)">tekrar %${l.target}'e çıkmalı (kalan %${l.replayNeeded})</span>` : "");
    else line2 = "Yüzde aranmıyor, katılım yeterli";
    const canOpen = l.virtualClassRemoteId && l.phase !== "upcoming";
    return `<div class="lesson"><div class="t"><b title="${esc(l.name)}">${esc(l.name)}</b><small>${esc(l.completionTypeLabel)}</small></div>
      <div class="p"><div class="line">${almsChip(l)} ${l.phase === "live" ? '<span class="chip live">● Canlı</span>' : ""} ${l.isCompleted ? '<span class="chip ok">Hedefe ulaştı</span>' : ""}</div>
        <div class="line">${line2}</div></div>
      <div class="a">${here ? `<span class="chip ok">▶ Bölme ${here}</span>` : canOpen ? `<select data-slotsel="${esc(l.activityId)}">${slotOpts}</select><button class="btn sm" data-open="${esc(l.activityId)}">Aç</button>` : ""}</div></div>`;
  }).join("")}</div>`).join("") || '<div class="card muted">Filtreye uygun ders yok.</div>';
}

// ---------------------------------------------------------------- ayarlar ve hesap
let modsKey = "";
function renderModulesNav() {
  const mods = S.modules || [], key = JSON.stringify(mods);
  if (key === modsKey) return;
  modsKey = key;
  $("#nav-modules").innerHTML = mods.map((m) => `<a href="#m-${esc(m.id)}" data-view="m-${esc(m.id)}" class="nav">${esc(m.icon)} ${esc(m.title)}</a>`).join("");
}

function renderUpdateBanner() {
  const u = S.update || {}, b = $("#update-banner");
  let html = "";
  if (u.status === "installing") html = "Güncelleme kuruluyor; uygulama kapanıp yeni sürümle açılacak.";
  else if (u.draining) html = "Güncelleme hazırlanıyor: açık bölmeler ALMS'nin sayım bloğu tamamlandıkça kapatılıyor (en fazla ~5 dk).";
  else if ((u.status === "available" || u.status === "ready") && u.mode !== "otomatik")
    html = `Yeni sürüm hazır: ${esc(u.latest)} (şu an ${esc(u.current)}) <button class="btn sm primary" id="u-install-banner">Güncelle</button>`;
  b.hidden = !html; if (html && b.innerHTML !== html) b.innerHTML = html;
}

function renderUpdateCard() {
  const u = S.update || {};
  $("#u-version").textContent = "Sürüm " + (u.current || S.app.version);
  const text = { checking: "denetleniyor…", uptodate: "güncel", available: `yeni sürüm var: ${u.latest}`,
    downloading: `indiriliyor %${u.progress || 0}`, ready: `yeni sürüm indirildi: ${u.latest}`, installing: "kuruluyor…",
    error: "hata: " + (u.error || ""), idle: "" }[u.status] || "";
  $("#u-status").textContent = text + (u.checkedAt ? ` · son denetim ${new Date(u.checkedAt * 1000).toLocaleTimeString("tr-TR")}` : "");
  $("#u-install").hidden = !(u.status === "available" || u.status === "ready");
  if (document.activeElement !== $("#u-mode")) $("#u-mode").value = S.settings.updateMode || "otomatik";
  if (document.activeElement !== $("#u-url")) $("#u-url").value = S.settings.updateUrl || "";
}

function renderSettings() {
  renderThemes();
  renderUpdateCard();
  const st = S.settings, sys = S.system, sl = $("#s-slots");
  if (document.activeElement !== sl) { sl.max = st.maxSlots; sl.value = st.slotCount; }
  $("#s-slots-val").textContent = sl.value;
  $("#s-slots-suggest").textContent = `Önerileni kullan (${sys.suggested})`;
  $("#s-sys").textContent = `Bu bilgisayar: ${sys.cores} çekirdek, ${(sys.totalMb / 1024).toFixed(1)} GB RAM (şu an ${(sys.availableMb / 1024).toFixed(1)} GB boş). Öneri: ${sys.suggested} ders. ${sys.reason}`;
  for (const [id, key] of [["#s-autonext", "autoNext"], ["#s-autolive", "autoLive"], ["#s-show", "showWindows"]]) $(id).checked = !!st[key];
  if (document.activeElement !== $("#s-margin")) $("#s-margin").value = st.marginPct;
}
function renderAccount() {
  $("#a-name").textContent = S.account.fullName || "–"; $("#a-no").textContent = S.account.studentNo || S.account.username || "–";
}

async function saveSettings(body) {
  try {
    const r = await api("/api/settings", "POST", body);
    toast(r.note || "Ayarlar kaydedildi."); await load();
  } catch (e) { toast("Hata: " + e.message); await load(); }
}

// ---------------------------------------------------------------- materyaller
const M = { courses: null, classId: null, items: [], sel: new Set(), loading: false, doneCount: -1, collapsed: new Set(), seen: new Set() };
const mb = (b) => b >= 1e6 ? (b / 1e6).toFixed(1).replace(".", ",") + " MB" : Math.max(1, Math.round(b / 1e3)) + " KB";

function renderMaterialsSettings() {
  const st = S.settings;
  $("#m-dir").textContent = st.downloadDir;
  if (document.activeElement !== $("#m-split")) $("#m-split").checked = !!st.splitWeeks;
  if (document.activeElement !== $("#m-assign")) $("#m-assign").checked = !!st.includeAssignments;
  $("#m-pick").disabled = !st.canPickFolder;
  $("#m-pick").title = st.canPickFolder ? "" : "Sadece uygulama penceresinde";
  if (!M.courses) loadCourses();
}

async function loadCourses() {
  M.courses = [];
  try {
    M.courses = (await api("/api/materials")).courses;
    $("#m-courses").innerHTML = M.courses.length ? `<button data-mcourse="ALL">Tüm dersler</button>` +
      M.courses.map((c) => `<button data-mcourse="${esc(c.classId)}">${esc(c.title)}</button>`).join("")
      : '<span class="muted">Ders yok.</span>';
    markActiveCourse();
  } catch (e) { M.courses = null; toast("Dersler alınamadı: " + e.message); }
}

async function loadMaterials(refresh = false) {
  if (!M.classId) return;
  M.loading = true;
  if (!M.items.length) $("#m-list").innerHTML = '<span class="muted">Yükleniyor…</span>';
  try {
    M.items = (await api(`/api/materials?classId=${encodeURIComponent(M.classId)}${refresh ? "&refresh=1" : ""}`)).items;
    const keys = new Set(M.items.map((i) => i.key));
    for (const k of [...M.sel]) if (!keys.has(k)) M.sel.delete(k);
    // Ilk gorulen gruplar kapali baslar (haftalar; Tum derslerde dersler de). Kullanicinin actiklari acik kalir.
    for (const i of M.items) {
      const groups = [gKey(i.courseTitle, i.weekName)];
      if (M.classId === "ALL") groups.push(gKey(i.courseTitle));
      for (const g of groups) if (!M.seen.has(g)) { M.seen.add(g); M.collapsed.add(g); }
    }
    renderMaterialList();
  } catch (e) { $("#m-list").textContent = "Materyaller alınamadı: " + e.message; }
  finally { M.loading = false; }
}

function jobChip(it) {
  if (it.job === "downloading") return '<span class="chip blue">İniyor…</span>';
  if (it.job === "queued") return '<span class="chip blue">Sırada</span>';
  if (it.job === "error") return '<span class="chip bad">Hata</span>';
  if (it.downloaded) return '<span class="chip ok">İndirildi ✓</span>';
  return "";
}

function markActiveCourse() {
  document.querySelectorAll("#m-courses button").forEach((b) => b.classList.toggle("on", b.dataset.mcourse === M.classId));
  $("#m-list-card").hidden = !M.classId;
}

const gKey = (course, week) => week == null ? "c|" + course : "w|" + course + "|" + week;
function groupItems(key) {
  const [kind, course, week] = key.split("|");
  return M.items.filter((i) => i.courseTitle === course && (kind === "c" || i.weekName === week));
}
function groupHead(cls, key, title, list) {
  const visible = list.filter((i) => !($("#m-hide-done").checked && i.downloaded));
  const allSel = visible.length > 0 && visible.every((i) => M.sel.has(i.key));
  const done = list.filter((i) => i.downloaded).length;
  const open = !M.collapsed.has(key);
  return `<div class="grp ${cls}"><button class="tg" data-toggle="${esc(key)}" aria-label="${open ? "Kapat" : "Aç"}">${open ? "▾" : "▸"}</button>
    <input type="checkbox" data-mgroup="${esc(key)}" ${allSel ? "checked" : ""}> <span>${esc(title)}</span>
    <span class="cnt">${list.length} dosya · ${mb(list.reduce((a, i) => a + i.size, 0))}</span>
    ${done ? `<span class="chip ok done">${done === list.length ? "Hepsi indirildi ✓" : done + " indirildi"}</span>` : ""}</div>`;
}
function fileRow(it, indent) {
  return `<label class="file ${indent}"><input type="checkbox" data-mkey="${esc(it.key)}" ${M.sel.has(it.key) ? "checked" : ""}>
    <div class="n"><b title="${esc(it.fileName)}">${esc(it.fileName)}</b><small>${esc(it.activityName)}${it.activityType === "Assignment" ? " · ödev" : ""}</small></div>
    <span class="sz">${mb(it.size)}</span><span>${jobChip(it)}</span></label>`;
}

function renderMaterialList() {
  if (!M.classId) return;
  const hideDone = $("#m-hide-done").checked;
  const items = M.items.filter((i) => !(hideDone && i.downloaded));
  const all = M.classId === "ALL";
  if (!items.length) {
    $("#m-list").innerHTML = `<span class="muted">${M.items.length ? "Hepsi indirilmiş." : "İndirilebilir dosya yok."}</span>`;
  } else {
    const byCourse = {};
    for (const it of items) ((byCourse[it.courseTitle] ||= {})[it.weekName] ||= []).push(it);
    let html = "";
    for (const [course, weeks] of Object.entries(byCourse)) {
      const ck = gKey(course);
      if (all) html += groupHead("course", ck, course, groupItems(ck));
      if (all && M.collapsed.has(ck)) continue;
      for (const [week, list] of Object.entries(weeks)) {
        const wk = gKey(course, week);
        html += groupHead("week", wk, week, groupItems(wk));
        if (!M.collapsed.has(wk)) html += list.map((it) => fileRow(it, "indent")).join("");
      }
    }
    $("#m-list").innerHTML = html;
  }
  const chosen = M.items.filter((i) => M.sel.has(i.key));
  $("#m-sel-info").textContent = chosen.length ? `${chosen.length} dosya · ${mb(chosen.reduce((a, i) => a + i.size, 0))}` : "";
  $("#m-download").disabled = !chosen.length;
  $("#m-all").checked = items.length > 0 && items.every((i) => M.sel.has(i.key));
}

async function loadDownloads() {
  if (view !== "materyaller") return;
  try {
    const d = await api("/api/downloads");
    const c = d.counts || {};
    $("#d-counts").textContent = Object.keys(c).length ?
      `${c.done || 0} indi · ${c.skipped || 0} zaten vardı · ${(c.queued || 0) + (c.downloading || 0)} sürüyor · ${c.error || 0} hata` : "";
    $("#d-list").innerHTML = d.jobs.map((j) => {
      const p = j.total ? Math.min(100, 100 * j.bytes / j.total) : (j.status === "done" ? 100 : 0);
      const label = { queued: "Sırada", downloading: Math.round(p) + "%", done: "İndi", skipped: "Zaten vardı", error: "Hata" }[j.status];
      return `<div class="job"><div class="n"><b>${esc(j.fileName)}</b><small title="${esc(j.error || j.path)}">${esc(j.error || j.path)}</small></div>
        <div><div class="bar"><i class="${j.status === "done" || j.status === "skipped" ? "ok" : ""}" style="width:${j.status === "skipped" ? 100 : p}%"></i></div>
          <span class="muted small">${label}</span></div>
        ${j.status === "done" || j.status === "skipped" ? `<button class="btn sm" data-reveal="${esc(j.path)}">Klasörde göster</button>` : "<span></span>"}</div>`;
    }).join("") || '<span class="muted">Henüz indirme yok.</span>';
    const finished = (c.done || 0) + (c.skipped || 0) + (c.error || 0);
    if (finished !== M.doneCount) { M.doneCount = finished; if (M.classId && !M.loading) loadMaterials(); }
  } catch (e) { /* sessiz */ }
}

document.addEventListener("change", (ev) => {
  const t = ev.target;
  if (t.dataset.mkey) { t.checked ? M.sel.add(t.dataset.mkey) : M.sel.delete(t.dataset.mkey); renderMaterialList(); }
  else if (t.dataset.mgroup) {
    const hideDone = $("#m-hide-done").checked;
    for (const it of groupItems(t.dataset.mgroup).filter((i) => !(hideDone && i.downloaded))) t.checked ? M.sel.add(it.key) : M.sel.delete(it.key);
    renderMaterialList();
  }
  else if (t.id === "m-all") {
    const hideDone = $("#m-hide-done").checked;
    for (const it of M.items.filter((i) => !(hideDone && i.downloaded))) t.checked ? M.sel.add(it.key) : M.sel.delete(it.key);
    renderMaterialList();
  }
  else if (t.id === "m-hide-done") renderMaterialList();
  else if (t.id === "m-split") saveSettings({ splitWeeks: t.checked }).then(() => loadMaterials());
  else if (t.id === "m-assign") saveSettings({ includeAssignments: t.checked }).then(() => loadMaterials(true));
});

// ---------------------------------------------------------------- kayitlar
async function loadLogs() {
  if (view !== "kayitlar") return;
  try {
    const js = await api(`/api/logs?lines=400&level=${$("#log-level").value}`);
    const box = $("#logs"), atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    box.innerHTML = js.lines.map((l) => `<div class="${l.includes(" ERROR ") ? "e" : l.includes(" WARNING ") ? "w" : l.includes(" DEBUG ") ? "d" : ""}">${esc(l)}</div>`).join("") || "Henüz kayıt yok.";
    if (atBottom) box.scrollTop = box.scrollHeight;
  } catch (e) { $("#logs").textContent = "Kayıtlar alınamadı: " + e.message; }
}

// ---------------------------------------------------------------- olaylar
function route() { view = (location.hash.replace("#", "") || "ozet"); if (S) render(); loadLogs(); loadDownloads(); }
window.addEventListener("hashchange", route);

$("#login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const btn = $("#l-btn"), err = $("#l-err");
  btn.disabled = true; btn.textContent = "ALMS'ye bağlanılıyor…"; err.hidden = true;
  try {
    await api("/api/login", "POST", { username: $("#l-user").value.trim(), password: $("#l-pass").value });
    $("#l-pass").value = ""; location.hash = "#ozet"; await load(); toast("Giriş başarılı. Dersler taranıyor…");
  } catch (e) { err.textContent = e.message; err.hidden = false; }
  finally { btn.disabled = false; btn.textContent = "Giriş yap"; }
});

document.addEventListener("click", async (ev) => {
  const t = ev.target.closest("button"); if (!t) return;
  try {
    if (t.dataset.act === "fill") { const r = await api("/api/fill", "POST", {}); toast(`${r.opened.length} ders açıldı.`); }
    else if (t.dataset.act === "close-all") {
      const unsaved = Object.values(S.slots).reduce((a, s) => a + ((s.player || {}).unsavedSeconds || 0), 0);
      if (await confirmBox(`Bütün bölmeler kapatılsın mı?${unsaved > 30 ? ` ALMS'nin henüz saymadığı toplam ${dur(unsaved)} kaybolacak.` : ""}`, "Hepsini kapat"))
        await api("/api/close", "POST", { slot: 0 });
    }
    else if (t.dataset.act === "sync") { toast("Yüzdeler ALMS'den güncelleniyor…"); const r = await api("/api/sync", "POST", {}); toast(`${r.syncedCount} ders güncellendi.`); }
    else if (t.dataset.act === "refresh") { await api("/api/refresh", "POST", {}); toast("Ders listesi yenilendi."); }
    else if (t.dataset.close) {
      const u = +t.dataset.unsaved;
      if (u < 30 || await confirmBox(`Bölme ${t.dataset.close} kapatılsın mı? ALMS'nin henüz saymadığı ${dur(u)} kaybolacak (bir sonraki 5 dk 10 sn'lik blok ${dur(310 - u)} sonra tamamlanıyor).`))
        await api("/api/close", "POST", { slot: +t.dataset.close });
    }
    else if (t.dataset.open) {
      const sel = document.querySelector(`select[data-slotsel="${CSS.escape(t.dataset.open)}"]`);
      t.disabled = true; await api("/api/open", "POST", { slot: +sel.value, activityId: t.dataset.open }); toast(`Bölme ${sel.value}'de açıldı.`);
    }
    else if (t.id === "s-slots-suggest") await saveSettings({ slotCount: S.system.suggested });
    else if (t.dataset.mcourse) {
      const same = M.classId === t.dataset.mcourse;
      M.classId = same ? null : t.dataset.mcourse;  // secili derse tekrar basinca secim kalkar, liste kapanir
      M.items = []; M.sel.clear(); M.collapsed.clear(); M.seen.clear();
      markActiveCourse();
      if (M.classId) await loadMaterials();
    }
    else if (t.dataset.toggle) {
      M.collapsed.has(t.dataset.toggle) ? M.collapsed.delete(t.dataset.toggle) : M.collapsed.add(t.dataset.toggle);
      renderMaterialList(); return;
    }
    else if (t.id === "m-expand") { M.collapsed.clear(); renderMaterialList(); return; }
    else if (t.id === "m-collapse") {
      for (const i of M.items) { if (M.classId === "ALL") M.collapsed.add(gKey(i.courseTitle)); M.collapsed.add(gKey(i.courseTitle, i.weekName)); }
      renderMaterialList(); return;
    }
    else if (t.id === "m-everything") {
      t.disabled = true; toast("Bütün derslerin materyalleri listeleniyor…");
      const items = (await api("/api/materials?classId=ALL")).items, todo = items.filter((i) => !i.downloaded);
      t.disabled = false;
      if (!todo.length) { toast("Bütün materyaller zaten indirilmiş."); return; }
      const courses = new Set(todo.map((i) => i.courseTitle)).size;
      if (await confirmBox(`${courses} dersten ${todo.length} dosya (${mb(todo.reduce((a, i) => a + i.size, 0))}) indirilsin mi? Zaten inmiş ${items.length - todo.length} dosya atlanacak. Klasör: ${S.settings.downloadDir}`, "İndir", false)) {
        const r = await api("/api/download", "POST", { classId: "ALL", all: true });
        toast(`${r.added} dosya indirme sırasına eklendi.`); loadDownloads();
      }
    }
    else if (t.id === "m-refresh") { M.courses = null; await loadCourses(); await loadMaterials(true); }
    else if (t.id === "m-download") {
      const r = await api("/api/download", "POST", { classId: M.classId, keys: [...M.sel] });
      toast(r.added ? `${r.added} dosya indirme sırasına eklendi.` : "Seçilenler zaten sırada."); M.sel.clear(); renderMaterialList(); loadDownloads();
    }
    else if (t.id === "m-open") await api("/api/open-folder", "POST", {});
    else if (t.dataset.reveal) await api("/api/open-folder", "POST", { path: t.dataset.reveal });
    else if (t.id === "m-pick") {
      const r = await api("/api/pick-folder", "POST", {});
      if (r.path) { await saveSettings({ downloadDir: r.path }); loadMaterials(); }
    }
    else if (t.id === "m-preset-app") { await saveSettings({ downloadDir: S.settings.folderPresets.app }); loadMaterials(); }
    else if (t.id === "m-preset-win") { await saveSettings({ downloadDir: S.settings.folderPresets.windows }); loadMaterials(); }
    else if (t.id === "d-clear") { await api("/api/downloads/clear", "POST", {}); loadDownloads(); }
    else if (t.id === "u-check") { toast("Güncelleme denetleniyor…"); const r = await api("/api/update/check", "POST", {}); toast(r.available ? `Yeni sürüm var: ${r.latest}` : (r.status === "error" ? "Denetlenemedi: " + r.error : "Uygulama güncel.")); }
    else if (t.id === "u-install" || t.id === "u-install-banner") {
      const unsaved = Object.values(S.slots).reduce((a, s) => a + ((s.player || {}).unsavedSeconds || 0), 0);
      if (await confirmBox(`Güncelleme indirilip kurulsun mu? Uygulama kapanıp yeni sürümle açılacak.${unsaved > 30 ? ` Açık bölmelerde ALMS'nin henüz saymadığı ${dur(unsaved)} kaybolacak (beklemek istersen "Otomatik" modu bölmeleri sayım bloğu sonunda kapatır).` : ""}`, "Güncelle", false)) {
        await api("/api/update/install", "POST", {}); toast("Güncelleme hazırlanıyor…");
      }
    }
    else if (t.id === "u-url-save") await saveSettings({ updateUrl: $("#u-url").value.trim() });
    else if (t.dataset.themePick) { applyTheme(t.dataset.themePick); renderThemes(); await saveSettings({ theme: t.dataset.themePick }); }
    else if (t.id === "logout-btn") {
      if (await confirmBox("Çıkış yapılsın mı? Açık dersler kapanır ve şifren bu bilgisayardaki Windows kasasından silinir.", "Çıkış yap")) {
        await api("/api/logout", "POST", {}); toast("Çıkış yapıldı.");
      }
    }
    else if (t.parentElement && t.parentElement.id === "lesson-filter") {
      lessonFilter = t.dataset.f; document.querySelectorAll("#lesson-filter button").forEach((b) => b.classList.toggle("on", b === t));
    }
  } catch (e) { toast("Hata: " + e.message); }
  load();
});

$("#lesson-q").addEventListener("input", () => S && renderLessons());
$("#s-slots").addEventListener("input", (e) => $("#s-slots-val").textContent = e.target.value);
$("#s-slots").addEventListener("change", (e) => saveSettings({ slotCount: +e.target.value }));
$("#s-autonext").addEventListener("change", (e) => saveSettings({ autoNext: e.target.checked }));
$("#s-autolive").addEventListener("change", (e) => saveSettings({ autoLive: e.target.checked }));
$("#s-show").addEventListener("change", (e) => saveSettings({ showWindows: e.target.checked }));
$("#s-margin").addEventListener("change", (e) => saveSettings({ marginPct: +e.target.value }));
$("#log-level").addEventListener("change", loadLogs);
$("#u-mode").addEventListener("change", (e) => saveSettings({ updateMode: e.target.value }));

route();
load();
setInterval(load, 3000);
setInterval(loadDownloads, 1500);
setInterval(() => { if ($("#log-auto").checked) loadLogs(); }, 4000);
