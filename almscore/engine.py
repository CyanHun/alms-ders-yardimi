"""Bolme motoru: hangi ders hangi bolmede, ne zaman acilir/kapanir, canli derse giris, yuzde senkronu.

Tarayiciyla ilgili her sey Player arayuzunun arkasindadir:
- VDS: Xvfb + Chromium + xdotool (panel/server.py)
- Masaustu: Playwright + Edge/Chrome (ileride)
"""
import abc
import asyncio
import json
import logging
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from .client import AlmsClient
from .lessons import LIVE_EARLY_MIN, build_lesson, lesson_phase, replay_candidates, sort_lessons, summary
from .storage import Storage
from .timeutil import now_tr, parse_tr, safe_url

log = logging.getLogger("almscore.engine")

# Kayit bitince / oynatici takilinca tekrar orani artmaz: bu kadar dakika artis yoksa bolme kapanir
STALL_MIN = 12
# Canli ders ALMS'nin canli listesinden dustukten bu kadar dakika sonra bolme kapanir
LIVE_GONE_MIN = 10
# Acildigindan beri hic artmayan ders bu kadar saat sira disi kalir
NO_GAIN_COOLDOWN_H = 6
# Canli derse giris deneme sinirlari (ALMS canli listesi / ders saati)
LIVE_LIST_MAX_TRIES = 15
LIVE_SCHEDULE_MAX_TRIES = 60
# Guvenlik payi siniri (yuzde puani)
MARGIN_MAX = 30


class Player(abc.ABC):
    """Bir bolmede Perculus linkini oynatan tarayici katmani."""

    #: kac bolme var (VDS: 4, masaustu: kullanici secer)
    slot_count: int = 4
    #: en fazla kac bolme desteklenir (VDS: 4 = 2x2 ekran, masaustu: 8)
    max_slots: int = 4

    def slot_label(self, slot: int) -> str:
        return f"Bölme {slot}"

    @abc.abstractmethod
    async def open(self, slot: int, url: str, live: bool) -> None:
        """Linki bolmede acar (bolmede bir sey aciksa once kapatir). Basarisizsa istisna atar."""

    @abc.abstractmethod
    def is_alive(self, slot: int) -> Tuple[bool, Optional[int]]:
        """(calisiyor mu, kapandiysa cikis kodu)."""

    @abc.abstractmethod
    async def close(self, slot: int) -> None:
        """Bolmeyi kapatir; bossa bir sey yapmaz."""

    async def shutdown(self) -> None:
        for s in range(1, self.slot_count + 1):
            await self.close(s)


def _empty_slot() -> Dict[str, Any]:
    return {"active": False, "lesson": None, "openedAt": None}


