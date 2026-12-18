"use strict";
const TOKEN = (() => {
  const m = location.hash.match(/t=([\w-]+)/);
  if (m) { sessionStorage.setItem("t", m[1]); history.replaceState(null, "", "#ozet"); return m[1]; }
  return sessionStorage.getItem("t") || "";
})();

window.TOKEN = TOKEN; // modul sayfalari (ayni kaynak iframe) API'ye bununla erisir

const THEMES = [
  { id: "galaksi", name: "Galaksi", note: "Samanyolu, yıldızlar", bg: "url(/ui/marka/galaksi.svg) 70% 50% / cover,#050816", card: "rgba(17,25,52,.8)", acc: "#22d3ee" },
  { id: "gece", name: "Cyan Gece", note: "Karanlık gece gökyüzü", bg: "url(/ui/marka/gece.svg) 60% 50% / cover,#03060d", card: "rgba(9,16,30,.85)", acc: "#22d3ee" },
  { id: "nebula", name: "Nebula", note: "Renkli bulutlar, derin uzay", bg: "url(/ui/marka/nebula.svg) 50% 40% / cover,#0a0618", card: "rgba(32,18,66,.8)", acc: "#22d3ee" },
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
    d.returnValue = "";
    d.onclose = () => res(d.returnValue === "yes"); d.showModal();
  });
}
const almsChip = (l) => {
  const cls = l.almsResult === "Tamamladı" ? "ok" : l.almsResult === "Başarısız" ? "bad" : "blue";
  return `<span class="chip ${cls}">ALMS: ${esc(l.almsResult)}</span>`;
};

let S = null;
let view = "ozet";

// Kisayol duzeni: yerel degisiklik numarasi (navRev) ve sunucunun onayladigi son numara (navAck).
// Kaydetme surerken ya da istek baslarken bekleyen kayit varsa gelen durum eski olabilir; yerel duzen korunur.
let navRev = 0, navAck = 0, navLocal = null, navSending = false;
const navClone = (o) => JSON.parse(JSON.stringify(o));

async function load() {
  const rev = navRev, clean = navAck === navRev;
  try {
    const st = await api("/api/state");
    if (navLocal && st?.settings && (!clean || rev !== navRev)) {
      st.settings.navOrder = navClone(navLocal.navOrder);
      st.settings.navGroups = navClone(navLocal.navGroups);
    }
    S = st;
    render();
  } catch (e) {
    if (String(e.message).includes("yetkisiz")) document.body.innerHTML = "<p style='padding:30px'>Oturum anahtarı geçersiz. Uygulamayı yeniden açın.</p>";
  }
}

function render() {
  const loggedIn = S.app.loggedIn;
  if (MP.id && (!loggedIn || MP.owner !== S.account.username)) {
    $("#module-frame").src = "about:blank";
    MP.id = null;
  }
  $("#login-view").hidden = loggedIn;
  $("#app-view").hidden = !loggedIn;
  if (!loggedIn) { renderSavedAccounts(); return; }
  $("#nav-mods").textContent = (S.modules || []).length || "";
  $("#demo-banner").hidden = !S.app.demo;
  const err = S.account.error;
  $("#login-banner").hidden = !err; if (err) $("#login-banner").textContent = "ALMS'ye giriş yapılamadı: " + err;
  $("#app-ver").textContent = "Sürüm " + S.app.version;
  $("#loading-banner").hidden = !(S.summary.scanning || (!S.summary.lastScanTs && !err));
  $("#who-name").textContent = S.account.fullName || S.account.username || "—";
  $("#who-avatar").textContent = ini(S.account.fullName || S.account.username);
  if (S.settings.theme && S.settings.theme !== document.documentElement.dataset.theme) applyTheme(S.settings.theme);
  $("#who-no").textContent = S.account.studentNo || "";
  const slots = Object.values(S.slots), open = slots.filter((x) => x.active).length;
  $("#nav-slots").textContent = open ? `${open}/${slots.length}` : "";
  $("#nav-todo").textContent = S.summary.incompleteReplayable || "";
  const dot = $("#run-dot"), txt = $("#run-text");
  dot.className = "dot " + (err ? "bad" : open ? "ok" : "warn");
  txt.textContent = err ? "ALMS hatası" : open ? `${open} ders izleniyor` : (S.settings.autoNext ? "Bekliyor" : "Otomatik kapalı");
  $("#safe-mode").hidden = !S.safeMode;
  renderModulesNav();
  renderUpdateBanner();
  document.querySelectorAll(".nav").forEach((a) => a.classList.toggle("on", a.dataset.view === view));
  const page = view.startsWith("m-") ? "modul" : view;
  document.querySelectorAll("[data-page]").forEach((p) => p.hidden = p.dataset.page !== page);
  if (view.startsWith("m-")) renderModulePage(view.slice(2));
  // Ders listesinde bolme secilirken (acilir menu odakta) yeniden cizme: secim sifirlanmasin
  if (view === "dersler" && document.activeElement && document.activeElement.tagName === "SELECT") return;
  ({ ozet: renderOzet, bolmeler: renderSlots, dersler: renderLessons, ayarlar: renderSettings, hesap: renderAccount,
     materyaller: renderMaterialsSettings, moduller: renderModules }[view] || (() => {}))();
}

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
    [st.showWindows, st.modePending ? "Pencere değişikliği bekliyor" :
      st.showWindows ? (slots.some(x => x.active) ? "Ders pencereleri görünür · Alt+Tab" : "Pencere gösterimi açık · Aktif ders yok") : "Ders pencereleri gizli"], [true, `Hedef: ders kriteri${st.marginPct ? " + %" + st.marginPct : ""}`],
  ].map(([on, t]) => `<li class="${on ? "on" : ""}">${esc(t)}</li>`).join("");
  const by = {};
  for (const l of S.lessons) { (by[l.courseTitle] ||= { t: 0, d: 0 }).t++; if (l.isCompleted) by[l.courseTitle].d++; }
  $("#course-progress").innerHTML = Object.entries(by).map(([c, v]) => {
    const p = v.t ? Math.round(100 * v.d / v.t) : 0;
    return `<div class="cp-row"><span class="name">${esc(c)}</span><div class="bar"><i class="${p === 100 ? "ok" : ""}" style="width:${p}%"></i></div><span class="muted">${v.d}/${v.t}</span></div>`;
  }).join("") || '<span class="muted">Ders yok.</span>';
}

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

