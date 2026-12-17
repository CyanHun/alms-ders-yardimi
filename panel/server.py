import asyncio
import base64
import json
import logging
import struct
import traceback
import zlib
from logging.handlers import RotatingFileHandler
from urllib.parse import urlsplit
import os
import re
import signal
import subprocess
import time
from typing import Dict, Any, Optional, List
import aiohttp
from aiohttp import web

# ---------------- Log ----------------
LOG_DIR = "/config/logs"
SHOT_DIR = os.path.join(LOG_DIR, "shots")
os.makedirs(SHOT_DIR, exist_ok=True)
log = logging.getLogger("panel")
log.setLevel(logging.DEBUG)
_fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
_fmt.converter = lambda t: time.gmtime(t + 3 * 3600)  # Turkiye saati (UTC+3, yaz saati yok)
_fh = RotatingFileHandler(os.path.join(LOG_DIR, "panel.log"), maxBytes=5 * 1024 * 1024, backupCount=10, encoding="utf-8")
_fh.setFormatter(_fmt)
_fh.setLevel(logging.DEBUG)
_sh = logging.StreamHandler()
_sh.setFormatter(_fmt)
_sh.setLevel(logging.INFO)
log.addHandler(_fh)
log.addHandler(_sh)


def now_tr() -> float:
    """Simdiki zaman, Turkiye yerel saatine gore 'naif' epoch (ALMS saatleri yerel ve saat dilimsiz)."""
    return time.time() + 3 * 3600


def parse_tr(ts: Optional[str]) -> Optional[float]:
    """ALMS'nin '2026-12-18T09:00:00' bicimindeki yerel saatini now_tr() ile karsilastirilabilir sayiya cevirir."""
    if not ts:
        return None
    try:
        import calendar
        return float(calendar.timegm(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")))
    except Exception:
        return None


def fmt_tr(t: Optional[float]) -> str:
    return time.strftime("%d.%m %H:%M", time.gmtime(t)) if t else "?"


# Ders saatinden bu kadar dakika once girmeyi denemeye basla
LIVE_EARLY_MIN = 2


def safe_url(u: str) -> str:
    """Giris linkindeki anahtar/parametreleri loga yazmamak icin sadece host+yol."""
    try:
        p = urlsplit(u)
        return f"{p.scheme}://{p.netloc}{p.path}"
    except Exception:
        return "?"


def capture_screen(path: str) -> bool:
    """Sanal ekranin (x11vnc :5900) PNG goruntusunu alir; ek paket gerektirmez."""
    import socket
    try:
        sck = socket.create_connection(("127.0.0.1", 5900), timeout=15)

        def rx(n):
            b = b""
            while len(b) < n:
                c = sck.recv(n - len(b))
                if not c:
                    raise EOFError
                b += c
            return b
        rx(12); sck.sendall(b"RFB 003.008\n")
        n = rx(1)[0]; types = rx(n)
        if 1 not in types:
            return False
        sck.sendall(b"\x01")
        if struct.unpack(">I", rx(4))[0] != 0:
            return False
        sck.sendall(b"\x01")
        w, h = struct.unpack(">HH", rx(4)); rx(16); rx(struct.unpack(">I", rx(4))[0])
        sck.sendall(struct.pack(">B3xBBBBHHHBBB3x", 0, 32, 24, 0, 1, 255, 255, 255, 16, 8, 0))
        sck.sendall(struct.pack(">BxHI", 2, 1, 0))
        sck.sendall(struct.pack(">BBHHHH", 3, 0, 0, 0, w, h))
        fb = bytearray(w * h * 4)
        while rx(1)[0] != 0:
            pass
        rx(1); nr = struct.unpack(">H", rx(2))[0]
        for _ in range(nr):
            x, y, rw, rh, _enc = struct.unpack(">HHHHi", rx(12))
            data = rx(rw * rh * 4)
            for row in range(rh):
                o = ((y + row) * w + x) * 4
                fb[o:o + rw * 4] = data[row * rw * 4:(row + 1) * rw * 4]
        sck.close()
        raw = bytearray()
        for yy in range(0, h, 2):
            raw.append(0)
            for xx in range(0, w, 2):
                o = (yy * w + xx) * 4
                raw += bytes((fb[o + 2], fb[o + 1], fb[o]))

        def chunk(t, d):
            return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w // 2, h // 2, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))
        with open(path, "wb") as f:
            f.write(png)
        # en fazla 60 goruntu sakla
        shots = sorted(x for x in os.listdir(SHOT_DIR) if x.endswith(".png"))
        for old in shots[:-60]:
            try:
                os.remove(os.path.join(SHOT_DIR, old))
            except Exception:
                pass
        return True
    except Exception as e:
        log.warning(f"Ekran goruntusu alinamadi: {e}")
        return False


AUTH_URL = "https://almsp-auth-prod-kubernetes.almscloud.com/connect/token"
API_BASE = "https://almsp-api-prod-kubernetes.almscloud.com"
ORIGIN = "https://uzaktanogretim.kapadokya.edu.tr"

CRED_FILE = "/config/almsp_credentials.json"


def load_credentials() -> tuple:
    """Panelden kaydedilen bilgiler varsa onlari, yoksa .env'dekileri kullan."""
    try:
        with open(CRED_FILE, "r", encoding="utf-8") as f:
            js = json.load(f)
        if js.get("username") and js.get("password"):
            return js["username"], js["password"]
    except Exception:
        pass
    return os.environ.get("ALMSP_USERNAME", ""), os.environ.get("ALMSP_PASSWORD", "")


def save_credentials(username: str, password: str):
    os.makedirs(os.path.dirname(CRED_FILE), exist_ok=True)
    tmp = CRED_FILE + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"username": username, "password": password}, f)
    os.replace(tmp, CRED_FILE)


def _login_error_text(status: int, body: str) -> str:
    try:
        js = json.loads(body)
        msg = js.get("error_description") or js.get("error") or ""
    except Exception:
        msg = ""
    if status in (400, 401):
        return "ALMS kullanıcı adı veya şifresi kabul edilmedi" + (f" ({msg})" if msg else "") + "."
    return f"ALMS'ye bağlanılamadı (HTTP {status})" + (f": {msg}" if msg else "") + "."

COURSES_CACHE_FILE = "/config/courses_cache.json"

