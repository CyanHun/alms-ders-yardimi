"use strict";
// ---------------------------------------------------------------- anahtar ve API
const TOKEN = (() => {
  const m = location.hash.match(/t=([\w-]+)/);
  if (m) { sessionStorage.setItem("t", m[1]); history.replaceState(null, "", "#ozet"); return m[1]; }
  return sessionStorage.getItem("t") || "";
})();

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
function confirmBox(text, yesLabel = "Kapat") {
  return new Promise((res) => {
    const d = $("#confirm"); $("#confirm-text").textContent = text; $("#confirm-yes").textContent = yesLabel;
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
  $("#who-name").textContent = S.account.fullName || S.account.username || "—";
  $("#who-no").textContent = S.account.studentNo || "";
  const slots = Object.values(S.slots), open = slots.filter((x) => x.active).length;
  $("#nav-slots").textContent = open ? `${open}/${slots.length}` : "";
  $("#nav-todo").textContent = S.summary.incompleteReplayable || "";
  const dot = $("#run-dot"), txt = $("#run-text");
  dot.className = "dot " + (err ? "bad" : open ? "ok" : "warn");
  txt.textContent = err ? "ALMS hatası" : open ? `${open} ders izleniyor` : (S.settings.autoNext ? "Bekliyor" : "Otomatik kapalı");
  document.querySelectorAll(".nav").forEach((a) => a.classList.toggle("on", a.dataset.view === view));
  document.querySelectorAll("[data-page]").forEach((p) => p.hidden = p.dataset.page !== view);
  // Ders listesinde bolme secilirken (acilir menu odakta) yeniden cizme: secim sifirlanmasin
  if (view === "dersler" && document.activeElement && document.activeElement.tagName === "SELECT") return;
  ({ ozet: renderOzet, bolmeler: renderSlots, dersler: renderLessons, ayarlar: renderSettings, hesap: renderAccount }[view] || (() => {}))();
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
      <div class="countdown">${l.phase === "live" ? "🔴 Şu an canlı" : esc(dur(left)) + " sonra"}</div>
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
    if (l.phase === "upcoming") line2 = `<span class="chip blue">📅 ${esc(l.scheduleText)}</span> <span class="muted">henüz yapılmadı</span>`;
    else if (l.isPctType) line2 = `Sayılan %${l.progress} (canlı %${l.liveProgress}, tekrar %${l.replayProgress}) · hedef %${l.target}` +
      (l.replayNeeded > 0 ? ` · <span style="color:var(--warn)">tekrar %${l.target}'e çıkmalı (kalan %${l.replayNeeded})</span>` : "");
    else line2 = "Yüzde aranmıyor, katılım yeterli";
    const canOpen = l.virtualClassRemoteId && l.phase !== "upcoming";
    return `<div class="lesson"><div class="t"><b title="${esc(l.name)}">${esc(l.name)}</b><small>${esc(l.completionTypeLabel)}</small></div>
      <div class="p"><div class="line">${almsChip(l)} ${l.phase === "live" ? '<span class="chip live">🔴 Canlı</span>' : ""} ${l.isCompleted ? '<span class="chip ok">Hedefe ulaştı</span>' : ""}</div>
        <div class="line">${line2}</div></div>
      <div class="a">${here ? `<span class="chip ok">▶ Bölme ${here}</span>` : canOpen ? `<select data-slotsel="${esc(l.activityId)}">${slotOpts}</select><button class="btn sm" data-open="${esc(l.activityId)}">Aç</button>` : ""}</div></div>`;
  }).join("")}</div>`).join("") || '<div class="card muted">Filtreye uygun ders yok.</div>';
}

// ---------------------------------------------------------------- ayarlar ve hesap
function renderSettings() {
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
function route() { view = (location.hash.replace("#", "") || "ozet"); if (S) render(); loadLogs(); }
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

route();
load();
setInterval(load, 3000);
setInterval(() => { if ($("#log-auto").checked) loadLogs(); }, 4000);