let modsKey = "";
const modIcon = (m) => m.iconUrl ? `<img class="nlogo" src="${esc(m.iconUrl)}" alt="">` : m.icon && !m.icon.includes(".") ? `<span class="nicon">${esc(m.icon)}</span>` : '<svg class="ic"><use href="#i-modul"/></svg>';
const ini = (n) => String(n || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toLocaleUpperCase("tr");
const rail = $("#nav-scroll");
const coreLinks = Array.from(rail.children);
let moving = null, suppressNav = false;
const groupsOf = () => Array.isArray(S?.settings?.navGroups) ? S.settings.navGroups : [];
const catSel = (id) => `.nav-cat[data-group="${CSS.escape(id)}"]`;
function renderModulesNav() {
  const mods = (S.modules || []).filter(m=>m.sidebar!==false), order = S.settings.navOrder || [], groups = groupsOf();
  const key = JSON.stringify([mods,order,groups]);
  if (key === modsKey || moving) return;
  modsKey = key;
  const links = [...coreLinks];
  for (const m of mods) {
    const a = document.createElement("a");
    a.className = "nav mod";
    a.dataset.view = "m-" + m.id;
    a.href = "#" + a.dataset.view;
    a.style.setProperty("--mc", m.accent || "var(--accent)");
    a.innerHTML = modIcon(m) + "<span class='nav-title'>" + esc(m.title) + "</span>";
    links.push(a);
  }
  const rank = el => order.includes(el.dataset.view) ? order.indexOf(el.dataset.view) : order.length;
  for (const a of links) {
    a.draggable = false;
    a.title = a.textContent.trim() + " · Sıralamak için basılı tut veya Alt + ↑ / ↓ kullan · Kategori için sağ tıkla";
  }
  const sorted = links.sort((a,b) => rank(a)-rank(b));
  const owner = new Map();
  for (const g of groups) for (const v of g.items || []) if (!owner.has(v)) owner.set(v, g.id);
  const kids = sorted.filter(a => !owner.has(a.dataset.view));
  for (const g of groups) {
    const sec = document.createElement("div");
    sec.className = "nav-cat" + (g.collapsed ? " closed" : "");
    sec.dataset.group = g.id;
    const head = document.createElement("button");
    head.type = "button";
    head.className = "nav-cat-head";
    head.setAttribute("aria-expanded", String(!g.collapsed));
    head.title = g.name + " · Aç/kapat için tıkla, düzenlemek için sağ tıkla";
    const name = document.createElement("span"); name.className = "nav-cat-name"; name.textContent = g.name;
    const cnt = document.createElement("span"); cnt.className = "nav-cat-count";
    const body = document.createElement("div");
    body.className = "nav-cat-body";
    body.hidden = !!g.collapsed;
    // Kategori ici sira kaydedilen g.items sirasini izler
    const gi = g.items || [];
    body.append(...sorted.filter(a => owner.get(a.dataset.view) === g.id)
      .sort((a, b) => gi.indexOf(a.dataset.view) - gi.indexOf(b.dataset.view)));
    cnt.textContent = body.children.length;
    head.append(name, cnt);
    sec.append(head, body);
    kids.push(sec);
  }
  const pos = rail.scrollTop;
  rail.replaceChildren(...kids);
  rail.scrollTop = pos;
}
function navState() {
  const navOrder = Array.from(rail.querySelectorAll(".nav"), el=>el.dataset.view);
  const shown = new Set(navOrder);
  const navGroups = groupsOf().map(g => {
    const body = rail.querySelector(catSel(g.id) + " > .nav-cat-body");
    const items = body ? Array.from(body.querySelectorAll(".nav"), el=>el.dataset.view) : [];
    // Gizli/kapali modullerin atamasi kaybolmasin
    return {...g, items: [...items, ...(g.items || []).filter(v => !shown.has(v))]};
  });
  return {navOrder, navGroups};
}
// Kayitlar sirayla gider; her seferinde en guncel yerel duzen gonderilir, eski istek yeniyi ezemez.
function pushNav(st) {
  navLocal = navClone(st);
  navRev++;
  if (!navSending) flushNav();
}
async function flushNav() {
  navSending = true;
  try {
    while (navAck < navRev) {
      const rev = navRev, body = navClone(navLocal);
      try { await api("/api/settings", "POST", body); navAck = rev; }
      catch (e) {
        navAck = navRev; navLocal = null;
        toast("Kısayol düzeni kaydedilemedi: " + e.message);
        navSending = false; modsKey = ""; await load(); return;
      }
    }
  } finally { navSending = false; }
}
function saveNav(reset=false) {
  const st = navState();
  // Sifirla: kisayol sirasi varsayilana doner, kategoriler ve icerikleri korunur
  if (reset) st.navOrder = [];
  S.settings.navOrder = st.navOrder;
  S.settings.navGroups = st.navGroups;
  modsKey = "";
  if (reset) {
    renderModulesNav();
    rail.querySelectorAll(".nav").forEach(a => a.classList.toggle("on", a.dataset.view === view));
  } else rail.querySelectorAll(".nav-cat").forEach(s => s.querySelector(".nav-cat-count").textContent = s.querySelector(".nav-cat-body").children.length);
  pushNav(st);
}
function saveGroups(mutate, focusId=null) {
  const st = navState();
  const groups = st.navGroups.map(g => ({...g, items: [...g.items]}));
  mutate(groups);
  S.settings.navOrder = st.navOrder;
  S.settings.navGroups = groups;
  modsKey = "";
  renderModulesNav();
  rail.querySelectorAll(".nav").forEach(a => a.classList.toggle("on", a.dataset.view === view));
  if (focusId) rail.querySelector(catSel(focusId) + " > .nav-cat-head")?.focus();
  pushNav({navOrder: st.navOrder, navGroups: groups});
}
const cleanName = (v) => String(v || "").replace(/\s+/g, " ").trim();
function nameBox(title, value="", exceptId=null) {
  return new Promise((res) => {
    const d = $("#cat-dialog"), inp = $("#cat-name"), err = $("#cat-err");
    $("#cat-title").textContent = title;
    inp.value = value; err.hidden = true; d.returnValue = "";
    $("#cat-no").onclick = () => d.close("no");
    $("#cat-form").onsubmit = (e) => {
      const n = cleanName(inp.value), low = n.toLocaleLowerCase("tr"), low2 = n.toLowerCase();
      const msg = !n ? "Kategori adı boş olamaz." : n.length > 40 ? "Kategori adı en fazla 40 karakter olabilir."
        : /[\u0000-\u001f\u007f-\u009f]/.test(n) ? "Kategori adı geçersiz karakter içeriyor."
        : groupsOf().some(g => g.id !== exceptId && (g.name.toLocaleLowerCase("tr") === low || g.name.toLowerCase() === low2)) ? "Bu adla bir kategori zaten var." : "";
      if (msg) { e.preventDefault(); err.textContent = msg; err.hidden = false; inp.focus(); }
    };
    d.onclose = () => res(d.returnValue === "yes" ? cleanName(inp.value) : null);
    d.showModal(); inp.focus(); inp.select();
  });
}
const newGroupId = () => "g-" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
async function addGroup(view=null) {
  if (groupsOf().length >= 30) { toast("En fazla 30 kategori oluşturulabilir."); return; }
  const name = await nameBox(view ? "Yeni kategoriye taşı" : "Kategori ekle");
  if (!name) return;
  const id = newGroupId();
  await saveGroups(gs => {
    if (view) for (const g of gs) g.items = g.items.filter(v => v !== view);
    gs.push({id, name, collapsed: false, items: view ? [view] : []});
  }, id);
}
function assignView(view, gid) {
  saveGroups(gs => {
    for (const g of gs) g.items = g.items.filter(v => v !== view);
    gs.find(g => g.id === gid)?.items.push(view);
  });
}
async function renameGroup(gid) {
  const g = groupsOf().find(x => x.id === gid);
  if (!g) return;
  const name = await nameBox("Kategoriyi yeniden adlandır", g.name, gid);
  if (name && name !== g.name) await saveGroups(gs => { const x = gs.find(y => y.id === gid); if (x) x.name = name; }, gid);
}
async function deleteGroup(gid) {
  const g = groupsOf().find(x => x.id === gid);
  if (!g) return;
  if (!await confirmBox(`“${g.name}” kategorisi silinsin mi? İçindeki kısayollar silinmez, kategorisiz listeye geri döner.`, "Sil")) return;
  await saveGroups(gs => { const i = gs.findIndex(y => y.id === gid); if (i >= 0) gs.splice(i, 1); });
}
const navMenu = $("#nav-menu");
function closeNavMenu() { if (!navMenu.hidden) { navMenu.hidden = true; navMenu.replaceChildren(); } }
function openNavMenu(x, y, items) {
  navMenu.replaceChildren(...items.map(it => {
    if (it === "-") { const s = document.createElement("div"); s.className = "ctx-sep"; s.setAttribute("role", "separator"); return s; }
    const b = document.createElement("button");
    b.type = "button"; b.setAttribute("role", "menuitem"); b.textContent = it.label;
    if (it.danger) b.classList.add("danger");
    b.onclick = () => { closeNavMenu(); it.run(); };
    return b;
  }));
  // Dar pencerede de tum secenekler erisilebilir kalsin: menu ekrana sigar, tasarsa kaydirilir
  navMenu.style.maxHeight = Math.max(80, innerHeight - 8) + "px";
  navMenu.style.maxWidth = Math.max(120, innerWidth - 8) + "px";
  navMenu.style.overflowY = "auto";
  navMenu.hidden = false;
  const r = navMenu.getBoundingClientRect();
  navMenu.style.left = Math.max(4, Math.min(x, innerWidth - r.width - 4)) + "px";
  navMenu.style.top = Math.max(4, Math.min(y, innerHeight - r.height - 4)) + "px";
  navMenu.querySelector("button")?.focus();
}
navMenu.addEventListener("keydown", e => {
  const btns = [...navMenu.querySelectorAll("button")], i = btns.indexOf(document.activeElement);
  if (e.key === "Escape" || e.key === "Tab") { e.preventDefault(); closeNavMenu(); }
  else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    btns[(i + (e.key === "ArrowDown" ? 1 : -1) + btns.length) % btns.length]?.focus();
  }
});
document.addEventListener("pointerdown", e => { if (!navMenu.contains(e.target)) closeNavMenu(); }, true);
window.addEventListener("resize", closeNavMenu);
window.addEventListener("blur", closeNavMenu);
rail.addEventListener("scroll", closeNavMenu);
rail.addEventListener("contextmenu", e => {
  if (moving?.active) return;
  e.preventDefault();
  const link = e.target.closest(".nav"), head = e.target.closest(".nav-cat-head");
  let x = e.clientX, y = e.clientY;
  if (!x && !y) { const r = (link || head || rail).getBoundingClientRect(); x = r.left + 16; y = r.top + Math.min(r.height, 30); }
  const add = {label: "Kategori ekle", run: () => addGroup()};
  if (head) {
    const gid = head.parentNode.dataset.group;
    openNavMenu(x, y, [{label: "Yeniden adlandır", run: () => renameGroup(gid)},
      {label: "Sil (kısayollar korunur)", danger: true, run: () => deleteGroup(gid)}, "-", add]);
  } else if (link) {
    const view = link.dataset.view, cur = link.closest(".nav-cat")?.dataset.group;
    const items = groupsOf().filter(g => g.id !== cur).map(g => ({label: `“${g.name}” kategorisine taşı`, run: () => assignView(view, g.id)}));
    items.push({label: "Yeni kategoriye taşı…", run: () => addGroup(view)});
    if (cur) items.push("-", {label: "Kategoriden çıkar", run: () => assignView(view, null)});
    // Ray doluyken bos alan kalmayabilir; kategori ekleme kisayol menusunden de erisilir
    items.push("-", add);
    openNavMenu(x, y, items);
  } else openNavMenu(x, y, [add]);
});
rail.addEventListener("click", e => {
  const head = e.target.closest(".nav-cat-head");
  if (!head || suppressNav) return;
  const gid = head.parentNode.dataset.group;
  saveGroups(gs => { const g = gs.find(x => x.id === gid); if (g) g.collapsed = !g.collapsed; }, gid);
});
$("#nav-reset").onclick=()=>saveNav(true);
rail.addEventListener("keydown",e=>{
  if(!e.altKey || !["ArrowUp","ArrowDown"].includes(e.key))return;
  const a=e.target.closest(".nav");
  if(!a)return;
  e.preventDefault();
  const up=e.key==="ArrowUp";
  const neighbor=up?a.previousElementSibling:a.nextElementSibling;
  if(!neighbor||!neighbor.matches(".nav"))return;
  if(up)neighbor.before(a);else neighbor.after(a);
  a.focus();saveNav();
});
rail.addEventListener("click",e=>{
  if(suppressNav){e.preventDefault();e.stopPropagation();}
},true);
rail.addEventListener("pointerdown",e=>{
  const el=e.target.closest(".nav");
  if(!el||e.button!==0||moving||!e.isPrimary)return;
  const drag=moving={el,id:e.pointerId,y:e.clientY,start:e.clientY,active:false};
  drag.timer=setTimeout(()=>{
    drag.active=true;
    rail.setPointerCapture(drag.id);
    el.classList.add("sorting");
    const tick=()=>{
      if(moving!==drag)return;
      const box=rail.getBoundingClientRect();
      if(drag.y<box.top+28)rail.scrollTop-=7;
      if(drag.y>box.bottom-28)rail.scrollTop+=7;
      const y=Math.min(box.bottom-1,Math.max(box.top+1,drag.y));
      const target=document.elementFromPoint(box.left+box.width/2,y)?.closest(".nav");
      if(target && target!==el && rail.contains(target)){
        const r=target.getBoundingClientRect();
        if(y<r.top+r.height/2)target.before(el);else target.after(el);
      }
      const bounds=el.getBoundingClientRect();
      drag.shift=(drag.shift||0)+y-bounds.top-bounds.height/2;
      el.style.transform="translateY("+drag.shift+"px)";
      requestAnimationFrame(tick);
    };
    tick();
  },260);
});
window.addEventListener("pointermove",e=>{
  if(!moving||moving.id!==e.pointerId)return;
  moving.y=e.clientY;
  if(!moving.active&&Math.abs(moving.y-moving.start)>8)finishNav(e,true);
});
function finishNav(e,cancel){
  if(!moving||e.pointerId!==moving.id)return;
  const d=moving;
  moving=null;clearTimeout(d.timer);
  if(!d.active)return;
  d.el.classList.remove("sorting");d.el.style.transform="";
  suppressNav=true;setTimeout(()=>suppressNav=false,100);
  if(cancel){modsKey="";renderModulesNav()}else saveNav();
}
window.addEventListener("pointerup",e=>finishNav(e,false));
window.addEventListener("pointercancel",e=>finishNav(e,true));
window.addEventListener("blur",()=>{if(moving)finishNav({pointerId:moving.id},true)});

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
}