COMPLETION_LABELS = {
    0: "Kriter Yok",
    1: "Görüntüleme",
    2: "İlerleme",
    3: "Tamamlama",
    7: "Sadece Canlı Katılım",
    8: "Canlı veya Arşiv Katılım",
    9: "Sadece Canlı İzleme Oranı",
    10: "Canlı veya Tekrar İzleme Oranı",
}

# ALMS'nin yuzdeyle karar verdigi turler ve hangi oranlara baktigi:
#   10 "Canli veya Tekrar Izleme Orani": canli ve tekrar TOPLANMAZ, yuksek olan kriterle karsilastirilir
#    9 "Sadece Canli Izleme Orani": sadece canli oran (tekrar izleme ise yaramaz)
# Diger turlerde (or. 8 "Canli veya Arsiv Katilim") yuzde aranmaz; ALMS status==2 ise tamamlanmistir.
PCT_TYPES = {10: ("live", "replay"), 9: ("live",)}

# Hedef = dersin ALMS kriteri + guvenlik payi (panelden degistirilebilir, varsayilan 0)
MARGIN_DEFAULT = 0.0
SETTINGS_FILE = "/config/panel_settings.json"


def load_settings() -> Dict[str, Any]:
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

# Kayit bitince / oynatici takilinca yuzde artmaz: bu kadar dakika artis yoksa bolme kapanir
STALL_MIN = 12
# Canli ders ALMS'nin canli listesinden dustukten bu kadar dakika sonra bolme kapanir
LIVE_GONE_MIN = 10
# Acildigindan beri hic artmayan ders bu kadar saat sira disi kalir
NO_GAIN_COOLDOWN_H = 6

SLOT_GEOMETRY = {
    1: (0, 0, 960, 540, "Sol-Üst"),
    2: (960, 0, 960, 540, "Sağ-Üst"),
    3: (0, 540, 960, 540, "Sol-Alt"),
    4: (960, 540, 960, 540, "Sağ-Alt"),
}


