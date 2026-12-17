"""ALMS istemcisi: giris (token), API istekleri ve ders izlemeye gereken uc noktalar.

Sifre, token ve giris linki parametreleri asla loga yazilmaz.
"""
import asyncio
import base64
import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import aiohttp

from .storage import Storage

log = logging.getLogger("almscore.client")


class AlmsError(RuntimeError):
    """ALMS'ye ulasilamadi ya da istek reddedildi (mesaj kullaniciya gosterilebilir)."""


@dataclass(frozen=True)
class SchoolConfig:
    """Okula ozgu adresler. Baska bir ALMS okulu icin yeni bir SchoolConfig yeterli."""
    name: str
    site: str  # or. uzaktanogretim.kapadokya.edu.tr
    auth_url: str = "https://almsp-auth-prod-kubernetes.almscloud.com/connect/token"
    api_base: str = "https://almsp-api-prod-kubernetes.almscloud.com"

    @property
    def origin(self) -> str:
        return f"https://{self.site}"


KUN = SchoolConfig(name="Kapadokya Üniversitesi", site="uzaktanogretim.kapadokya.edu.tr")


def login_error_text(status: int, body: str) -> str:
    try:
        js = json.loads(body)
        msg = js.get("error_description") or js.get("error") or ""
    except Exception:
        msg = ""
    if status in (400, 401):
        return "ALMS kullanıcı adı veya şifresi kabul edilmedi" + (f" ({msg})" if msg else "") + "."
    return f"ALMS'ye bağlanılamadı (HTTP {status})" + (f": {msg}" if msg else "") + "."


def profile_from_token(token: str) -> Dict[str, str]:
    """ALMS token'i (JWT) icindeki ad/soyad/ogrenci no bilgisini okur."""
    try:
        part = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        full = " ".join(x for x in (claims.get("name"), claims.get("familyname")) if x).strip()
        return {"fullName": full, "studentNo": str(claims.get("givenname") or "")}
    except Exception:
        return {}