class Engine:
    def __init__(self, client: AlmsClient, player: Player, storage: Storage):
        self.client = client
        self.player = player
        self.storage = storage
        st = storage.load_settings()
        n = int(st.get("slotCount") or player.slot_count)
        player.slot_count = max(1, min(n, player.max_slots))
        self.slot_ids = list(range(1, player.slot_count + 1))
        self.slots: Dict[int, Dict[str, Any]] = {s: _empty_slot() for s in self.slot_ids}
        self.cached_lessons: List[Dict[str, Any]] = []
        self.courses: List[Dict[str, str]] = storage.load_courses(client.username)
        self.last_scan_ts = 0.0
        self.last_sync_ts = 0.0
        self.auto_next = bool(st.get("autoNext", True))
        self.auto_live = bool(st.get("autoLive", True))
        self.margin_pct = float(st.get("marginPct", 0.0))
        self.joined_live_ids: Set[str] = set()
        self.live_attempts: Dict[str, int] = {}   # activityId -> basarisiz giris denemesi
        self.live_seen_raw: Set[str] = set()      # ham verisi loglanan canli dersler
        self.cooldown: Dict[str, float] = {}      # activityId -> bu zamana kadar acilmaz
        self.last_sync_ok = False
        self.live_now: Set[str] = set()           # su an canli olan activityId'ler
        self.live_check_ok = False                # son canli ders sorgusu basarili mi
        self.lock = asyncio.Lock()
        self._task: Optional[asyncio.Task] = None
        self.scanning = False  # ilk tarama suruyor mu (arayuz "yukleniyor" gostersin)
        self.switching = False  # hesap degisiyor: yeni is acilmaz, dongu bekler

    # ------------------------------------------------------------------ yasam dongusu
    async def start(self, run_loop: bool = True, scan_in_background: bool = False) -> None:
        """Motoru baslatir. scan_in_background: ilk ALMS girisi/taramasi beklenmez (masaustu: pencere hemen acilir)."""
        log.info("=" * 60)
        log.info(f"Motor basliyor | hesap {self.client.username or '-'} | {len(self.slot_ids)} bolme | "
                 f"ayarlar {self.settings_public()}")
        await self.client.start()
        if scan_in_background:
            self._first_scan = asyncio.create_task(self._initial_scan())
        else:
            await self._initial_scan()
        if run_loop:
            self._task = asyncio.create_task(self.run())

    async def _initial_scan(self) -> None:
        if not (self.client.username and self.client.password):
            return
        self.scanning = True
        try:
            await self.scan()
        except Exception as e:
            log.warning(f"Ilk ders taramasi hatasi: {e}")
        finally:
            self.scanning = False

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        for s in self.slot_ids:
            await self.close_slot(s)
        await self.player.shutdown()  # oynatici kapanmayi bitirsin (masaustu: duraklat + son veri)
        await self.client.close()

    # ------------------------------------------------------------------ ayarlar
    def settings_public(self) -> Dict[str, Any]:
        return {"autoNext": self.auto_next, "autoLive": self.auto_live, "marginPct": self.margin_pct,
                "slotCount": len(self.slot_ids), "maxSlots": self.player.max_slots}

    def _settings_to_save(self) -> Dict[str, Any]:
        st = self.settings_public()
        st.pop("maxSlots", None)
        return st

    async def resize(self, n: int) -> None:
        """Bolme sayisini degistirir. Azalirsa fazla bolmeler kapanir (once en sondakiler)."""
        n = max(1, min(int(n), self.player.max_slots))
        if n == len(self.slot_ids):
            return
        for s in [x for x in self.slot_ids if x > n]:
            await self.close_slot(s)
            self.slots.pop(s, None)
        self.player.slot_count = n
        self.slot_ids = list(range(1, n + 1))
        for s in self.slot_ids:
            self.slots.setdefault(s, _empty_slot())
        log.info(f"Bolme sayisi: {n}")

    async def update_settings(self, body: Dict[str, Any]) -> Dict[str, Any]:
        """Ayarlari degistirir ve kaydeder. Gecersiz deger icin ValueError (mesaj kullaniciya gosterilir)."""
        margin_changed = False
        if "slotCount" in body:
            try:
                n = int(body["slotCount"])
            except (TypeError, ValueError):
                raise ValueError("Bölme sayısı bir tam sayı olmalı.")
            if not 1 <= n <= self.player.max_slots:
                raise ValueError(f"Bölme sayısı 1 ile {self.player.max_slots} arasında olmalı.")
        if "marginPct" in body:
            try:
                t = float(body["marginPct"])
            except (TypeError, ValueError):
                raise ValueError("Pay bir sayı olmalı.")
            if not 0 <= t <= MARGIN_MAX:
                raise ValueError(f"Pay 0 ile {MARGIN_MAX} arasında olmalı.")
            margin_changed = t != self.margin_pct
            self.margin_pct = t
        if "autoNext" in body:
            self.auto_next = bool(body["autoNext"])
        if "autoLive" in body:
            self.auto_live = bool(body["autoLive"])
        if "slotCount" in body:
            await self.resize(int(body["slotCount"]))
        self.storage.save_settings(self._settings_to_save())
        log.info(f"Ayarlar degisti: {self.settings_public()}")
        if margin_changed:
            try:
                await self.scan()
            except Exception as e:
                log.warning(f"Hedef degisince tarama hatasi: {e}")
        return self.settings_public()

    async def set_account(self, username: str, password: str) -> None:
        """Yeni ALMS hesabi (once giris denenir). Hesap degistiyse eski hesabin dersleri unutulur."""
        changed = await self.client.set_credentials(username, password)
        if changed:
            self.reset_account_state()
        try:
            await self.scan()
        except Exception as e:
            log.warning(f"Giris sonrasi tarama hatasi: {e}")

    def reset_account_state(self) -> None:
        """Hesap degisince eski hesaba ait her sey unutulur (dersler, canli giris kayitlari, bekleme sureleri)."""
        self.courses = []
        self.cached_lessons = []
        self.joined_live_ids.clear()
        self.live_attempts.clear()
        self.live_seen_raw.clear()
        self.cooldown.clear()
        self.live_now = set()
        self.live_check_ok = False
        self.last_sync_ok = False

    async def close_all_slots(self) -> int:
        """Tum bolmeleri hemen kapatir (bolmeler birlikte kapanir). Kapatilan ders sayisini dondurur."""
        active = [s for s in self.slot_ids if self.slots[s]["active"]]
        await asyncio.gather(*(self.close_slot(s) for s in self.slot_ids), return_exceptions=True)
        return len(active)

    # ------------------------------------------------------------------ tarama
    async def fetch_courses(self) -> List[Dict[str, str]]:
        """Kayitli dersler; ALMS'den alinamazsa son basarili liste kullanilir."""
        try:
            courses = await self.client.enrolled_courses()
            self.courses = courses
            self.storage.save_courses(self.client.username, courses)
        except Exception as e:
            if not self.courses:
                raise
            log.warning(f"Ders listesi alinamadi, son liste kullaniliyor: {e}")
        return self.courses

    async def scan(self) -> List[Dict[str, Any]]:
        async with self.lock:
            courses = await self.fetch_courses()
            enr_task = asyncio.create_task(self.client.enrollments())
            course_tasks = [asyncio.create_task(self.client.activities(c)) for c in courses]
            enr_map = await enr_task
            course_lists = await asyncio.gather(*course_tasks, return_exceptions=True)
            t_now = now_tr()
            lessons: List[Dict[str, Any]] = []
            for course, res in zip(courses, course_lists):
                if isinstance(res, Exception) or not isinstance(res, list):
                    continue
                for vc in res:
                    if vc.get("activityType") != "VirtualClass":
                        continue
                    lessons.append(build_lesson(vc, enr_map.get(vc.get("activityId"), {}), course,
                                                self.margin_pct, t_now))
            lessons = sort_lessons(lessons)
            failed = sum(1 for r in course_lists if isinstance(r, Exception))
            if failed:
                log.warning(f"Tarama: {failed} dersin aktiviteleri alinamadi")
            log.info(f"Tarama: {len(courses)} ders, {len(lessons)} sanal sinif, "
                     f"{sum(1 for x in lessons if x['isCompleted'])} tamamlandi")
            self.cached_lessons = lessons
            self.last_scan_ts = time.time()
            return lessons

    def find_lesson(self, activity_id: str) -> Optional[Dict[str, Any]]:
        return next((x for x in self.cached_lessons if x["activityId"] == activity_id), None)

    # ------------------------------------------------------------------ bolmeler
    def open_activity_ids(self) -> Set[str]:
        return {self.slots[s]["lesson"]["activityId"] for s in self.slot_ids
                if self.slots[s]["active"] and self.slots[s]["lesson"]}

    async def open_lesson(self, slot: int, activity_id: str, live: bool = False) -> Dict[str, Any]:
        if self.switching:
            raise ValueError("Hesap değiştiriliyor, birazdan tekrar deneyin.")
        if slot not in self.slots:
            raise ValueError(f"Geçersiz bölme numarası (1-{len(self.slot_ids)} olmalı)")
        lesson = self.find_lesson(activity_id)
        if not lesson:
            await self.scan()
            lesson = self.find_lesson(activity_id)
        if not lesson:
            raise ValueError("Ders bulunamadı")
        if not lesson.get("virtualClassRemoteId"):
            raise ValueError("Bu dersin Perculus oturum kimliği (VirtualClassRemoteId) henüz oluşmamış.")
        log.info(f"Bolme {slot}: {'CANLI ' if live else ''}giris linki isteniyor: "
                 f"{lesson['courseTitle']} / {lesson['name']} (aid={activity_id})")
        url = await self.client.join_url(lesson)
        log.info(f"Bolme {slot}: link alindi ({safe_url(url)})")
        await self.player.open(slot, url, live)
        log.info(f"Bolme {slot}: oynatici acildi, tekrar %{lesson.get('replayProgress')}, "
                 f"canli %{lesson.get('liveProgress')}")
        now = time.time()
        # Tekrar izlerken sadece tekrar orani artar; canli derste ise canli katilim orani
        start_pct = float(lesson.get("liveProgress" if live else "replayProgress") or 0)
        self.slots[slot] = {
            "active": True, "lesson": lesson, "openedAt": now, "isLive": live,
            "pctAtOpen": start_pct, "lastPct": start_pct, "lastGainTs": now,
        }
        self.cooldown.pop(lesson["activityId"], None)
        return self.slots_public()[slot]

    async def close_slot(self, slot: int) -> None:
        st = self.slots.get(slot) or {}
        if st.get("active") and st.get("lesson"):
            log.info(f"Bolme {slot}: kapatildi ({st['lesson']['name']}, "
                     f"{round((time.time() - (st.get('openedAt') or time.time())) / 60, 1)} dk acik kaldi)")
        await self.player.close(slot)
        self.slots[slot] = _empty_slot()

    def refresh_alive(self) -> None:
        """Kendiliginden kapanan (coken) oynaticilari bos bolme olarak isaretler."""
        for s in self.slot_ids:
            info = self.slots[s]
            if not info["active"]:
                continue
            alive, code = self.player.is_alive(s)
            if not alive:
                info["active"] = False
                log.warning(f"Bolme {s}: oynatici beklenmedik sekilde kapandi (cikis kodu {code}): "
                            f"{(info.get('lesson') or {}).get('name')}")

    def slots_public(self) -> Dict[int, Any]:
        self.refresh_alive()
        now = time.time()
        out = {}
        for s in self.slot_ids:
            info = self.slots[s]
            alive = bool(info["active"])
            out[s] = {
                "slot": s,
                "position": self.player.slot_label(s),
                "active": alive,
                "elapsedMin": round((now - info["openedAt"]) / 60.0, 1) if (alive and info["openedAt"]) else 0,
                "noGainMin": round((now - info.get("lastGainTs", now)) / 60.0, 1) if alive else 0,
                "lesson": info["lesson"] if alive else None,
            }
        return out

    # ------------------------------------------------------------------ yuzde senkronu
    async def sync_progress(self, only_active: bool = False) -> Dict[str, Any]:
        targets: List[Dict[str, Any]] = []
        seen: Set[str] = set()
        for s in self.slot_ids:
            if self.slots[s]["active"] and self.slots[s]["lesson"]:
                targets.append(self.slots[s]["lesson"])
                seen.add(self.slots[s]["lesson"]["activityId"])
        if not only_active:
            targets += [l for l in self.cached_lessons
                        if l["activityId"] not in seen and l.get("virtualClassRemoteId") and not l["isCompleted"]]
        updated = failed = 0
        for l in targets:
            try:
                await self.client.calculate_progress(l)
                updated += 1
            except Exception as e:
                failed += 1
                log.warning(f"calculateprogress {l['name']}: {e}")
        await self.scan()
        lmap = {x["activityId"]: x for x in self.cached_lessons}
        for s in self.slot_ids:
            st = self.slots[s]
            if not (st["active"] and st["lesson"]):
                continue
            l = lmap.get(st["lesson"]["activityId"])
            if not l:
                continue
            st["lesson"] = l
            # Bolmedeki dersin yuzdesi arttiysa zamani kaydet (takilma algilama icin)
            pct = float(l.get("liveProgress" if st.get("isLive") else "replayProgress") or 0)
            prev = st.get("lastPct", 0)
            if pct > prev:
                st["lastPct"] = pct
                st["lastGainTs"] = time.time()
            log.info(f"Senkron bolme {s}{' (CANLI)' if st.get('isLive') else ''}: {l['name'][:40]} | "
                     f"canli %{l.get('liveProgress')} tekrar %{l.get('replayProgress')} | "
                     f"izlenen oran %{prev} -> %{pct}{' ARTTI' if pct > prev else ' degismedi'} | "
                     f"ALMS: {l.get('almsResult')}")
        self.last_sync_ok = failed == 0
        if failed:
            log.warning(f"Senkron: {failed}/{len(targets)} ders icin calculateprogress basarisiz, "
                        f"takilma kontrolu bu tur atlanacak")
        self.last_sync_ts = time.time()
        return {"syncedCount": updated, "timestamp": self.last_sync_ts}

    # ------------------------------------------------------------------ doldurma
    async def fill(self) -> Dict[str, Any]:
        """Bos bolmeleri izleme sirasindaki eksik derslerle doldurur."""
        if not self.cached_lessons:
            await self.scan()
        cands = replay_candidates(self.cached_lessons, self.open_activity_ids(), self.cooldown, time.time())
        opened = []
        for s in self.slot_ids:
            if self.slots[s]["active"]:
                continue
            # Acilamayan ders olursa (or. Perculus linki uretilemedi) siradakini dene
            while cands:
                nxt = cands.pop(0)
                try:
                    await self.open_lesson(s, nxt["activityId"])
                    opened.append({"slot": s, "name": nxt["name"], "course": nxt["courseTitle"]})
                    break
                except Exception as e:
                    log.warning(f"Bolme {s} icin {nxt['name']} acilamadi: {e}")
        return {"opened": opened}

    async def auto_fill(self) -> None:
        """7/24 mod: 'Bitenin yerine siradakini ac' aciksa bos bolmeleri doldurur."""
        if not self.auto_next or self.switching:
            return
        if all(self.slots[s]["active"] for s in self.slot_ids):
            return
        res = await self.fill()
        for o in res["opened"]:
            log.info(f"Bolme {o['slot']}: {o['course']} / {o['name']}")

    # ------------------------------------------------------------------ kapatma kurallari
    async def check_slots_to_close(self, now: Optional[float] = None,
                                   t_now: Optional[float] = None) -> List[Tuple[int, str]]:
        """Bitmis/takilmis bolmeleri kapatir. Kapatilanlari (bolme, sebep) olarak dondurur."""
        now = now or time.time()
        t_now = t_now or now_tr()
        closed = []
        for s in self.slot_ids:
            st = self.slots[s]
            if not (st["active"] and st["lesson"]):
                continue
            lesson = st["lesson"]
            dur_min = max(int(lesson.get("durationMin") or 90), 15)
            elapsed_min = (now - (st["openedAt"] or now)) / 60.0
            stalled_min = (now - st.get("lastGainTs", now)) / 60.0
            why = None
            if st.get("isLive"):
                # Canli ders: yuzdeye bakilmaz (ALMS canli orani ders bitince hesaplayabilir).
                # Ders saati bitmediyse kapatilmaz; bittiyse canli listeden dustukten LIVE_GONE_MIN dk sonra.
                end_ts = lesson.get("endTs")
                if end_ts and t_now < end_ts:
                    st.pop("liveGoneTs", None)
                elif self.live_check_ok and lesson["activityId"] not in self.live_now:
                    gone = st.setdefault("liveGoneTs", now)
                    if (now - gone) / 60.0 >= LIVE_GONE_MIN:
                        why = "canli ders bitti"
                elif self.live_check_ok:
                    st.pop("liveGoneTs", None)
                elif elapsed_min >= dur_min + 15:
                    why = "canli ders suresi doldu (canli ders kontrolu kapali)"
            elif lesson["isCompleted"]:
                why = "hedefe ulasti"
            elif self.last_sync_ok and stalled_min >= STALL_MIN:
                if st.get("lastPct", 0) <= st.get("pctAtOpen", 0):
                    self.cooldown[lesson["activityId"]] = now + NO_GAIN_COOLDOWN_H * 3600
                    why = f"hic artmadi, {NO_GAIN_COOLDOWN_H} saat sira disi"
                else:
                    why = f"{int(stalled_min)} dk artis yok (kayit bitti)"
            elif elapsed_min >= dur_min + 5:
                why = "ders suresi doldu"
            if why:
                log.info(f"Bolme {s}: {lesson['name']} kapatiliyor: {why}")
                await self.close_slot(s)
                closed.append((s, why))
        return closed

    # ------------------------------------------------------------------ canli ders
    def pick_slot_for_live(self) -> int:
        """Canli ders icin bolme: once bos olan, yoksa en az ihtiyac duyulan tekrar dersinin bolmesi."""
        for s in self.slot_ids:
            if not self.slots[s]["active"]:
                return s

        def need(s: int):
            st = self.slots[s]
            l = st.get("lesson") or {}
            # Kucuk deger = once feda edilir: canli olmayan, ALMS'yi gecmis, kalani en cok olan
            return (bool(st.get("isLive")), not l.get("almsCompleted"), -float(l.get("replayNeeded") or 0))
        return min(self.slot_ids, key=need)

    async def check_live_list(self) -> None:
        """ALMS'nin canli ders listesine bakar; yeni canli derse girer (basarisizsa sonra yeniden dener)."""
        try:
            live_list = await self.client.live_classes()
            new_now = {lv.get("activityId") for lv in live_list if lv.get("activityId")}
            self.live_check_ok = True
            if new_now != self.live_now:
                log.info(f"Canli ders listesi degisti: eklenen {sorted(new_now - self.live_now)}, "
                         f"cikan {sorted(self.live_now - new_now)}")
            else:
                log.debug(f"Canli ders kontrolu: {len(new_now)} ders")
            self.live_now = new_now
        except Exception as e:
            self.live_check_ok = False
            log.error(f"Canli ders sorgusu hatasi: {e}")
            return
        t_now = now_tr()
        for lv in live_list:
            aid = lv.get("activityId")
            st_ts = parse_tr(lv.get("actualStartTime"))
            # Saat bilinmiyorsa (gercek veride hep var) eski davranis: canli kabul et
            phase = lesson_phase(st_ts, parse_tr(lv.get("actualEndTime")), t_now) if st_ts else "live"
            if aid and aid not in self.live_seen_raw:
                # Ilk goruste ham veriyi kaydet (alanlari ogrenmek icin). Imzali/gecici linkler yazilmaz.
                self.live_seen_raw.add(aid)
                safe = {k: v for k, v in lv.items() if not any(x in k.lower() for x in ("avatar", "url", "path"))}
                log.info(f"Canli ders HAM VERI ({phase}): {json.dumps(safe, ensure_ascii=False)[:3000]}")
            if not aid or aid in self.joined_live_ids:
                continue
            # ALMS bu listede yaklasan dersleri de dondurur (17.12.2026): sadece ders saati gelmisse gir
            if phase != "live":
                continue
            tries = self.live_attempts.get(aid, 0)
            if tries >= LIVE_LIST_MAX_TRIES:
                continue
            try:
                await self.scan()
                target = self.pick_slot_for_live()
                log.info(f"Canli ders bulundu, bolme {target}'e aciliyor "
                         f"(deneme {tries + 1}/{LIVE_LIST_MAX_TRIES}): {aid}")
                await self.open_lesson(target, aid, live=True)
                self.joined_live_ids.add(aid)
                self.live_attempts.pop(aid, None)
                log.info(f"Canli derse girildi: bolme {target}")
            except Exception as e:
                self.live_attempts[aid] = tries + 1
                log.error(f"Canli derse girilemedi (deneme {tries + 1}/{LIVE_LIST_MAX_TRIES}), "
                          f"1 dk sonra tekrar denenecek: {e}")

    async def join_scheduled_live(self, t_now: Optional[float] = None) -> None:
        """Planlanan saati gelmis (ve bitmemis) derse girer. Ders saati boyunca her dakika yeniden dener."""
        t_now = t_now or now_tr()
        for l in list(self.cached_lessons):
            aid = l["activityId"]
            st, en = l.get("startTs"), l.get("endTs")
            if not (st and en and l.get("virtualClassRemoteId")):
                continue
            if not (st - LIVE_EARLY_MIN * 60 <= t_now <= en):
                continue
            if aid in self.joined_live_ids or aid in self.open_activity_ids():
                continue
            tries = self.live_attempts.get(aid, 0)
            if tries >= LIVE_SCHEDULE_MAX_TRIES:
                continue
            target = self.pick_slot_for_live()
            log.info(f"Ders saati geldi ({l['scheduleText']}): {l['courseTitle']} / {l['name']} -> "
                     f"bolme {target} (deneme {tries + 1})")
            try:
                await self.open_lesson(target, aid, live=True)
                self.joined_live_ids.add(aid)
                self.live_attempts.pop(aid, None)
                log.info(f"Canli derse ders saatine gore girildi: bolme {target}")
            except Exception as e:
                self.live_attempts[aid] = tries + 1
                log.error(f"Ders saatinde giris basarisiz (deneme {tries + 1}), 1 dk sonra tekrar: {e}")

    # ------------------------------------------------------------------ ana dongu
    async def tick(self, n: int) -> None:
        """Dakikada bir calisan tek tur (testlerde dogrudan cagrilabilir)."""
        if self.switching or not (self.client.username and self.client.password):
            return  # hesap girilmemis (masaustunde ilk acilis / cikis yapilmis) ya da hesap degisiyor
        try:
            if self.auto_live:
                await self.check_live_list()
                # Yedek yol: ders saati geldiyse ALMS canli listesinde gorunmese de gir
                await self.join_scheduled_live()
            # Her 3 dakikada bir acik bolmelerin ilerlemesini senkronize et
            if any(self.slots[s]["active"] for s in self.slot_ids) and n % 3 == 0:
                await self.sync_progress(only_active=True)
                if self.auto_next:
                    await self.check_slots_to_close()
        except Exception as e:
            log.error(f"Dongu hatasi: {e}")
        # Bos ya da coken bolme varsa doldur (ustteki adimlar hata verse de)
        try:
            self.refresh_alive()
            await self.auto_fill()
        except Exception as e:
            log.error(f"Doldurma hatasi: {e}")

    async def run(self, first_delay: float = 5, period: float = 60) -> None:
        # Acilista (or. sunucu yeniden basladiktan sonra) bolmeleri hemen doldur
        await asyncio.sleep(first_delay)
        if self.client.username and self.client.password:
            try:
                self.refresh_alive()
                await self.auto_fill()
            except Exception as e:
                log.error(f"Acilis doldurma hatasi: {e}")
        else:
            log.info("Hesap girilmemis: giris yapilinca baslanacak")
        n = 0
        while True:
            await asyncio.sleep(period)
            n += 1
            await self.tick(n)

    # ------------------------------------------------------------------ disari verilen durum
    def state(self, scan_error: Optional[str] = None) -> Dict[str, Any]:
        return {
            "summary": {**summary(self.cached_lessons), "lastScanTs": self.last_scan_ts,
                        "lastSyncTs": self.last_sync_ts, "courseCount": len(self.courses),
                        "scanning": self.scanning},
            "settings": self.settings_public(),
            "slots": self.slots_public(),
            "lessons": self.cached_lessons,
            "account": self.client.account_public(),
            "scanError": scan_error,
        }