class AlmspManager:
    def __init__(self):
        self.access_token: Optional[str] = None
        self.username, self.password = load_credentials()
        self.login_error: Optional[str] = None
        self.profile: Dict[str, str] = {}  # giris yapilan hesabin adi ve ogrenci no
        self.token_expiry: float = 0.0
        self.http: Optional[aiohttp.ClientSession] = None
        self.slots: Dict[int, Dict[str, Any]] = {
            1: {"active": False, "proc": None, "lesson": None, "openedAt": None, "url": None},
            2: {"active": False, "proc": None, "lesson": None, "openedAt": None, "url": None},
            3: {"active": False, "proc": None, "lesson": None, "openedAt": None, "url": None},
            4: {"active": False, "proc": None, "lesson": None, "openedAt": None, "url": None},
        }
        self.cached_lessons: List[Dict[str, Any]] = []
        self.courses: List[Dict[str, str]] = self._load_courses_cache()
        self.last_scan_ts: float = 0.0
        self.last_sync_ts: float = 0.0
        st = load_settings()
        self.auto_next: bool = bool(st.get("autoNext", True))
        self.auto_live: bool = bool(st.get("autoLive", True))
        self.margin_pct: float = float(st.get("marginPct", MARGIN_DEFAULT))
        self.joined_live_ids: set = set()
        self.live_attempts: Dict[str, int] = {}  # activityId -> basarisiz giris denemesi
        self.live_seen_raw: set = set()          # ham verisi loglanan canli dersler
        self.cooldown: Dict[str, float] = {}  # activityId -> bu zamana kadar acilmaz
        self.last_sync_ok: bool = False
        self.live_now: set = set()        # su an canli olan activityId'ler
        self.live_check_ok: bool = False  # son canli ders sorgusu basarili mi
        self.lock = asyncio.Lock()

    async def start(self):
        log.info("=" * 60)
        log.info(f"Panel basliyor | hesap {self.username or '-'} | ayarlar {self.settings_public()}")
        timeout = aiohttp.ClientTimeout(total=25)
        self.http = aiohttp.ClientSession(timeout=timeout)
        try:
            await self.scan_all_lessons()
        except Exception as e:
            log.warning(f"Ilk ders taramasi hatasi: {e}")

    async def close(self):
        for s in (1, 2, 3, 4):
            self.close_slot(s)
        if self.http:
            await self.http.close()

    async def fetch_token(self, username: str, password: str) -> Dict[str, Any]:
        """ALMS'den token alir; basarisizsa anlasilir bir mesajla RuntimeError atar."""
        data = {
            "client_id": "api",
            "grant_type": "password",
            "username": username,
            "password": password,
            "googleCaptchaToken": "undefined",
            "address": "uzaktanogretim.kapadokya.edu.tr",
            "port": "80",
        }
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": ORIGIN,
        }
        try:
            async with self.http.post(AUTH_URL, data=data, headers=headers) as resp:
                txt = await resp.text()
                if resp.status != 200:
                    raise RuntimeError(_login_error_text(resp.status, txt))
                return json.loads(txt)
        except aiohttp.ClientError as e:
            raise RuntimeError(f"ALMS'ye bağlanılamadı: {e}")
        except asyncio.TimeoutError:
            raise RuntimeError("ALMS'ye bağlanılamadı: zaman aşımı.")

    @staticmethod
    def _profile_from_token(token: str) -> Dict[str, str]:
        """ALMS token'i (JWT) icindeki ad/soyad/ogrenci no bilgisini okur."""
        try:
            part = token.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
            full = " ".join(x for x in (claims.get("name"), claims.get("familyname")) if x).strip()
            return {"fullName": full, "studentNo": str(claims.get("givenname") or "")}
        except Exception:
            return {}

    def _store_token(self, js: Dict[str, Any]):
        self.profile = self._profile_from_token(js["access_token"]) or self.profile
        self.access_token = js["access_token"]
        self.token_expiry = time.time() + int(js.get("expires_in", 21600)) - 600

    async def get_token(self, force: bool = False) -> str:
        if not force and self.access_token and time.time() < self.token_expiry:
            return self.access_token
        if not self.username or not self.password:
            self.login_error = "ALMS kullanıcı adı ve şifresi girilmemiş."
            raise RuntimeError(self.login_error)
        try:
            js = await self.fetch_token(self.username, self.password)
        except RuntimeError as e:
            self.access_token = None
            self.login_error = str(e)
            log.error(f"ALMS girisi basarisiz (kullanici {self.username}): {e}")
            raise
        self._store_token(js)
        self.login_error = None
        log.info(f"ALMS girisi basarili: {self.profile.get('fullName', '?')} ({self.username}), token {int(self.token_expiry - time.time()) // 60} dk gecerli")
        return self.access_token

    async def set_credentials(self, username: str, password: str) -> None:
        """Once yeni bilgilerle giris dener; basariliysa kaydeder ve kullanir."""
        js = await self.fetch_token(username, password)
        save_credentials(username, password)
        if username != self.username:
            self.courses = []
            self.cached_lessons = []
        old = self.username
        self.username, self.password = username, password
        self._store_token(js)
        self.login_error = None
        log.info(f"ALMS hesabi degisti: {old} -> {username} ({self.profile.get('fullName', '?')})")

    async def api_request(self, method: str, path: str, payload: Any = None, raw_json: Optional[str] = None) -> Any:
        for attempt in range(2):
            tok = await self.get_token(force=(attempt == 1))
            headers = {
                "Authorization": f"Bearer {tok}",
                "Origin": ORIGIN,
                "Accept": "application/json",
            }
            kwargs: Dict[str, Any] = {"headers": headers}
            if raw_json is not None:
                headers["Content-Type"] = "application/json"
                kwargs["data"] = raw_json.encode("utf-8")
            elif payload is not None:
                headers["Content-Type"] = "application/json"
                kwargs["data"] = json.dumps(payload).encode("utf-8")

            url = f"{API_BASE}/{path.lstrip('/')}"
            t0 = time.time()
            async with self.http.request(method, url, **kwargs) as resp:
                body = await resp.text()
                log.debug(f"API {method} {path.split('?')[0]} -> {resp.status} ({int((time.time() - t0) * 1000)} ms, {len(body)} bayt)")
                if resp.status == 401 and attempt == 0:
                    log.info("API 401: token yenileniyor")
                    continue
                if resp.status != 200:
                    log.warning(f"API {method} {path} HATA {resp.status}: {body[:300]}")
                    raise RuntimeError(f"API {path} hata ({resp.status}): {body[:200]}")
                if not body.strip():
                    return None
                try:
                    return json.loads(body)
                except json.JSONDecodeError:
                    return body.strip().strip('"')

    def _extract_week_num(self, name: str) -> int:
        m = re.search(r"(\d+)\s*\.\s*Hafta", name or "", re.IGNORECASE)
        return int(m.group(1)) if m else 999

    def _load_courses_cache(self) -> List[Dict[str, str]]:
        try:
            with open(COURSES_CACHE_FILE, "r", encoding="utf-8") as f:
                js = json.load(f)
            if js.get("username") == self.username and isinstance(js.get("courses"), list):
                return js["courses"]
        except Exception:
            pass
        return []

    async def fetch_courses(self) -> List[Dict[str, str]]:
        """Hesabin kayitli oldugu aktif dersleri ALMS'den ceker. Olmazsa son basarili listeyi kullanir."""
        try:
            res = await self.api_request(
                "POST",
                "api/course/enrolledcourses",
                payload={"Take": 1000, "Skip": 0, "SearchCourseName": "", "ActiveStatus": 1, "CourseDateFilter": 4},
            )
            if not isinstance(res, list):
                raise RuntimeError(f"Beklenmeyen ders listesi yaniti: {str(res)[:120]}")
            courses = [
                {"title": c.get("name") or "İsimsiz Ders", "classId": c["classId"], "courseId": c["courseId"]}
                for c in res
                if c.get("classId") and c.get("courseId")
            ]
            courses.sort(key=lambda c: c["title"])
            self.courses = courses
            try:
                os.makedirs(os.path.dirname(COURSES_CACHE_FILE), exist_ok=True)
                with open(COURSES_CACHE_FILE, "w", encoding="utf-8") as f:
                    json.dump({"username": self.username, "courses": courses}, f, ensure_ascii=False)
            except Exception:
                pass
        except Exception as e:
            if not self.courses:
                raise
            log.warning(f"Ders listesi alinamadi, son liste kullaniliyor: {e}")
        return self.courses

    async def _fetch_course_activities(self, course: Dict[str, str]) -> List[Dict[str, Any]]:
        payload = {
            "ActivityId": "",
            "ClassId": course["classId"],
            "CourseId": course["courseId"],
            "GetActivityType": 3,
            "Skip": 0,
            "Take": 200,
            "TermWeekId": "-1",
            "GetOnlyPassiveList": False,
            "weekZero": False,
        }
        res = await self.api_request("POST", "api/activity/activitylist", payload=payload)
        if not isinstance(res, list):
            return []
        out = []
        for item in res:
            if item.get("activityType") == "VirtualClass":
                item["_courseTitle"] = course["title"]
                item["_classId"] = course["classId"]
                item["_courseId"] = course["courseId"]
                out.append(item)
        return out

    async def scan_all_lessons(self) -> List[Dict[str, Any]]:
        async with self.lock:
            courses = await self.fetch_courses()
            enr_Task = asyncio.create_task(self.api_request("POST", "api/enrollment/get", raw_json='"0"'))
            course_tasks = [asyncio.create_task(self._fetch_course_activities(c)) for c in courses]
            enrollments_raw = await enr_Task
            course_lists = await asyncio.gather(*course_tasks, return_exceptions=True)

            enr_map: Dict[str, Dict[str, Any]] = {}
            if isinstance(enrollments_raw, list):
                for e in enrollments_raw:
                    aid = e.get("activityId")
                    if aid:
                        enr_map[aid] = e

            lessons: List[Dict[str, Any]] = []
            for res in course_lists:
                if isinstance(res, Exception) or not isinstance(res, list):
                    continue
                for vc in res:
                    aid = vc.get("activityId")
                    enr = enr_map.get(aid, {})
                    ctype = vc.get("completionType") or 0
                    criteria = float(vc.get("completionCriteria") or 0.0)
                    live_pct = float(enr.get("virtualClassLiveProgress") or 0.0)
                    replay_pct = float(enr.get("virtualClassReplayProgress") or 0.0)
                    status_code = enr.get("status") or 0
                    replay_allowed = bool(vc.get("virtualClassEnableReplayAfterFinish"))
                    remote_id = vc.get("virtualClassRemoteId")

                    if ctype in PCT_TYPES:
                        # ALMS'nin kendi hesabi: ilgili oranlardan yuksek olan (enrollment.progress kullanilmaz)
                        parts = {"live": live_pct, "replay": replay_pct}
                        effective_pct = max(parts[k] for k in PCT_TYPES[ctype])
                        alms_completed = criteria > 0 and effective_pct >= criteria
                        target = min(100.0, criteria + self.margin_pct)
                        is_completed = effective_pct >= target
                        alms_result = "Tamamladı" if alms_completed else ("Başarısız" if status_code == 2 else "Devam ediyor")
                        # Tekrar izleme sadece tekrar oranini artirir; hedefe ulasmak icin tekrar oraninin yetismesi gerekir
                        replay_helps = "replay" in PCT_TYPES[ctype]
                        replay_needed = max(0.0, target - replay_pct) if (replay_helps and not is_completed) else 0.0
                    else:
                        effective_pct = max(live_pct, replay_pct)
                        alms_completed = status_code == 2
                        target = 0.0
                        is_completed = alms_completed
                        alms_result = "Tamamladı" if alms_completed else "Devam ediyor"
                        replay_helps = ctype in (0, 1, 2, 3, 8)
                        replay_needed = 0.0

                    # Ders evresi: henuz yapilmadi / su an canli / bitti (ALMS'nin planlanan saatleri)
                    t_start = parse_tr(vc.get("actualStartTime"))
                    t_end = parse_tr(vc.get("actualEndTime"))
                    t_now = now_tr()
                    if t_start and t_now < t_start - LIVE_EARLY_MIN * 60:
                        phase = "upcoming"
                    elif t_start and t_end and t_now <= t_end:
                        phase = "live"
                    else:
                        phase = "ended"
                    # Tekrar izleme sadece bitmis derslerde
                    can_replay_boost = replay_allowed and bool(remote_id) and replay_helps and phase == "ended"

                    lessons.append({
                        "activityId": aid,
                        "name": vc.get("name") or "İsimsiz Ders",
                        "courseTitle": vc["_courseTitle"],
                        "classId": vc["_classId"],
                        "courseId": vc["_courseId"],
                        "weekNum": self._extract_week_num(vc.get("name") or ""),
                        "virtualClassRemoteId": remote_id,
                        "replayAllowed": replay_allowed,
                        "canReplayBoost": can_replay_boost,
                        "durationMin": vc.get("totalVirtualClassDuration") or 0,
                        "actualStartTime": vc.get("actualStartTime"),
                        "actualEndTime": vc.get("actualEndTime"),
                        "phase": phase,
                        "startTs": t_start,
                        "endTs": t_end,
                        "scheduleText": f"{fmt_tr(t_start)}–{time.strftime('%H:%M', time.gmtime(t_end)) if t_end else '?'}",
                        "completionType": ctype,
                        "completionTypeLabel": COMPLETION_LABELS.get(ctype, f"Tip {ctype}"),
                        "completionCriteria": criteria,
                        "target": target,
                        "isPctType": ctype in PCT_TYPES,
                        "almsCompleted": alms_completed,
                        "almsResult": alms_result,
                        "replayNeeded": round(replay_needed, 1),
                        "status": status_code,
                        "isCompleted": is_completed,
                        "progress": round(effective_pct, 1),
                        "liveProgress": round(live_pct, 1),
                        "replayProgress": round(replay_pct, 1),
                        "replaySeconds": enr.get("replaySeconds") or 0,
                    })

            lessons.sort(key=lambda x: (x["courseTitle"], x["weekNum"], x["name"]))
            failed_courses = sum(1 for r in course_lists if isinstance(r, Exception))
            if failed_courses:
                log.warning(f"Tarama: {failed_courses} dersin aktiviteleri alinamadi")
            log.info(f"Tarama: {len(courses)} ders, {len(lessons)} sanal sinif, {sum(1 for x in lessons if x['isCompleted'])} tamamlandi")
            self.cached_lessons = lessons
            self.last_scan_ts = time.time()
            return lessons

    def _clean_slot_processes(self, slot_num: int):
        slot = self.slots[slot_num]
        proc = slot.get("proc")
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        profile_dir = f"/data/profiles/slot_{slot_num}"
        subprocess.run(["pkill", "-9", "-f", profile_dir], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for lock_name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
            lp = os.path.join(profile_dir, lock_name)
            if os.path.lexists(lp):
                try:
                    os.unlink(lp)
                except Exception:
                    pass

    def close_slot(self, slot_num: int):
        st = self.slots.get(slot_num) or {}
        if st.get("active") and st.get("lesson"):
            log.info(f"Bolme {slot_num}: kapatildi ({st['lesson']['name']}, {round((time.time() - (st.get('openedAt') or time.time())) / 60, 1)} dk acik kaldi)")
        self._clean_slot_processes(slot_num)
        self.slots[slot_num] = {"active": False, "proc": None, "lesson": None, "openedAt": None, "url": None}

    async def open_lesson_in_slot(self, slot_num: int, activity_id: str, live: bool = False) -> Dict[str, Any]:
        if slot_num not in SLOT_GEOMETRY:
            raise ValueError("Geçersiz bölme numarası (1-4 olmalı)")
        lesson = next((x for x in self.cached_lessons if x["activityId"] == activity_id), None)
        if not lesson:
            await self.scan_all_lessons()
            lesson = next((x for x in self.cached_lessons if x["activityId"] == activity_id), None)
        if not lesson:
            raise ValueError("Ders bulunamadı")
        if not lesson.get("virtualClassRemoteId"):
            raise ValueError("Bu dersin Perculus oturum kimliği (VirtualClassRemoteId) henüz oluşmamış.")

        join_payload = {
            "ActivityId": lesson["activityId"],
            "VirtualClassRemoteId": lesson["virtualClassRemoteId"],
            "ClassId": lesson["classId"],
        }
        log.info(f"Bolme {slot_num}: {'CANLI ' if live else ''}giris linki isteniyor: {lesson['courseTitle']} / {lesson['name']} (aid={activity_id})")
        join_url = await self.api_request("POST", "api/virtualclass/join", payload=join_payload)
        if not isinstance(join_url, str) or not join_url.startswith("http"):
            log.error(f"Bolme {slot_num}: Perculus linki uretilemedi, ALMS yaniti: {str(join_url)[:300]}")
            raise RuntimeError(f"Perculus linki üretilemedi: {join_url}")
        log.info(f"Bolme {slot_num}: link alindi ({safe_url(join_url)})")

        self._clean_slot_processes(slot_num)
        x, y, w, h, label = SLOT_GEOMETRY[slot_num]
        profile_dir = f"/data/profiles/slot_{slot_num}"
        os.makedirs(profile_dir, exist_ok=True)

        # Chromium'un 'Crashed' balonunu onlemek icin Preferences temizligi
        pref_file = os.path.join(profile_dir, "Default", "Preferences")
        if os.path.exists(pref_file):
            try:
                with open(pref_file, "r", encoding="utf-8") as f:
                    pjs = json.load(f)
                if "profile" in pjs:
                    pjs["profile"]["exit_type"] = "Normal"
                    pjs["profile"]["exited_cleanly"] = True
                with open(pref_file, "w", encoding="utf-8") as f:
                    json.dump(pjs, f)
            except Exception:
                pass

        env = os.environ.copy()
        env["DISPLAY"] = ":99"

        cmd = [
            "/usr/bin/chromium",
            "--no-sandbox",
            "--test-type",
            "--disable-extensions-except=/app/ext/cookie-accept",
            "--load-extension=/app/ext/cookie-accept",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-infobars",
            "--disable-session-crashed-bubble",
            "--disable-features=Translate,InfiniteSessionRestore",
            "--autoplay-policy=no-user-gesture-required",
            f"--user-data-dir={profile_dir}",
            f"--window-position={x},{y}",
            f"--window-size={w},{h}",
            f"--app={join_url}",
        ]
        proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log.info(f"Bolme {slot_num}: Chromium baslatildi (pid {proc.pid}), tekrar %{lesson.get('replayProgress')}, canli %{lesson.get('liveProgress')}")
        now = time.time()
        # Tekrar izlerken sadece tekrar orani artar; canli derste ise canli katilim orani artar
        start_pct = float(lesson.get("liveProgress" if live else "replayProgress") or 0)
        self.slots[slot_num] = {
            "active": True,
            "proc": proc,
            "lesson": lesson,
            "openedAt": now,
            "url": join_url,
            "isLive": live,
            "pctAtOpen": start_pct,
            "lastPct": start_pct,
            "lastGainTs": now,
        }
        self.cooldown.pop(lesson["activityId"], None)
        asyncio.create_task(self._enforce_geometry_and_autoplay(slot_num, x, y, w, h))
        if live:
            asyncio.create_task(self._live_screenshots(slot_num, lesson["name"]))
        return self.get_slots_public()[slot_num]

    async def _live_screenshots(self, slot_num: int, name: str):
        """Canli ders acilinca ekrani 20 sn, 1 dk ve 3 dk sonra kaydet (sorun olursa bakmak icin)."""
        for delay in (20, 40, 120):
            await asyncio.sleep(delay)
            stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime(time.time() + 3 * 3600))
            path = os.path.join(SHOT_DIR, f"{stamp}_canli_bolme{slot_num}.png")
            ok = await asyncio.get_running_loop().run_in_executor(None, capture_screen, path)
            if ok:
                log.info(f"Bolme {slot_num}: canli ders ekran goruntusu kaydedildi: {os.path.basename(path)}")

    async def _enforce_geometry_and_autoplay(self, slot_num: int, x: int, y: int, w: int, h: int):
        """Pencere tam yerine oturduktan sonra Perculus'un ortadaki Play butonuna normal fare tiklamasi yapar."""
        await asyncio.sleep(4.0)
        slot = self.slots.get(slot_num)
        if not slot or not slot["active"]:
            return
        proc = slot.get("proc")
        if not proc or proc.poll() is not None:
            return
        env = os.environ.copy()
        env["DISPLAY"] = ":99"
        try:
            # PID uzerinden pencereyi bulup tam 960x540 bolmesine yerlestir
            out = subprocess.check_output(
                ["xdotool", "search", "--pid", str(proc.pid)], env=env, stderr=subprocess.DEVNULL
            ).decode().strip().splitlines()
            log.debug(f"Bolme {slot_num}: {len(out)} pencere bulundu, yerine oturtuluyor")
            for wid in out:
                subprocess.run(
                    ["xdotool", "windowmove", wid, str(x), str(y), "windowsize", wid, str(w), str(h)],
                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
        except Exception as e:
            log.warning(f"Bolme {slot_num}: pencere bulunamadi/yerlestirilemedi: {e}")
        # Perculus tekrar oynaticisi yuklendikten sonra ortadaki Oynat simgesine 1 kez tikla
        await asyncio.sleep(5.0)
        slot = self.slots.get(slot_num)
        if not slot or not slot["active"]:
            return
        cx = x + (w // 2)
        cy = y + (h // 2)
        subprocess.run(
            ["xdotool", "mousemove", str(cx), str(cy), "click", "1"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        log.debug(f"Bolme {slot_num}: oynat tiklamasi yapildi ({cx},{cy})")

    async def sync_progress(self, only_active: bool = False) -> Dict[str, Any]:
        targets: List[Dict[str, Any]] = []
        if only_active:
            for s in (1, 2, 3, 4):
                if self.slots[s]["active"] and self.slots[s]["lesson"]:
                    targets.append(self.slots[s]["lesson"])
        else:
            # Aktif olanlar + eksik olan gecmis dersler
            seen = set()
            for s in (1, 2, 3, 4):
                if self.slots[s]["active"] and self.slots[s]["lesson"]:
                    l = self.slots[s]["lesson"]
                    targets.append(l)
                    seen.add(l["activityId"])
            for l in self.cached_lessons:
                if l["activityId"] not in seen and l.get("virtualClassRemoteId") and not l["isCompleted"]:
                    targets.append(l)

        updated = 0
        failed = 0
        for l in targets:
            try:
                await self.api_request(
                    "POST",
                    "api/virtualclass/calculateprogress",
                    payload={
                        "ActivityId": l["activityId"],
                        "VirtualClassRemoteId": l["virtualClassRemoteId"],
                    },
                )
                updated += 1
            except Exception as e:
                failed += 1
                log.warning(f"calculateprogress {l['name']}: {e}")

        await self.scan_all_lessons()
        # Slotlardaki lesson referanslarini guncelle
        lmap = {x["activityId"]: x for x in self.cached_lessons}
        for s in (1, 2, 3, 4):
            if self.slots[s]["active"] and self.slots[s]["lesson"]:
                aid = self.slots[s]["lesson"]["activityId"]
                if aid in lmap:
                    self.slots[s]["lesson"] = lmap[aid]
                    # Bolmedeki dersin yuzdesi arttiysa zamani kaydet (takilma algilama icin)
                    l = lmap[aid]
                    pct = float(l.get("liveProgress" if self.slots[s].get("isLive") else "replayProgress") or 0)
                    prev = self.slots[s].get("lastPct", 0)
                    if pct > prev:
                        self.slots[s]["lastPct"] = pct
                        self.slots[s]["lastGainTs"] = time.time()
                    log.info(f"Senkron bolme {s}{' (CANLI)' if self.slots[s].get('isLive') else ''}: {l['name'][:40]} | canli %{l.get('liveProgress')} tekrar %{l.get('replayProgress')} | izlenen oran %{prev} -> %{pct}{' ARTTI' if pct > prev else ' degismedi'} | ALMS: {l.get('almsResult')}")
        self.last_sync_ok = failed == 0
        if failed:
            log.warning(f"Senkron: {failed}/{len(targets)} ders icin calculateprogress basarisiz, takilma kontrolu bu tur atlanacak")
        self.last_sync_ts = time.time()
        return {"syncedCount": updated, "timestamp": self.last_sync_ts}

    async def fill_four_incomplete(self) -> Dict[str, Any]:
        if not self.cached_lessons:
            await self.scan_all_lessons()
        open_ids = {
            self.slots[s]["lesson"]["activityId"]
            for s in (1, 2, 3, 4)
            if self.slots[s]["active"] and self.slots[s]["lesson"]
        }
        now = time.time()
        candidates = [
            l for l in self.cached_lessons
            if not l["isCompleted"] and l["canReplayBoost"] and l["activityId"] not in open_ids
            and self.cooldown.get(l["activityId"], 0) < now
        ]
        # Sira: 1) ALMS'de henuz gecmeyenler, bunlarin icinde once yuzde aranmayan (katilim yeterli, hizli biter)
        #       2) ALMS'yi gecmis ama guvenlik hedefinin altindakiler
        candidates.sort(key=lambda l: (bool(l.get("almsCompleted")), bool(l.get("isPctType"))))
        opened = []
        for s in (1, 2, 3, 4):
            if self.slots[s]["active"]:
                continue
            # Acilamayan ders olursa (or. Perculus linki uretilemedi) siradakini dene
            while candidates:
                nxt = candidates.pop(0)
                try:
                    await self.open_lesson_in_slot(s, nxt["activityId"])
                    opened.append({"slot": s, "name": nxt["name"], "course": nxt["courseTitle"]})
                    break
                except Exception as e:
                    log.warning(f"Bolme {s} icin {nxt['name']} acilamadi: {e}")
        return {"opened": opened}

    def settings_public(self) -> Dict[str, Any]:
        return {"autoNext": self.auto_next, "autoLive": self.auto_live, "marginPct": self.margin_pct}

    def save_settings(self):
        try:
            os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
            tmp = SETTINGS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.settings_public(), f)
            os.replace(tmp, SETTINGS_FILE)
        except Exception as e:
            log.warning(f"Ayarlar kaydedilemedi: {e}")

    def get_slots_public(self) -> Dict[int, Any]:
        out = {}
        now = time.time()
        for s in (1, 2, 3, 4):
            info = self.slots[s]
            proc = info.get("proc")
            alive = bool(info["active"] and proc and proc.poll() is None)
            if info["active"] and not alive:
                info["active"] = False
                code = proc.poll() if proc else None
                log.warning(f"Bolme {s}: Chromium beklenmedik sekilde kapandi (cikis kodu {code}): {(info.get('lesson') or {}).get('name')}")
            _, _, _, _, pos_label = SLOT_GEOMETRY[s]
            out[s] = {
                "slot": s,
                "position": pos_label,
                "active": alive,
                "elapsedMin": round((now - info["openedAt"]) / 60.0, 1) if (alive and info["openedAt"]) else 0,
                "noGainMin": round((now - info.get("lastGainTs", now)) / 60.0, 1) if alive else 0,
                "lesson": info["lesson"] if alive else None,
            }
        return out

    def check_slots_to_close(self, now: Optional[float] = None) -> List[tuple]:
        """Bitmis/takilmis bolmeleri kapatir. Kapatilanlari (bolme, sebep) olarak dondurur."""
        now = now or time.time()
        closed = []
        for s in (1, 2, 3, 4):
            st = self.slots[s]
            if not (st["active"] and st["lesson"]):
                continue
            lesson = st["lesson"]
            dur_min = max(int(lesson.get("durationMin") or 90), 15)
            elapsed_min = (now - (st["openedAt"] or now)) / 60.0
            stalled_min = (now - st.get("lastGainTs", now)) / 60.0
            is_live = bool(st.get("isLive"))
            why = None
            if is_live:
                # Canli ders: yuzdeye bakilmaz (ALMS canli orani ders bitince hesaplayabilir).
                # Ders saati bitmediyse hic kapatilmaz; bittiyse canli listeden dustukten LIVE_GONE_MIN dk sonra.
                end_ts = lesson.get("endTs")
                if end_ts and now_tr() < end_ts:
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
                self.close_slot(s)
                closed.append((s, why))
        return closed

    async def join_scheduled_live(self):
        """Planlanan saati gelmis (ve bitmemis) derse girer. Ders saati boyunca her dakika yeniden dener."""
        t_now = now_tr()
        for l in list(self.cached_lessons):
            aid = l["activityId"]
            st, en = l.get("startTs"), l.get("endTs")
            if not (st and en and l.get("virtualClassRemoteId")):
                continue
            if not (st - LIVE_EARLY_MIN * 60 <= t_now <= en):
                continue
            if aid in self.joined_live_ids or any(
                    self.slots[s]["active"] and (self.slots[s]["lesson"] or {}).get("activityId") == aid for s in (1, 2, 3, 4)):
                continue
            tries = self.live_attempts.get(aid, 0)
            if tries >= 60:
                continue
            target_slot = self.pick_slot_for_live()
            log.info(f"Ders saati geldi ({l['scheduleText']}): {l['courseTitle']} / {l['name']} -> bolme {target_slot} (deneme {tries + 1})")
            try:
                await self.open_lesson_in_slot(target_slot, aid, live=True)
                self.joined_live_ids.add(aid)
                self.live_attempts.pop(aid, None)
                log.info(f"Canli derse ders saatine gore girildi: bolme {target_slot}")
            except Exception as e:
                self.live_attempts[aid] = tries + 1
                log.error(f"Ders saatinde giris basarisiz (deneme {tries + 1}), 1 dk sonra tekrar: {e}")

    def pick_slot_for_live(self) -> int:
        """Canli ders icin bolme: once bos olan, yoksa en az ihtiyac duyulan tekrar dersinin bolmesi."""
        for s in (1, 2, 3, 4):
            if not self.slots[s]["active"]:
                return s
        def need(s: int):
            st = self.slots[s]
            l = st.get("lesson") or {}
            # Kucuk deger = once feda edilir: canli olmayan, ALMS'yi gecmis, kalani en cok olan
            return (bool(st.get("isLive")), not l.get("almsCompleted"), -float(l.get("replayNeeded") or 0))
        return min((1, 2, 3, 4), key=need)

    async def auto_fill(self):
        """7/24 mod: 'Bitenin yerine siradakini ac' aciksa bos bolmeleri eksik derslerle doldurur."""
        if not self.auto_next:
            return
        if all(self.slots[s]["active"] for s in (1, 2, 3, 4)):
            return
        res = await self.fill_four_incomplete()
        for o in res["opened"]:
            log.info(f"Bolme {o['slot']}: {o['course']} / {o['name']}")

    async def background_loop(self):
        tick = 0
        # Panel acilinca (or. sunucu yeniden basladiktan sonra) bolmeleri hemen doldur
        await asyncio.sleep(5)
        try:
            self.get_slots_public()
            await self.auto_fill()
        except Exception as e:
            log.error(f"Acilis doldurma hatasi: {e}")
        while True:
            await asyncio.sleep(60)
            tick += 1
            try:
                # 1) Canli ders kontrolu (her 60 sn)
                if self.auto_live:
                    try:
                        live_list = await self.api_request("GET", "api/virtualclass/my?Skip=0&Take=5&lastActivityId=0")
                        new_now = {lv.get("activityId") for lv in live_list if lv.get("activityId")} if isinstance(live_list, list) else set()
                        self.live_check_ok = isinstance(live_list, list)
                        if not self.live_check_ok:
                            log.warning(f"Canli ders sorgusu beklenmeyen yanit: {str(live_list)[:300]}")
                        elif new_now != self.live_now:
                            log.info(f"Canli ders listesi degisti: eklenen {sorted(new_now - self.live_now)}, cikan {sorted(self.live_now - new_now)}")
                        else:
                            log.debug(f"Canli ders kontrolu: {len(new_now)} ders")
                        self.live_now = new_now
                    except Exception as e:
                        self.live_check_ok = False
                        live_list = None
                        log.error(f"Canli ders sorgusu hatasi: {e}")
                    if isinstance(live_list, list) and len(live_list) > 0:
                        t_now = now_tr()
                        for lv in live_list:
                            aid = lv.get("activityId")
                            # ALMS bu listede yaklasan dersleri de dondurur (17.12.2026): sadece ders saati gelmisse gir
                            st_ts, en_ts = parse_tr(lv.get("actualStartTime")), parse_tr(lv.get("actualEndTime"))
                            in_window = (not st_ts) or (st_ts - LIVE_EARLY_MIN * 60 <= t_now and (not en_ts or t_now <= en_ts))
                            if aid and aid not in self.live_seen_raw:
                                # Ilk goruste ham veriyi kaydet. Imzali/gecici linkler yazilmaz.
                                self.live_seen_raw.add(aid)
                                safe = {k: v for k, v in lv.items() if not any(x in k.lower() for x in ("avatar", "url", "path"))}
                                log.info(f"Canli ders HAM VERI ({'ders saati' if in_window else 'yaklasan'}): {json.dumps(safe, ensure_ascii=False)[:3000]}")
                            if not aid or aid in self.joined_live_ids:
                                continue
                            if not in_window:
                                continue
                            tries = self.live_attempts.get(aid, 0)
                            if tries >= 15:
                                continue
                            try:
                                await self.scan_all_lessons()
                                target_slot = self.pick_slot_for_live()
                                log.info(f"Canli ders bulundu, bolme {target_slot}'e aciliyor (deneme {tries + 1}/15): {aid}")
                                await self.open_lesson_in_slot(target_slot, aid, live=True)
                                self.joined_live_ids.add(aid)
                                self.live_attempts.pop(aid, None)
                                log.info(f"Canli derse girildi: bolme {target_slot}")
                            except Exception as e:
                                self.live_attempts[aid] = tries + 1
                                log.error(f"Canli derse girilemedi (deneme {tries + 1}/15), 1 dk sonra tekrar denenecek: {e}")

                # 1b) Yedek yol: ders saati geldiyse ALMS canli listesinde gorunmese de gir
                if self.auto_live:
                    await self.join_scheduled_live()

                # 2) Her 3 dakikada bir acik bolmelerin ilerlemesini ALMSP'ye senkronize et
                any_active = any(self.slots[s]["active"] for s in (1, 2, 3, 4))
                if any_active and (tick % 3 == 0):
                    await self.sync_progress(only_active=True)
                    if self.auto_next:
                        self.check_slots_to_close()

            except Exception as e:
                log.error(f"Dongu hatasi: {e}")
            # 3) Her dakika: bos ya da cokmus bolme varsa doldur (ustteki adimlar hata verse de)
            try:
                self.get_slots_public()  # olen Chromium sureclerini bos bolme olarak isaretler
                await self.auto_fill()
            except Exception as e:
                log.error(f"Doldurma hatasi: {e}")


mgr = AlmspManager()


async def handle_index(request: web.Request):
    return web.FileResponse("/app/static/index.html")


def account_public() -> Dict[str, Any]:
    return {
        "username": mgr.username,
        "fullName": mgr.profile.get("fullName", ""),
        "studentNo": mgr.profile.get("studentNo", ""),
        "hasPassword": bool(mgr.password),
        "error": mgr.login_error,
    }


async def handle_state(request: web.Request):
    refresh = request.query.get("refresh") == "1"
    scan_error = None
    if refresh or not mgr.cached_lessons:
        try:
            await mgr.scan_all_lessons()
        except Exception as e:
            scan_error = str(e)
    total = len(mgr.cached_lessons)
    completed = sum(1 for x in mgr.cached_lessons if x["isCompleted"])
    incomplete_replayable = sum(1 for x in mgr.cached_lessons if not x["isCompleted"] and x["canReplayBoost"])
    return web.json_response({
        "summary": {
            "total": total,
            "completed": completed,
            "incomplete": total - completed,
            "incompleteReplayable": incomplete_replayable,
            "lastScanTs": mgr.last_scan_ts,
            "lastSyncTs": mgr.last_sync_ts,
            "courseCount": len(mgr.courses),
        },
        "settings": mgr.settings_public(),
        "slots": mgr.get_slots_public(),
        "lessons": mgr.cached_lessons,
        "account": account_public(),
        "scanError": scan_error,
    })


async def handle_account_get(request: web.Request):
    return web.json_response({"ok": True, "account": account_public()})


async def handle_account_set(request: web.Request):
    body = await request.json()
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    if not password and username == mgr.username:
        password = mgr.password  # sadece tekrar dene
    if not username or not password:
        return web.json_response({"ok": False, "error": "Kullanıcı adı ve şifre gerekli."}, status=400)
    try:
        await mgr.set_credentials(username, password)
    except RuntimeError as e:
        return web.json_response({"ok": False, "error": str(e), "account": account_public()}, status=400)
    try:
        await mgr.scan_all_lessons()
    except Exception as e:
        log.warning(f"Giris sonrasi tarama hatasi: {e}")
    return web.json_response({"ok": True, "account": account_public()})


def _tail(path: str, lines: int) -> List[str]:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            block, data = 65536, b""
            while size > 0 and data.count(b"\n") <= lines:
                step = min(block, size)
                size -= step
                f.seek(size)
                data = f.read(step) + data
        return data.decode("utf-8", "replace").splitlines()[-lines:]
    except FileNotFoundError:
        return []


async def handle_logs(request: web.Request):
    lines = max(10, min(int(request.query.get("lines", "300")), 3000))
    level = request.query.get("level", "all")
    rows = _tail(os.path.join(LOG_DIR, "panel.log"), lines * (4 if level != "all" else 1))
    if level == "info":
        rows = [r for r in rows if " DEBUG " not in r[:30]]
    elif level == "error":
        rows = [r for r in rows if (" WARNING " in r[:30] or " ERROR " in r[:30])]
    return web.json_response({"ok": True, "lines": rows[-lines:]})


async def handle_shots(request: web.Request):
    shots = sorted((x for x in os.listdir(SHOT_DIR) if x.endswith(".png")), reverse=True)
    return web.json_response({"ok": True, "shots": shots[:60]})


async def handle_shot_file(request: web.Request):
    name = request.match_info["name"]
    if not re.fullmatch(r"[\w\-]+\.png", name):
        raise web.HTTPNotFound()
    path = os.path.join(SHOT_DIR, name)
    if not os.path.isfile(path):
        raise web.HTTPNotFound()
    return web.FileResponse(path)


async def handle_take_shot(request: web.Request):
    stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime(time.time() + 3 * 3600))
    name = f"{stamp}_elle.png"
    ok = await asyncio.get_running_loop().run_in_executor(None, capture_screen, os.path.join(SHOT_DIR, name))
    if ok:
        log.info(f"Elle ekran goruntusu alindi: {name}")
    return web.json_response({"ok": ok, "name": name if ok else None})


async def handle_open(request: web.Request):
    body = await request.json()
    slot = int(body["slot"])
    activity_id = str(body["activityId"])
    info = await mgr.open_lesson_in_slot(slot, activity_id)
    return web.json_response({"ok": True, "slot": info, "slots": mgr.get_slots_public()})


async def handle_close(request: web.Request):
    body = await request.json()
    slot = int(body.get("slot", 0))
    if slot == 0:
        for s in (1, 2, 3, 4):
            mgr.close_slot(s)
    else:
        mgr.close_slot(slot)
    return web.json_response({"ok": True, "slots": mgr.get_slots_public()})


async def handle_fill(request: web.Request):
    res = await mgr.fill_four_incomplete()
    return web.json_response({"ok": True, **res, "slots": mgr.get_slots_public()})


async def handle_sync(request: web.Request):
    body = await request.json() if request.can_read_body else {}
    only_active = bool(body.get("onlyActive", False))
    res = await mgr.sync_progress(only_active=only_active)
    return web.json_response({"ok": True, **res, "slots": mgr.get_slots_public(), "lessons": mgr.cached_lessons})


async def handle_settings(request: web.Request):
    body = await request.json()
    if "autoNext" in body:
        mgr.auto_next = bool(body["autoNext"])
    if "autoLive" in body:
        mgr.auto_live = bool(body["autoLive"])
    target_changed = False
    if "marginPct" in body:
        try:
            t = float(body["marginPct"])
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "Pay bir sayı olmalı."}, status=400)
        if not 0 <= t <= 30:
            return web.json_response({"ok": False, "error": "Pay 0 ile 30 arasında olmalı."}, status=400)
        target_changed = t != mgr.margin_pct
        mgr.margin_pct = t
    mgr.save_settings()
    log.info(f"Ayarlar degisti: {mgr.settings_public()}")
    if target_changed:
        try:
            await mgr.scan_all_lessons()
        except Exception as e:
            log.warning(f"Hedef degisince tarama hatasi: {e}")
    return web.json_response({"ok": True, "settings": mgr.settings_public()})


async def on_startup(app: web.Application):
    await mgr.start()
    app["bg_task"] = asyncio.create_task(mgr.background_loop())


async def on_cleanup(app: web.Application):
    app["bg_task"].cancel()
    await mgr.close()


@web.middleware
async def json_error_middleware(request: web.Request, handler):
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except Exception as e:
        log.error(f"Panel API hatasi {request.method} {request.path}: {e}\n{traceback.format_exc()}")
        return web.json_response({"ok": False, "error": str(e)}, status=500)


def create_app() -> web.Application:
    app = web.Application(middlewares=[json_error_middleware])
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    app.router.add_get("/", handle_index)
    app.router.add_get("/api/state", handle_state)
    app.router.add_post("/api/open", handle_open)
    app.router.add_post("/api/close", handle_close)
    app.router.add_post("/api/fill", handle_fill)
    app.router.add_post("/api/sync", handle_sync)
    app.router.add_post("/api/settings", handle_settings)
    app.router.add_get("/api/account", handle_account_get)
    app.router.add_get("/api/logs", handle_logs)
    app.router.add_get("/api/shots", handle_shots)
    app.router.add_get("/api/shots/{name}", handle_shot_file)
    app.router.add_post("/api/screenshot", handle_take_shot)
    app.router.add_post("/api/account", handle_account_set)
    return app


if __name__ == "__main__":
    web.run_app(create_app(), host="0.0.0.0", port=8090)