function renderSettings() {
  renderThemes();
  renderUpdateCard();
  const st = S.settings, sys = S.system, sl = $("#s-slots");
  if (document.activeElement !== sl) { sl.max = st.maxSlots; sl.value = st.slotCount; }
  $("#s-slots-val").textContent = sl.value;
  $("#s-slots-suggest").textContent = `Önerileni kullan (${sys.suggested})`;
  $("#performance").textContent = `İşlemci %${sys.cpu} · RAM %${sys.ram} · Cyan ana süreç ${sys.appMb} MB · Alt süreçlerle ≈ ${sys.treeMb} MB`;
  $("#s-sys").textContent = `Bu bilgisayar: ${sys.cores} çekirdek, ${(sys.totalMb / 1024).toFixed(1)} GB RAM (şu an ${(sys.availableMb / 1024).toFixed(1)} GB boş). Öneri: ${sys.suggested} ders. ${sys.reason}`;
  $("#s-apply-mode").hidden = !st.modePending;
  $("#s-start").disabled = !st.canStart;
  $("#ram-hint").textContent = st.smartRam
    ? `Otomatik tekrar sınırı ${st.ramLimit || st.slotCount} / ${st.slotCount}. Canlı dersler korunur. Bellek rahatlayınca sınır kademeli yükselir.`
    : "Bellek azaldığında eşzamanlı tekrar sayısını azaltır. En az bir bölme kullanılabilir kalır.";
  $("#tray-hint").textContent = st.closeToTray
    ? "Çarpı pencereyi gizler, dersler devam eder. Tepsi simgesine tıklayarak aç veya sağ tıklayıp Çık’ı seç."
    : "Çarpı uygulamayı tamamen kapatır. Tepsi simgesi Cyan açık kaldığı sürece görünür.";
  for (const [id, key] of [["#s-start", "startLogin"], ["#s-notify", "notifications"], ["#s-ram", "smartRam"], ["#s-tray", "closeToTray"], ["#s-autonext", "autoNext"], ["#s-autolive", "autoLive"], ["#s-show", "showWindows"]]) $(id).checked = !!st[key];
  if (document.activeElement !== $("#s-margin")) $("#s-margin").value = st.marginPct;
}