class AlmsClient:
    def __init__(self, storage: Storage, school: SchoolConfig = KUN, timeout_s: int = 25):
        self.storage = storage
        self.school = school
        self.timeout_s = timeout_s
        self.http: Optional[aiohttp.ClientSession] = None
        self.username, self.password = storage.load_credentials()
        self.access_token: Optional[str] = None
        self.token_expiry: float = 0.0
        self.login_error: Optional[str] = None
        self.profile: Dict[str, str] = {}  # giris yapilan hesabin adi ve ogrenci no

    async def start(self) -> None:
        if self.http is None:
            self.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=self.timeout_s))

    async def close(self) -> None:
        if self.http:
            await self.http.close()
            self.http = None

    # ------------------------------------------------------------------ giris
    async def fetch_token(self, username: str, password: str) -> Dict[str, Any]:
        """ALMS'den token alir; basarisizsa anlasilir bir mesajla AlmsError atar."""
        await self.start()
        data = {
            "client_id": "api",
            "grant_type": "password",
            "username": username,
            "password": password,
            "googleCaptchaToken": "undefined",
            "address": self.school.site,
            "port": "80",
        }
        headers = {"Content-Type": "application/x-www-form-urlencoded", "Origin": self.school.origin}
        try:
            async with self.http.post(self.school.auth_url, data=data, headers=headers) as resp:
                txt = await resp.text()
                if resp.status != 200:
                    raise AlmsError(login_error_text(resp.status, txt))
                return json.loads(txt)
        except aiohttp.ClientError as e:
            raise AlmsError(f"ALMS'ye bağlanılamadı: {e}")
        except asyncio.TimeoutError:
            raise AlmsError("ALMS'ye bağlanılamadı: zaman aşımı.")

    def _store_token(self, js: Dict[str, Any]) -> None:
        self.profile = profile_from_token(js["access_token"]) or self.profile
        self.access_token = js["access_token"]
        self.token_expiry = time.time() + int(js.get("expires_in", 21600)) - 600

    async def get_token(self, force: bool = False) -> str:
        if not force and self.access_token and time.time() < self.token_expiry:
            return self.access_token
        if not self.username or not self.password:
            self.login_error = "ALMS kullanıcı adı ve şifresi girilmemiş."
            raise AlmsError(self.login_error)
        try:
            js = await self.fetch_token(self.username, self.password)
        except AlmsError as e:
            self.access_token = None
            self.login_error = str(e)
            log.error(f"ALMS girisi basarisiz (kullanici {self.username}): {e}")
            raise
        self._store_token(js)
        self.login_error = None
        log.info(f"ALMS girisi basarili: {self.profile.get('fullName', '?')} ({self.username}), "
                 f"token {int(self.token_expiry - time.time()) // 60} dk gecerli")
        return self.access_token

    async def check_login(self, username: str, password: str) -> Dict[str, str]:
        """Bilgileri sadece dener (kaydetmez, mevcut oturumu degistirmez). Basarisizsa AlmsError atar."""
        js = await self.fetch_token(username, password)
        return profile_from_token(js["access_token"]) or {}

    async def set_credentials(self, username: str, password: str) -> bool:
        """Once yeni bilgilerle giris dener; basariliysa kaydeder. Hesap degistiyse True dondurur."""
        js = await self.fetch_token(username, password)
        self.storage.save_credentials(username, password)
        old = self.username
        self.username, self.password = username, password
        self._store_token(js)
        self.login_error = None
        log.info(f"ALMS hesabi degisti: {old} -> {username} ({self.profile.get('fullName', '?')})")
        return old != username

    def account_public(self) -> Dict[str, Any]:
        return {
            "username": self.username,
            "fullName": self.profile.get("fullName", ""),
            "studentNo": self.profile.get("studentNo", ""),
            "hasPassword": bool(self.password),
            "error": self.login_error,
        }

    # ------------------------------------------------------------------ API
    async def request(self, method: str, path: str, payload: Any = None, raw_json: Optional[str] = None) -> Any:
        await self.start()
        for attempt in range(2):
            tok = await self.get_token(force=(attempt == 1))
            headers = {"Authorization": f"Bearer {tok}", "Origin": self.school.origin, "Accept": "application/json"}
            kwargs: Dict[str, Any] = {"headers": headers}
            if raw_json is not None:
                headers["Content-Type"] = "application/json"
                kwargs["data"] = raw_json.encode("utf-8")
            elif payload is not None:
                headers["Content-Type"] = "application/json"
                kwargs["data"] = json.dumps(payload).encode("utf-8")
            url = f"{self.school.api_base}/{path.lstrip('/')}"
            t0 = time.time()
            async with self.http.request(method, url, **kwargs) as resp:
                body = await resp.text()
                log.debug(f"API {method} {path.split('?')[0]} -> {resp.status} "
                          f"({int((time.time() - t0) * 1000)} ms, {len(body)} bayt)")
                if resp.status == 401 and attempt == 0:
                    log.info("API 401: token yenileniyor")
                    continue
                if resp.status != 200:
                    log.warning(f"API {method} {path} HATA {resp.status}: {body[:300]}")
                    raise AlmsError(f"API {path} hata ({resp.status}): {body[:200]}")
                if not body.strip():
                    return None
                try:
                    return json.loads(body)
                except json.JSONDecodeError:
                    return body.strip().strip('"')
        raise AlmsError(f"API {path}: yetki yenilenemedi")

    # ------------------------------------------------------------------ uc noktalar
    async def enrolled_courses(self) -> List[Dict[str, str]]:
        """Hesabin kayitli oldugu aktif dersler: [{title, classId, courseId}]."""
        res = await self.request("POST", "api/course/enrolledcourses",
                                 payload={"Take": 1000, "Skip": 0, "SearchCourseName": "", "ActiveStatus": 1,
                                          "CourseDateFilter": 4})
        if not isinstance(res, list):
            raise AlmsError(f"Beklenmeyen ders listesi yaniti: {str(res)[:120]}")
        courses = [{"title": c.get("name") or "İsimsiz Ders", "classId": c["classId"], "courseId": c["courseId"]}
                   for c in res if c.get("classId") and c.get("courseId")]
        courses.sort(key=lambda c: c["title"])
        return courses

    async def activities(self, course: Dict[str, str]) -> List[Dict[str, Any]]:
        """Dersin tum etkinlikleri (VirtualClass, Document, Assignment...)."""
        res = await self.request("POST", "api/activity/activitylist", payload={
            "ActivityId": "", "ClassId": course["classId"], "CourseId": course["courseId"], "GetActivityType": 3,
            "Skip": 0, "Take": 200, "TermWeekId": "-1", "GetOnlyPassiveList": False, "weekZero": False})
        return res if isinstance(res, list) else []

    async def enrollments(self) -> Dict[str, Dict[str, Any]]:
        """Etkinlik basina ilerleme kaydi: activityId -> enrollment."""
        res = await self.request("POST", "api/enrollment/get", raw_json='"0"')
        out: Dict[str, Dict[str, Any]] = {}
        if isinstance(res, list):
            for e in res:
                if e.get("activityId"):
                    out[e["activityId"]] = e
        return out

    async def join_url(self, lesson: Dict[str, Any]) -> str:
        """Perculus giris linki (ALMS'deki 'Tekrarini Izle' / canli derse gir ile ayni)."""
        url = await self.request("POST", "api/virtualclass/join", payload={
            "ActivityId": lesson["activityId"], "VirtualClassRemoteId": lesson["virtualClassRemoteId"],
            "ClassId": lesson["classId"]})
        if not isinstance(url, str) or not url.startswith("http"):
            raise AlmsError(f"Perculus linki üretilemedi: {str(url)[:300]}")
        return url

    async def calculate_progress(self, lesson: Dict[str, Any]) -> None:
        """ALMS'ye Perculus istatistiklerinden yuzdeyi yeniden hesaplatir."""
        await self.request("POST", "api/virtualclass/calculateprogress", payload={
            "ActivityId": lesson["activityId"], "VirtualClassRemoteId": lesson["virtualClassRemoteId"]})

    async def content_menu(self, course: Dict[str, str]) -> Dict[str, Any]:
        """Dersin haftalari (termWeeks: termWeekId, week, weekLabel...)."""
        res = await self.request("POST", "api/activity/contentpagemenu",
                                 payload={"ClassId": course["classId"], "CourseId": course["courseId"]})
        return res if isinstance(res, dict) else {}

    async def download_file(self, file_path: str, dest: str, on_progress=None, chunk: int = 256 * 1024) -> int:
        """Materyal dosyasini indirir: filePath -> imzali depolama linki -> dosya. Yazilan bayti dondurur.

        Once dest + '.part' dosyasina yazilir, bitince adi degistirilir (yarim dosya kalmaz).
        Imzali link loga yazilmaz.
        """
        await self.start()
        signed = await self.request("GET", file_path.replace(self.school.api_base + "/", ""))
        if not isinstance(signed, str) or not signed.startswith("http"):
            raise AlmsError(f"İndirme linki alınamadı: {str(signed)[:120]}")
        part = dest + ".part"
        written = 0
        try:
            async with self.http.get(signed, timeout=aiohttp.ClientTimeout(total=None, sock_read=120)) as resp:
                if resp.status != 200:
                    raise AlmsError(f"Dosya indirilemedi (HTTP {resp.status})")
                total = int(resp.headers.get("Content-Length") or 0)
                with open(part, "wb") as f:
                    async for block in resp.content.iter_chunked(chunk):
                        f.write(block)
                        written += len(block)
                        if on_progress:
                            on_progress(written, total)
            os.replace(part, dest)
        except BaseException:
            try:
                os.remove(part)
            except OSError:
                pass
            raise
        return written

    async def live_classes(self) -> List[Dict[str, Any]]:
        """ALMS'nin 'su an canli derslerim' listesi."""
        res = await self.request("GET", "api/virtualclass/my?Skip=0&Take=5&lastActivityId=0")
        if not isinstance(res, list):
            raise AlmsError(f"Canli ders sorgusu beklenmeyen yanit: {str(res)[:300]}")
        return res