async function saveSettings(body) {
  try {
    const r = await api("/api/settings", "POST", body);
    toast(r.note || "Ayarlar kaydedildi."); await load();
    if (r.restartNeeded) await applyWindowMode();
    return r;
  } catch (e) { toast("Hata: " + e.message); await load(); }
}
async function applyWindowMode() {
  const unsaved = Object.values(S.slots).reduce((a, s) => a + ((s.player || {}).unsavedSeconds || 0), 0);
  const open = Object.values(S.slots).filter((x) => x.active).length;
  if (!(await confirmBox(`Pencere modunu değiştirmek için tarayıcı yeniden başlatılacak. ${open} açık ders kapanacak. 7/24 açıksa uygun tekrarlar otomatik açılır. Elle açtığın dersleri yeniden seçmen gerekebilir. Devam edilsin mi?${unsaved > 30 ? ` ALMS'nin henüz saymadığı toplam ${dur(unsaved)} kaybolur.` : ""}`, "Şimdi uygula", false))) return;
  toast("Pencere modu uygulanıyor…");
  await api("/api/windows/apply", "POST", {});
}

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

function accRow(x, login) {
  const u = esc(x.username);
  return `<div class="acc-row ${x.active ? "on" : ""}"><div class="avatar">${esc(ini(x.name || x.username))}</div>
    <div><b>${esc(x.name || x.username)}</b><small>Öğrenci no ${u}</small></div>
    <div class="acts">${login ? `<button class="btn sm primary" data-acc-switch="${u}">Giriş</button>`
      : x.active ? '<span class="chip ok">Etkin</span>' : `<button class="btn sm" data-acc-switch="${u}"><svg class="ic"><use href="#i-gec"/></svg>Geç</button>`}
      ${login ? "" : `<button class="btn sm danger" data-acc-remove="${u}" title="Hesabı kaldır"><svg class="ic"><use href="#i-cop"/></svg></button>`}</div></div>`;
}
function renderSavedAccounts() {
  const accs = (S && S.accounts) || [], box = $("#l-saved");
  box.hidden = !accs.length;
  const html = accs.length ? '<p class="muted small" style="margin:0">Kayıtlı hesaplar</p>' + accs.map((x) => accRow(x, true)).join("") : "";
  if (box.innerHTML !== html) box.innerHTML = html;
}
function renderAccount() {
  const a = S.account, accs = S.accounts || [], open = Object.values(S.slots).filter((x) => x.active).length;
  const hero = a.username ? `<div class="avatar">${esc(ini(a.fullName || a.username))}</div>
    <div><h2>${esc(a.fullName || a.username)}</h2><span class="chip ok">Etkin hesap</span></div>
    <div><button class="btn danger sm" id="logout-btn">Çıkış yap ve şifreyi sil</button></div>
    <div class="meta" style="grid-column:2/4"><span>Öğrenci no <b>${esc(a.studentNo || a.username)}</b></span><span>Okul <b>Kapadokya Üniversitesi</b></span>
      <span>Şifre <b>Windows Kimlik Bilgisi Yöneticisi'nde (şifreli)</b></span>
      <span>Dersler <b>${S.summary.completed} / ${S.summary.total} tamamlandı</b></span><span>Açık bölme <b>${open}</b></span></div>`
    : '<div class="acc-empty">Etkin hesap yok.</div>';
  if ($("#acc-hero").innerHTML !== hero) $("#acc-hero").innerHTML = hero;
  const list = accs.map((x) => accRow(x, false)).join("") || '<span class="muted">Kayıtlı hesap yok.</span>';
  if ($("#acc-list").innerHTML !== list) $("#acc-list").innerHTML = list;
  if (!$("#acc-add").hidden) {
    const w = Object.values(S.slots).filter((x) => x.active).length;
    $("#acc-warn").textContent = w ? `Şu an ${w} ders açık. Yeni hesaba geçince açık dersler hemen kapatılır, indirmeler iptal edilir.` : "Yeni hesap eklenince bu hesaba geçilir; eski hesap kayıtlı kalır.";
  }
}
function showSwitching(on, text = "") {
  let o = $("#switching");
  if (!on) { if (o) o.remove(); return; }
  if (!o) { o = document.createElement("div"); o.id = "switching"; o.className = "switching"; document.body.appendChild(o); }
  o.innerHTML = `<div><span class="spinner"></span><span>${esc(text)}</span></div>`;
}
async function workSummary() {
  const open = Object.values(S.slots).filter((x) => x.active).length;
  let dl = 0;
  try { const c = (await api("/api/downloads")).counts || {}; dl = (c.queued || 0) + (c.downloading || 0); } catch (e) { /* sessiz */ }
  return [open ? `${open} açık ders` : "", dl ? `${dl} indirme` : ""].filter(Boolean).join(" ve ");
}
async function guardedAccountAction(text, fn) {
  const w = await workSummary();
  if (w && !(await confirmBox(`${w} var. ${text} Bunlar hemen durdurulur: açık dersler kapatılır, indirmeler iptal edilir. Devam edilsin mi?`, "Devam et", false))) return false;
  showSwitching(true, "Hesap değiştiriliyor…");
  try { await fn(); } finally { showSwitching(false); }
  return true;
}
async function switchAccount(u) {
  const wasLogin = !S.app.loggedIn;
  if (wasLogin) { try { await api("/api/accounts/switch", "POST", { username: u }); location.hash = "#ozet"; toast("Giriş yapıldı. Dersler taranıyor…"); } catch (e) { const err = $("#l-err"); err.textContent = e.message; err.hidden = false; } return; }
  const ok = await guardedAccountAction("Hesap değişiyor.", async () => {
    const r = await api("/api/accounts/switch", "POST", { username: u });
    toast(`Hesap değişti${r.closedLessons ? `; ${r.closedLessons} ders kapatıldı` : ""}${r.cancelledDownloads ? `, ${r.cancelledDownloads} indirme iptal edildi` : ""}.`);
  });
  if (ok) { M.courses = null; M.classId = null; M.items = []; }
}
async function removeAccount(u) {
  const x = (S.accounts || []).find((a) => a.username === u);
  const active = x && x.active;
  if (!(await confirmBox(`${x && x.name ? x.name : u} hesabı kaldırılsın mı? Şifresi bu bilgisayardaki Windows kasasından silinir.${active ? " Etkin hesap olduğu için açık dersler kapanır ve indirmeler iptal edilir." : ""}`, "Hesabı kaldır"))) return;
  if (active) await guardedAccountAction("Etkin hesap kaldırılıyor.", () => api("/api/accounts/remove", "POST", { username: u }));
  else await api("/api/accounts/remove", "POST", { username: u });
  toast("Hesap kaldırıldı.");
}
$("#acc-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const btn = $("#acc-save"), err = $("#acc-err"); err.hidden = true;
  const body = { username: $("#acc-user").value.trim(), password: $("#acc-pass").value };
  btn.disabled = true;
  try {
    const ok = await guardedAccountAction("Yeni hesaba geçiliyor.", async () => {
      const r = await api("/api/login", "POST", body);
      toast(`Hesap eklendi ve etkinleştirildi${r.closedLessons ? `; ${r.closedLessons} ders kapatıldı` : ""}.`);
    });
    if (ok) { $("#acc-form").reset(); $("#acc-add").hidden = true; M.courses = null; M.classId = null; M.items = []; }
  } catch (e) { err.textContent = e.message; err.hidden = false; }
  finally { btn.disabled = false; }
  load();
});
document.querySelector(".side-foot").addEventListener("click", () => { location.hash = "#hesap"; });

const MP = { id: null, tab: "ana", formKey: "" };
function renderModulePage(id) {
  const m = (S.modules || []).find((x) => x.id === id);
  if (!m) { $("#mp-title").textContent = "Modül bulunamadı"; return; }
  if (MP.id !== id) {
    MP.id = id; MP.owner = S.account.username; MP.tab = "ana"; MP.formKey = "";
    const frame = $("#module-frame");
    frame.src = `/modules/${encodeURIComponent(id)}/index.html`;
    frame.onload = () => { try { frame.contentDocument.documentElement.dataset.theme = document.documentElement.dataset.theme; } catch (e) { /* sessiz */ } };
  }
  const tile = $("#mp-icon");
  if (m.accent) tile.style.setProperty("--mc", m.accent);
  const ic = m.iconUrl ? `<img src="${esc(m.iconUrl)}" alt="">` : m.icon ? esc(m.icon) : '<svg class="ic"><use href="#i-modul"/></svg>';
  if (tile.innerHTML !== ic) tile.innerHTML = ic;
  $("#mp-title").textContent = m.title; $("#mp-sub").textContent = `v${m.version}`;
  $("#mp-tab-ayar").hidden = !m.hasSettings;
  document.querySelectorAll("[data-mptab]").forEach((b) => b.classList.toggle("on", b.dataset.mptab === MP.tab));
  $("#module-frame").hidden = MP.tab !== "ana";
  $("#mp-settings").hidden = MP.tab !== "ayar";
  try { const f = $("#module-frame").contentDocument; if (f && f.documentElement.dataset.theme !== document.documentElement.dataset.theme) f.documentElement.dataset.theme = document.documentElement.dataset.theme; } catch (e) { /* sessiz */ }
  if (MP.tab === "ayar" && MP.formKey !== id) loadModuleSettings(id);
}
async function loadModuleSettings(id) {
  MP.formKey = id;
  const box = $("#mp-settings");
  try {
    const r = await api(`/api/modules/${encodeURIComponent(id)}/settings`);
    let html = "", group = null;
    for (const f of r.schema) {
      if ((f.group || "") !== group) { group = f.group || ""; if (group) html += `<div class="fgroup">${esc(group)}</div>`; }
      const v = r.values[f.key], k = esc(f.key), help = f.help ? `<div class="help">${esc(f.help)}</div>` : "";
      let input;
      if (f.type === "toggle") input = `<label class="switch" style="padding:0;border:0;display:inline-grid"><input type="checkbox" data-fk="${k}" ${v ? "checked" : ""}><span></span><div></div></label>`;
      else if (f.type === "number") input = `<span><input type="number" data-fk="${k}" min="${f.min}" max="${f.max}" step="${f.step}" value="${esc(v)}"> ${esc(f.unit)}</span>`;
      else if (f.type === "select") input = `<select data-fk="${k}">${f.options.map((o) => `<option value="${esc(o.value)}" ${o.value === v ? "selected" : ""}>${esc(o.label)}</option>`).join("")}</select>`;
      else if (f.type === "secret") input = `<span><input type="password" data-fs="${k}" placeholder="${r.secrets[f.key] ? "Kayıtlı (değiştirmek için yaz)" : esc(f.placeholder || "")}" autocomplete="new-password">
          <span class="secret-state ${r.secrets[f.key] ? "ok" : "muted"}">${r.secrets[f.key] ? "● Windows kasasında kayıtlı" : "kayıtlı değil"}</span>
          ${r.secrets[f.key] ? `<button class="btn sm danger" data-fclear="${k}" type="button">Sil</button>` : ""}</span>`;
      else input = `<input type="text" data-fk="${k}" value="${esc(v)}" maxlength="${f.maxLength}" placeholder="${esc(f.placeholder || "")}">`;
      html += `<div class="fld"><label>${esc(f.label)}</label><div>${input}</div>${help}</div>`;
    }
    box.innerHTML = html + '<div class="row" style="margin-top:14px"><button class="btn primary" id="mp-save">Kaydet</button></div>';
  } catch (e) { box.textContent = "Ayarlar alınamadı: " + e.message; }
}
async function saveModuleSettings() {
  const values = {}, secrets = {};
  document.querySelectorAll("#mp-settings [data-fk]").forEach((el) => { values[el.dataset.fk] = el.type === "checkbox" ? el.checked : el.value; });
  document.querySelectorAll("#mp-settings [data-fs]").forEach((el) => { if (el.value) secrets[el.dataset.fs] = el.value; });
  await api(`/api/modules/${encodeURIComponent(MP.id)}/settings`, "POST", { values, secrets });
  toast("Modül ayarları kaydedildi."); MP.formKey = ""; loadModuleSettings(MP.id);
}

const MD = { list: [], catalog: [], sel: null, tab: "kurulu", dir: "" };
async function loadModules() {
  try {
    const r = await api("/api/modules");
    MD.list = r.modules;  MD.dir = r.extensionsDir;
    if (!MD.sel || !MD.list.some((m) => m.id === MD.sel)) MD.sel = MD.list.length ? MD.list[0].id : null;
    if (view === "moduller") renderModules();
  } catch (e) { toast("Modüller alınamadı: " + e.message); }
}
const modChips = (m) => [
  m.builtin ? '<span class="chip blue">Dahili</span>' : '<span class="chip">Harici</span>',
  m.error ? '<span class="chip bad">Hata</span>' : !m.enabled ? '<span class="chip warn">Kapalı</span>' : m.restartNeeded ? '<span class="chip warn">Yeniden başlat</span>' : '<span class="chip ok">Çalışıyor</span>',
].join(" ");
function storeAction(c) {
  return c.status==="Kurulu"
    ? `<button class="btn" data-installed="${esc(c.id)}">Kurulu ✓</button>`
    : `<button class="btn primary" data-store="${esc(c.id)}">${esc(c.status)}</button>`;
}
function showcase(m) {
  const shots = (m.screens||[]).map((url,i)=>`<button type="button" class="preview" data-shot="${i}" aria-label="Ekran görüntüsünü büyüt"><img alt="${esc(m.title)} önizlemesi" src="${esc(url)}"></button>`).join("");
  const features = (m.features||[]).map(f=>`<li>${esc(f)}</li>`).join("");
  return `${features?`<ul class="md-perms">${features}</ul>`:""}
    ${shots?`<h3>Ekran görüntüleri</h3><div class="previews">${shots}</div><small class="muted">Önizlemeyi büyütmek için seç.</small>`:""}
    ${m.source?`<p class="muted small">Kaynak kodu · <span class="repo-address">${esc(m.source)}</span></p>`:""}`;
}
function storeDetail(c) {
  return `
    <div class="md-head store-head"><div class="mtile big">${modIcon(c)}</div>
    <div><h2>${esc(c.title)}</h2><div class="sub">${esc(c.author)} · v${esc(c.version)} · ${esc(c.license)} <span class="chip ok">Resmî mağaza</span></div></div>
    ${storeAction(c)}</div>
    <p class="md-desc">${esc(c.description)}</p>${showcase(c)}
    <h3>Beyan edilen izinler</h3><ul class="md-perms">${c.permissions.map(p=>`<li>${esc(p)}</li>`).join("")}</ul>
    <div class="md-note">Bu sürümün dosyaları kurulumda denetlenir. Modül, Cyan ile aynı yetkilerle çalışır.</div>
    <details><summary>Paket bilgileri</summary><p class="repo-address">${esc(c.id)} · ${Math.ceil(c.size/1024)} KB<br>SHA-256 · ${esc(c.sha)}</p></details>`;
}
function renderModules() {
  document.querySelectorAll("[data-modtab]").forEach((b) => b.classList.toggle("on", b.dataset.modtab === MD.tab));
  $("#restart").classList.toggle("primary", MD.list.some(m=>m.restartNeeded));
  $("#mod-count").textContent = MD.list.length || "";
  const q = $("#mod-q").value.trim().toLocaleLowerCase("tr");
  const store = MD.tab === "kesfet";
  const list = (store ? MD.catalog : MD.list).filter(item =>
    [item.title,item.id,item.summary,item.description,item.author].join(" ").toLocaleLowerCase("tr").includes(q));
  const key = store ? "detail" : "sel";
  const m = list.find(item => item.id === MD[key]) || list[0];
  if (m) MD[key] = m.id;
  const refresh = $("#refresh-store");
  refresh.hidden = !store;
  const panel = $("#mod-rows");
  const rows = list.map(item => {
    const active = item === m;
    const badge = store ? item.status : "v"+item.version;
    return `<button class="mrow ${active?"on":""} ${!store&&!item.enabled?"off":""}"
      aria-pressed="${active}" ${store?"data-detail":"data-modsel"}="${esc(item.id)}">
      <div class="mtile">${modIcon(item)}</div>
      <div><b>${esc(item.title)}</b><small>${esc(item.summary || item.description || item.author || "Açıklama yok")}</small></div>
      <span class="chip">${esc(badge)}</span></button>`;
  }).join("") || '<span class="muted">'+(q?"Aramaya uyan modül yok.":store?"Mağaza boş.":"Henüz modül kurulu değil.")+'</span>';
  if (panel._rendered !== rows) {
    const top = panel.scrollTop;
    const focused = panel.contains(document.activeElement);
    panel.innerHTML = rows;
    panel._rendered = rows;
    panel.scrollTop = top;
    const current = panel.querySelector(".on");
    if (focused) current?.focus({preventScroll:true});
    if (current) {
      const box = current.getBoundingClientRect(), area = panel.getBoundingClientRect();
      if(box.top<area.top) panel.scrollTop += box.top-area.top;
      else if(box.bottom>area.bottom) panel.scrollTop += box.bottom-area.bottom;
    }
  }
  if (store) {
    const html = MD.message ? esc(MD.message) : m ? storeDetail(m) :
      (q ? "Aramaya uyan modül yok." : "Mağazada henüz modül yok.");
    if ($("#mod-detail")._rendered !== html) { $("#mod-detail").innerHTML = html; $("#mod-detail")._rendered=html; }
    return;
  }
  const detail = m ? `<div class="md-head"><div class="mtile big" ${m.accent ? `style="--mc:${esc(m.accent)}"` : ""}>${modIcon(m)}</div>
      <div><h2>${esc(m.title)}</h2><div class="sub"><span>v${esc(m.version)}</span>${m.author ? `<span>${esc(m.author)}</span>` : ""}${modChips(m)}</div></div></div>
    <div class="md-acts">
      ${m.hasPage ? `<button class="btn primary" data-modopen="${esc(m.id)}" ${m.running ? "" : "disabled"}><svg class="ic"><use href="#i-play"/></svg>Aç</button>` : ""}
      <button class="btn" data-modtoggle="${esc(m.id)}" data-on="${m.enabled ? 0 : 1}">${m.enabled ? "Devre dışı bırak" : "Etkinleştir"}</button>
      ${m.builtin ? "" : `<button class="btn" data-revoke="${esc(m.id)}">İzni kaldır</button><button class="btn danger" data-modremove="${esc(m.id)}"><svg class="ic"><use href="#i-cop"/></svg>Sil</button>`}</div>
    <p class="md-desc">${esc(m.description || "Bu modül için açıklama yazılmamış.")}</p>
    ${showcase(m)}
    <div class="md-tabs"><div><h3>Bilgiler</h3><dl class="md-kv">
        <dt>Kimlik</dt><dd>${esc(m.id)}</dd><dt>Sürüm</dt><dd>${esc(m.version)}</dd><dt>Yazar</dt><dd>${esc(m.author || "–")}</dd>
        <dt>Kaynak</dt><dd>${m.builtin ? "Uygulamayla gelir" : m.official ? "Resmî paketle eşleşiyor" : "Harici ZIP · İncelenmedi"}</dd>
        <dt>API uçları</dt><dd>${m.apiCount}</dd><dt>Sayfa</dt><dd>${m.hasPage ? "Var (sol menüde görünür)" : "Yok"}</dd>
        ${m.license ? `<dt>Lisans</dt><dd>${esc(m.license)}</dd>` : ""}${m.credits ? `<dt>Kaynak</dt><dd>${esc(m.credits)}</dd>` : ""}
        <dt>Ayarlar</dt><dd>${m.hasSettings ? "Var (modül sayfasında Ayarlar sekmesi)" : "Yok"}</dd>
        ${m.homepage ? `<dt>Adres</dt><dd>${esc(m.homepage)}</dd>` : ""}<dt>Konum</dt><dd>${esc(m.path)}</dd></dl></div>
      <div><h3>İzinler</h3>${m.permissions.length ? `<ul class="md-perms">${m.permissions.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>` : '<span class="muted">Modül bir izin belirtmemiş.</span>'}</div></div>
    ${m.error ? `<div class="md-note">Modül yüklenemedi: ${esc(m.error)}</div>` : ""}
    ${m.restartNeeded && !m.error ? '<div class="md-note">Değişikliği uygulamak için sağ üstten Yeniden başlat’ı seç.</div>' : ""}
    <div class="md-note">Modüller uygulamayla aynı yetkiyle çalışır; ALMS oturumunu ve bilgisayarındaki dosyaları kullanabilir. Sadece güvendiğin kaynaklardan modül ekle.</div>`
    : `<div class="mods-empty"><div class="mtile big"><svg class="ic"><use href="#i-modul"/></svg></div><b>${MD.list.length ? "Bir modül seç" : "Modül yok"}</b>
       <span>${MD.list.length ? "Ayrıntılarını burada göreceksin." : "Modüller uygulamaya yeni bölümler ekler. “Modül ekle” ile .zip paketi yükle."}</span></div>`;
  if ($("#mod-detail")._rendered !== detail) { $("#mod-detail").innerHTML = detail; $("#mod-detail")._rendered=detail; }
}
$("#mod-q").addEventListener("input", () => { MD.detail=null; renderModules(); });
$("#mod-file").addEventListener("change", async (ev) => {
  const file = ev.target.files[0]; ev.target.value = "";
  if (!file) return;
  try {
    const r = await fetch("/api/modules/inspect", { method: "POST", headers: { "X-App-Token": TOKEN, "Content-Type": "application/zip" }, body: file });
    const js = await r.json().catch(() => ({}));
    if (!r.ok || js.ok === false) throw new Error(js.error || "HTTP " + r.status);
    reviewPackage(js);
  } catch (e) { toast("Paket kabul edilmedi: " + e.message, 6000); }
});

function reviewPackage(js) {
    const m = js.manifest;
    $("#md-yes").textContent = "İzinleri onayla ve kur";
    $("#md-title").textContent = js.replaces ? "Modül güncellensin mi?" : "Modül kurulsun mu?";
    $("#md-body").innerHTML = `<dl class="md-kv" style="margin-bottom:12px"><dt>Ad</dt><dd><b>${esc(m.title)}</b></dd><dt>Sürüm</dt><dd>${esc(m.version)}${js.replaces ? ` (şimdiki: ${esc(js.replaces.version)})` : ""}</dd>
      <dt>Yazar</dt><dd>${esc(m.author || "–")}</dd><dt>Açıklama</dt><dd>${esc(m.description || "–")}</dd>
      <dt>İzinler</dt><dd>${m.permissions.length ? m.permissions.map(esc).join(", ") : "belirtilmemiş"}</dd></dl>
      ${js.warnings.map((w) => `<div class="md-note">${esc(w)}</div>`).join("")}
      <div class="md-note">Modül uygulamayla aynı yetkiyle çalışır: ALMS oturumunu ve bilgisayarındaki dosyaları kullanabilir. Sadece güvendiğin kişiden aldığın modülü kur.</div>`;
    if (m.screens?.length) $("#md-body").insertAdjacentHTML("beforeend",showcase(m));
    const d = $("#mod-dialog");
    d.returnValue = "";
    d.onclose = async () => {
      if (d.returnValue !== "yes") return;
      try {
        await api("/api/modules/install", "POST", { token: js.token, allowCode: true, permissions: m.permissions });
        toast("Modül kuruldu. Sağ üstten Yeniden başlat’ı seç.", 6000);
        MD.sel = m.id; MD.tab = "kurulu"; await loadModules();
      } catch (e) { toast("Kurulamadı: " + e.message); }
    };
    d.showModal();
}

async function refreshStore() {
  MD.message = "Mağaza yükleniyor…";
  renderModules();
  try {
    MD.catalog = (await api("/api/releases")).items;
    MD.message = "";
  } catch (e) { MD.message = "Mağazaya ulaşılamadı. " + e.message; }
  renderModules();
}

async function loadLogs() {
  if (view !== "kayitlar") return;
  try {
    const js = await api(`/api/logs?lines=400&level=${$("#log-level").value}`);
    const box = $("#logs"), atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    box.innerHTML = js.lines.map((l) => `<div class="${l.includes(" ERROR ") ? "e" : l.includes(" WARNING ") ? "w" : l.includes(" DEBUG ") ? "d" : ""}">${esc(l)}</div>`).join("") || "Henüz kayıt yok.";
    if (atBottom) box.scrollTop = box.scrollHeight;
  } catch (e) { $("#logs").textContent = "Kayıtlar alınamadı: " + e.message; }
}

function route() { view = (location.hash.replace("#", "") || "ozet"); if (S) render(); loadLogs(); loadDownloads(); if (view === "moduller") loadModules(); }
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
    else if (t.id === "s-apply-mode") await applyWindowMode();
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
    else if (t.id === "s-reset") {
      if (await confirmBox("Varsayılanlara dönülsün mü? Ders sınırı 1 olur ve diğer bölmeler kapanır. Akıllı RAM yönetimi, bildirimler, Windows ile başlatma ve tepsiye küçültme açılır. Tema Galaksi olur. İndirme klasörün korunur.", "Varsayılana dön", false))
        await saveSettings({ resetDefaults: true });
    }
    else if (t.dataset.accSwitch) await switchAccount(t.dataset.accSwitch);
    else if (t.dataset.accRemove) await removeAccount(t.dataset.accRemove);
    else if (t.id === "acc-add-btn") { $("#acc-add").hidden = !$("#acc-add").hidden; if (!$("#acc-add").hidden) { renderAccount(); $("#acc-user").focus(); } }
    else if (t.id === "acc-cancel") { $("#acc-add").hidden = true; $("#acc-err").hidden = true; $("#acc-form").reset(); }
    else if (t.id === "history") {
      const notes = $("#notes");
      notes.hidden = !notes.hidden;
      if (!notes.hidden) {
        notes.textContent = "Yükleniyor…";
        try {
          const r = await api("/api/releases");
          notes.textContent = r.history.map(h => `v${h.version} · ${h.date}\n${h.notes}`).join("\n\n") || "Sürüm bulunamadı.";
        } catch (e) { notes.textContent = e.message; }
      }
    }
    else if (t.dataset.detail || t.dataset.modsel) {
      MD[t.dataset.detail ? "detail" : "sel"] = t.dataset.detail || t.dataset.modsel;
      renderModules();
      const pane = $("#mod-detail");
      if (pane.getBoundingClientRect().top<0 || matchMedia("(max-width: 850px)").matches)
        pane.scrollIntoView({block:"start"});
      return;
    }
    else if (t.dataset.installed) {
      MD.tab="kurulu";MD.sel=t.dataset.installed;$("#mod-q").value="";await loadModules();return;
    }
    else if (t.dataset.shot!=null) {
      $("#shot-image").src=t.querySelector("img").src;
      $("#shot-dialog").showModal();return;
    }
    else if (t.dataset.store) {
      if (MD.downloading) return;
      MD.downloading = true;
      const label = t.textContent;
      t.disabled = true;
      t.textContent = "İndiriliyor…";
      try { reviewPackage(await api("/api/store/inspect", "POST", {id:t.dataset.store})); }
      finally { MD.downloading = false; t.disabled = false; t.textContent = label; }
    }
    else if (t.dataset.revoke && await confirmBox("İzin kaldırılsın mı? Çalışan kodu durdurmak için uygulamayı yeniden başlat.", "İzni kaldır")) {
      await api("/api/modules/revoke", "POST", {id:t.dataset.revoke});
      await loadModules();
      toast("İzin kaldırıldı. Uygulamayı yeniden başlat.");
    }
    else if (t.dataset.modtab === "kesfet" || t.id === "refresh-store") { MD.tab = "kesfet"; await refreshStore(); return; }
    else if (t.dataset.modtab) { MD.tab = t.dataset.modtab; renderModules(); return; }

    else if (t.id === "restart") {
      if (!await confirmBox("Cyan yeniden başlatılsın mı? Açık dersler kapatılır ve devam eden indirmeler kesilebilir. Kaydedilmemiş form değişiklikleri kaybolur.", "Yeniden başlat", false)) return;
      t.disabled = true;
      try {
        await api("/api/restart", "POST", {});
        toast("Cyan yeniden başlatılıyor…");
      } catch (error) { t.disabled = false; throw error; }
    }
    else if (t.id === "mod-add") { $("#mod-file").click(); return; }
    else if (t.dataset.mptab) { MP.tab = t.dataset.mptab; render(); return; }
    else if (t.id === "mp-save") await saveModuleSettings();
    else if (t.dataset.fclear) {
      if (await confirmBox("Bu gizli bilgi Windows kasasından silinsin mi?", "Sil")) {
        await api(`/api/modules/${encodeURIComponent(MP.id)}/settings`, "POST", { clearSecrets: [t.dataset.fclear] });
        MP.formKey = ""; loadModuleSettings(MP.id);
      }
    }
    else if (t.dataset.modopen) { location.hash = "#m-" + t.dataset.modopen; return; }
    else if (t.dataset.modtoggle) {
      const on = t.dataset.on === "1";
      const r = await api("/api/modules/enabled", "POST", { id: t.dataset.modtoggle, enabled: on });
      toast(on ? (r.module.running ? "Modül etkinleştirildi." : "Etkinleştirildi; çalışması için uygulamayı kapatıp yeniden aç.") : "Modül devre dışı bırakıldı.");
      await loadModules();
    }
    else if (t.dataset.modremove) {
      const m = MD.list.find((x) => x.id === t.dataset.modremove);
      if (await confirmBox(`'${m ? m.title : t.dataset.modremove}' modülü silinsin mi? Modülün dosyaları ve kaydettiği veriler silinir.`, "Modülü sil")) {
        await api("/api/modules/remove", "POST", { id: t.dataset.modremove, deleteData: true }); toast("Modül silindi."); MD.sel = null; await loadModules();
      }
    }    else if (t.dataset.themePick) { applyTheme(t.dataset.themePick); renderThemes(); await saveSettings({ theme: t.dataset.themePick }); }
    else if (t.id === "logout-btn") await removeAccount(S.account.username);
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
for (const [id, key] of [["#s-start","startLogin"], ["#s-notify","notifications"], ["#s-ram","smartRam"]]) {
  $(id).addEventListener("change", e => saveSettings({ [key]: e.target.checked }));
}
$("#s-tray").addEventListener("change", (e) => saveSettings({ closeToTray: e.target.checked }));
$("#s-show").addEventListener("change", (e) => saveSettings({ showWindows: e.target.checked }));
$("#s-margin").addEventListener("change", (e) => saveSettings({ marginPct: +e.target.value }));
$("#log-level").addEventListener("change", loadLogs);
$("#u-mode").addEventListener("change", (e) => saveSettings({ updateMode: e.target.value }));

route();
load();
let trayIdle = false;
window.setTrayIdle = paused => {
  trayIdle = paused;
  document.documentElement.classList.toggle("idle", paused || document.hidden);
  if (!paused && !document.hidden) load();
};
document.addEventListener("visibilitychange", () => window.setTrayIdle(trayIdle));
function whenVisible(fn) {
  return () => { if (!trayIdle && !document.hidden) fn(); };
}
setInterval(whenVisible(load), 3000);
setInterval(whenVisible(loadDownloads), 1500);
setInterval(whenVisible(() => { if ($("#log-auto").checked) loadLogs(); }), 4000);
