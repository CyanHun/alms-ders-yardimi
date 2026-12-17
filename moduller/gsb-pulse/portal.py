"""GSB Wi-Fi portali (wifi.gsb.gov.tr): sayfa ayristirma ve aiohttp istemcisi.

Portal Spring Security girisi ve PrimeFaces (JSF) formlari kullanir. Bu dosya:
- index.html'den canli kota ve oturum bilgisini okur (Turkce ve Ingilizce portal dili),
- /j_spring_security_check ile giris yapar, "maksimum cihaz" sayfasini ve diger cihazi cikarma formunu tanir,
- oturumu portalin kendi 'Oturumu Sonlandir' dugmesiyle kapatir.

Guvenlik kurallari: sadece https://wifi.gsb.gov.tr'ye baglanilir (baska adrese yonlendirme durdurulur), sertifika
her zaman dogrulanir (dogrulanamazsa sifre GONDERILMEZ), CAPTCHA asilmaz, sifre ve T.C. no loga yazilmaz.

Bu surum, UruxUs'un MIT lisansli GSB Pulse projesinden (https://github.com/UruxUs/gsb-pulse) esinlenilerek ve
protokol bilgisi oradan alinarak aiohttp ile yeniden yazilmistir. Bkz. NOTICE.md.
"""
import asyncio
import html as stdhtml
import random
import re
import ssl
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import aiohttp

BASE_URL = "https://wifi.gsb.gov.tr"
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")

CAPTCHA_MARKERS = ("captcha", "recaptcha", "doğrulama kodu", "dogrulama kodu", "güvenlik kodu", "guvenlik kodu",
                   "tek kullanımlık şifre")
MAX_DEVICE_MARKERS = ("maksimumcihazhakkidolu", "maksimum cihaz hakkı dolu", "maksimum cihaz hakki dolu",
                      "maksimum giriş sayısına ulaştınız", "maksimum giris sayisina ulastiniz", "maximum device",
                      "maximum login")
INVALID_CRED_MARKERS = ("kullanıcı adı veya şifre hatalı", "kullanici adi veya sifre hatali", "invalid username or password",
                        "bad credentials", "hatalı şifre", "hatali sifre", "kimlik doğrulama başarısız", "login_error")
KICK_LABELS = ("sonlandır", "sonlandir", "durdur", "end session", "terminate", "disconnect", "servisi durdur")
END_SESSION_LABELS = ("end session", "oturumu sonlandır", "oturumu sonlandir", "çıkış", "cikis", "logout")

VIEW_STATE_RE = re.compile(r'name=["\']javax\.faces\.ViewState["\'][^>]*value=["\']([^"\']+)["\']|'
                           r'value=["\']([^"\']+)["\'][^>]*name=["\']javax\.faces\.ViewState["\']', re.I)
PF_SOURCE_RE = re.compile(r"""PrimeFaces\.ab\(\{[^}]*?s\s*:\s*["']([^"']+)["']""", re.I | re.S)
REDIRECT_XML_RE = re.compile(r'<redirect\s+url="([^"]+)"', re.I)


# ---------------------------------------------------------------------------------------------- metin
def clean_text(s: str) -> str:
    return " ".join(stdhtml.unescape(s or "").replace(" ", " ").split()).strip()


def norm_label(s: str) -> str:
    return clean_text(s).lower().replace("̇", "").rstrip(":").strip()


def parse_number(raw: str) -> Optional[float]:
    """'32.768,00' / '4556.14' / '1,5 GB' -> MB (GB ise 1024 ile carpilir). Anlasilmazsa None."""
    s = clean_text(raw)
    is_gb = bool(re.search(r"\bgb\s*$", s, re.I))
    s = re.sub(r"\s*(?:mb|gb)\s*$", "", s, flags=re.I).replace(" ", "")
    if not s:
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        v = float(s)
    except ValueError:
        return None
    return None if v < 0 else (v * 1024.0 if is_gb else v)


def parse_duration_seconds(raw: str) -> int:
    """'0 Day 2 h 15 m 40 s', '15 Gün 23 s 36 dk 24 sn' ya da '01:15:30' -> saniye."""
    text = clean_text(raw).lower().replace("̇", "")
    if not text:
        return 0
    turkish = any(t in text for t in ("gün", "gun", "gn", "saat", "dk", "dakika", "sn", "saniye"))

    def grab(pattern: str) -> int:
        m = re.search(pattern, text)
        return int(m.group(1)) if m else 0
    days = grab(r"(\d+)\s*(?:days?|gün|gun|gn\b|d\b)")
    if turkish:
        hours, mins, secs = grab(r"(\d+)\s*(?:saat|sa\b|s\b)"), grab(r"(\d+)\s*(?:dakika|dk\b)"), grab(r"(\d+)\s*(?:saniye|sn\b)")
    else:
        hours, mins, secs = grab(r"(\d+)\s*(?:hours?|hr\b|h\b)"), grab(r"(\d+)\s*(?:mins?|minutes?|m\b)"), grab(r"(\d+)\s*(?:secs?|seconds?|s\b)")
    total = days * 86400 + hours * 3600 + mins * 60 + secs
    if total:
        return total
    m = re.search(r"\b(\d{1,3}):(\d{2})(?::(\d{2}))?\b", text)
    if m:
        a, b, c = int(m.group(1)), int(m.group(2)), m.group(3)
        return a * 3600 + b * 60 + int(c) if c is not None else a * 60 + b
    return 0


# ---------------------------------------------------------------------------------------------- html
class _Cap:
    __slots__ = ("kind", "attrs", "buf")

    def __init__(self, kind: str, attrs: Dict[str, str]):
        self.kind, self.attrs, self.buf = kind, attrs, []


class Page(HTMLParser):
    """Portal sayfasindan ihtiyac duyulan parcalari toplar: hucreler, satirlar, span'ler, formlar, ViewState."""

    def __init__(self, text: str):
        super().__init__(convert_charrefs=True)
        self.cells: List[str] = []
        self.rows: List[str] = []
        self.spans: List[Tuple[str, str]] = []
        self.ids: set = set()
        self.forms: List[Dict[str, Any]] = []
        self.view_state = ""
        self._cap: List[_Cap] = []
        self._form: Optional[Dict[str, Any]] = None
        self.feed(re.sub(r"^\s*<\?xml[^>]*\?>", "", text or "", count=1, flags=re.I))
        self.close()

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if a.get("id"):
            self.ids.add(a["id"])
        if tag in ("td", "th", "tr", "span", "button"):
            self._cap.append(_Cap(tag, a))
        elif tag == "form":
            self._form = {"action": a.get("action", ""), "id": a.get("id", ""), "name": a.get("name", ""),
                          "buttons": [], "hidden": {}, "html": ""}
            self.forms.append(self._form)
        elif tag == "input":
            typ, name, val = a.get("type", "text").lower(), a.get("name", ""), a.get("value", "")
            if typ == "hidden" and name:
                if self._form is not None:
                    self._form["hidden"][name] = val
                if name == "javax.faces.ViewState" and not self.view_state:
                    self.view_state = val
            elif typ == "submit" and self._form is not None:
                self._form["buttons"].append({"id": a.get("id", ""), "name": name, "onclick": a.get("onclick", ""), "text": val})
        if self._form is not None:
            self._form["html"] += self.get_starttag_text() or ""

    def handle_endtag(self, tag):
        if tag == "form":
            self._form = None
            return
        for i in range(len(self._cap) - 1, -1, -1):
            c = self._cap[i]
            if c.kind == tag:
                del self._cap[i:]
                text = clean_text("".join(c.buf))
                if tag in ("td", "th"):
                    self.cells.append(text)
                elif tag == "tr":
                    self.rows.append(text)
                elif tag == "span":
                    self.spans.append((c.attrs.get("class", ""), text))
                elif tag == "button" and self._form is not None:
                    self._form["buttons"].append({"id": c.attrs.get("id", ""), "name": c.attrs.get("name", ""),
                                                  "onclick": c.attrs.get("onclick", ""), "text": text})
                break

    def handle_data(self, data):
        for c in self._cap:
            c.buf.append(data)
        if self._form is not None:
            self._form["html"] += data


def page_has_login_form(text: str) -> bool:
    low = (text or "").lower()
    return "j_spring_security_check" in low or 'name="j_username"' in low or "name='j_username'" in low


def page_has_captcha(text: str) -> bool:
    """CAPTCHA isareti var mi? (<head> ve <script> icindeki kullanilmayan captcha betikleri sayilmaz.)"""
    low = re.sub(r"<head[^>]*>.*?</head>", " ", re.sub(r"<script[^>]*>.*?</script>", " ", (text or "").lower(), flags=re.S), flags=re.S)
    return any(m in low for m in CAPTCHA_MARKERS)


def looks_like_max_device(text: str, location: str = "") -> bool:
    low = (text or "").lower()
    loc = (location or "").lower()
    return "maksimumcihazhakkidolu" in loc or "maxdevice" in loc or any(m in low for m in MAX_DEVICE_MARKERS)


def extract_view_state(text: str) -> str:
    m = VIEW_STATE_RE.search(text or "")
    return stdhtml.unescape(m.group(1) or m.group(2)) if m else ""


def same_host(url: str, base: str = BASE_URL) -> bool:
    try:
        a, b = urlparse(url), urlparse(base)
        return a.scheme == b.scheme and (a.hostname or "").lower() == (b.hostname or "").lower() and a.port == b.port
    except Exception:
        return False


# ---------------------------------------------------------------------------------------------- veri
@dataclass
class QuotaPackage:
    kind: str
    total_mb: float
    remaining_mb: float
    start_date: str = ""
    end_date: str = ""
    remaining_time: str = ""
    remaining_days: Optional[float] = None

    @property
    def used_mb(self) -> float:
        return max(0.0, self.total_mb - self.remaining_mb)

    @property
    def percent_remaining(self) -> float:
        return self.remaining_mb / self.total_mb * 100.0 if self.total_mb > 0 else 0.0

    @property
    def daily_budget_mb(self) -> Optional[float]:
        return self.remaining_mb / max(self.remaining_days, 0.25) if self.remaining_days else None

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": self.kind, "totalMb": round(self.total_mb, 2), "remainingMb": round(self.remaining_mb, 2),
                "usedMb": round(self.used_mb, 2), "percentRemaining": round(self.percent_remaining, 1),
                "startDate": self.start_date, "endDate": self.end_date, "remainingTime": self.remaining_time,
                "remainingDays": round(self.remaining_days, 2) if self.remaining_days else None,
                "dailyBudgetMb": round(self.daily_budget_mb, 1) if self.daily_budget_mb else None}


@dataclass
class Status:
    reachable: bool
    authenticated: bool
    owner: str = ""
    session_text: str = ""
    session_seconds: int = 0
    login_time: str = ""
    version: str = ""
    packages: List[QuotaPackage] = field(default_factory=list)
    error: str = ""
    fetched_at: float = field(default_factory=time.time)

    def primary(self) -> Optional[QuotaPackage]:
        for p in self.packages:
            if p.kind.lower() in ("total", "toplam", "genel", "ana paket", "genel kota"):
                return p
        return max(self.packages, key=lambda p: p.total_mb) if self.packages else None

    def social(self) -> Optional[QuotaPackage]:
        return next((p for p in self.packages if "social" in p.kind.lower() or "sosyal" in p.kind.lower()), None)

    def to_dict(self) -> Dict[str, Any]:
        pr, so = self.primary(), self.social()
        return {"reachable": self.reachable, "authenticated": self.authenticated, "owner": self.owner,
                "sessionText": self.session_text, "sessionSeconds": self.session_seconds, "loginTime": self.login_time,
                "version": self.version, "packages": [p.to_dict() for p in self.packages],
                "primary": pr.to_dict() if pr else None, "social": so.to_dict() if so else None,
                "error": self.error, "fetchedAt": self.fetched_at}


@dataclass
class Pending:
    """Maksimum cihaz sayfasindaki 'Sonlandir' formu (onay beklerken ayni oturum acik tutulur)."""
    session: Any
    action_url: str
    referer: str
    form_name: str
    source_id: str
    button_name: str
    view_state: str
    hidden: Dict[str, str]
    summary: str
    created_at: float = field(default_factory=time.time)


@dataclass
class LoginResult:
    status: str   # connected | already_connected | needs_confirmation | other_device | invalid_credentials |
    message: str  # captcha_required | ssl_error | unreachable | error
    attempts: int = 0
    kicked: bool = False
    status_info: Optional[Status] = None
    pending: Optional[Pending] = None
    summary: str = ""


# ---------------------------------------------------------------------------------------------- ayristirma
LABELS_SESSION = ("session time", "oturum süresi", "oturum suresi")
LABELS_LOGIN = ("login time", "login zamanı", "login zamani", "giriş zamanı", "giris zamani", "giriş saati")
LABELS_KIND = ("package type", "paket tipi", "kota tipi", "paket adı", "paket adi", "tarife")
LABELS_TOTAL = ("total quota (mb)", "total quota (gb)", "total quota", "toplam kota (mb)", "toplam kota (gb)", "toplam kota")
LABELS_REMAIN = ("total remaining quota (mb)", "total remaining quota (gb)", "total remaining quota", "remaining quota (mb)",
                 "remaining quota (gb)", "remaining quota", "toplam kalan kota (mb)", "toplam kalan kota (gb)",
                 "toplam kalan kota", "kalan kota (mb)", "kalan kota (gb)", "kalan kota")
LABELS_START = ("start date", "başlangıç tarihi", "baslangic tarihi")
LABELS_END = ("expiration date", "end date", "sona erme tarihi", "son erme tarihi", "bitiş tarihi", "bitis tarihi")
LABELS_LEFT = ("remaining quota time", "remaining time", "kalan kota zamanı", "kalan kota zamani", "kalan süre", "kalan sure")


def parse_index_page(text: str) -> Status:
    """Giris yapilmis index.html'den kota ve oturum bilgisini cikarir. Giris sayfasiysa authenticated=False."""
    if not text or page_has_login_form(text):
        return Status(True, False)
    page = Page(text)
    if "mainPanel:kota" not in page.ids and "servisUpdateForm" not in page.ids:
        return Status(True, False)
    owner = next((t for c, t in page.spans if "myinfo" in c and "myinfosmall" not in c and "myinfoDuyuru" not in c
                  and t and not t.lower().startswith(("welcome", "hoş"))), "")
    version = next((t for c, t in page.spans if "myinfosmall" in c and re.match(r"^\d+\.\d+\.\d+", t)), "")
    session_text = login_time = ""
    packages: List[QuotaPackage] = []
    cur: Optional[Dict[str, Any]] = None

    def flush():
        nonlocal cur
        if cur and cur.get("total") is not None and cur.get("remaining") is not None:
            secs = parse_duration_seconds(cur.get("left", ""))
            packages.append(QuotaPackage(cur.get("kind", "Genel"), cur["total"], cur["remaining"], cur.get("start", ""),
                                         cur.get("end", ""), cur.get("left", ""), secs / 86400.0 if secs else None))
        cur = None

    for i, cell in enumerate(page.cells):
        label, val = norm_label(cell), (page.cells[i + 1] if i + 1 < len(page.cells) else "")
        if label in LABELS_SESSION:
            session_text = val
        elif label in LABELS_LOGIN:
            login_time = val
        elif label in LABELS_KIND:
            flush()
            cur = {"kind": val or "Genel"}
        elif label in LABELS_TOTAL or label in LABELS_REMAIN:
            cur = cur if cur is not None else {"kind": "Genel"}
            n = parse_number(val)
            if n is not None:
                cur["total" if label in LABELS_TOTAL else "remaining"] = n
        elif cur is not None:
            if label in LABELS_START:
                cur["start"] = val
            elif label in LABELS_END:
                cur["end"] = val
            elif label in LABELS_LEFT:
                cur["left"] = val
    flush()
    return Status(True, True, owner, session_text, parse_duration_seconds(session_text), login_time, version, packages)


def _resolve(base: str, path: str) -> str:
    return urljoin(base + "/", stdhtml.unescape(path or "/"))


def parse_max_device(text: str, session: Any, referer: str, base: str = BASE_URL) -> Optional[Pending]:
    """'Maksimum cihaz hakki dolu' sayfasindaki Sonlandir formunu bulur."""
    page = Page(text)
    target, btn = None, None
    for f in page.forms:
        if "locale" in f["action"].lower() or "locale" in f["id"].lower():
            continue
        for b in f["buttons"]:
            if any(k in b["text"].lower() for k in KICK_LABELS):
                target, btn = f, b
                break
        if target:
            break
    if target is None:
        for f in page.forms:
            if "maksimumcihaz" in f["action"].lower() or "maxdevice" in f["action"].lower():
                target, btn = f, (f["buttons"][0] if f["buttons"] else None)
                break
    if target is None:
        return None
    action = _resolve(base, target["action"] or "/maksimumCihazHakkiDolu.html")
    if not same_host(action, base):
        return None
    source = (btn or {}).get("id", "")
    if not source and btn:
        m = PF_SOURCE_RE.search(btn.get("onclick", ""))
        source = m.group(1) if m else ""
    if not source:
        m = PF_SOURCE_RE.search(target["html"])
        source = m.group(1) if m else ""
    if not source:
        return None
    summary = [r for r in page.rows if r and len(r) < 160 and any(k in r.lower() for k in ("ip", "mac", "cihaz", "device", "oturum", "giriş", "202", ":"))
               and not any(k in r.lower() for k in ("sonlandır", "sonlandir", "end session"))]
    return Pending(session, action, referer, target["name"] or target["id"], source, (btn or {}).get("name") or source,
                   page.view_state or target["hidden"].get("javax.faces.ViewState", ""), dict(target["hidden"]),
                   " • ".join(summary[:3]) or "Hesabınızda şu anda başka bir cihazda aktif oturum bulunuyor.")


def find_end_session(text: str, base: str = BASE_URL) -> Optional[Tuple[str, str, str, str]]:
    """(adres, form adi, kaynak id, ViewState): index.html'deki 'Oturumu Sonlandir' dugmesi."""
    page = Page(text)
    if not page.view_state:
        return None
    form = next((f for f in page.forms if f["id"] == "servisUpdateForm" or f["name"] == "servisUpdateForm"), None)
    if not form:
        return None
    action = _resolve(base, form["action"] or "/index.html")
    if not same_host(action, base):
        return None
    source = next((b["id"] for b in form["buttons"] if any(k in b["text"].lower() for k in END_SESSION_LABELS)), "")
    source = source or next((b["id"] for b in form["buttons"] if b["id"] == "servisUpdateForm:j_idt127"), "")
    return (action, form["name"] or form["id"] or "servisUpdateForm", source, page.view_state) if source else None


def kick_payload(p: Pending) -> Dict[str, str]:
    data = {"javax.faces.partial.ajax": "true", "javax.faces.partial.execute": "@all", "javax.faces.partial.render": "@all",
            "javax.faces.source": p.source_id, p.button_name: p.button_name}
    for k, v in p.hidden.items():
        data.setdefault(k, v)
    if p.view_state:
        data["javax.faces.ViewState"] = p.view_state
    if p.form_name:
        data.setdefault(p.form_name, p.form_name)
    return data


# ---------------------------------------------------------------------------------------------- istemci
AJAX_HEADERS = {"Content-Type": "application/x-www-form-urlencoded", "Faces-Request": "partial/ajax",
                "X-Requested-With": "XMLHttpRequest", "Accept": "application/xml, text/xml, */*; q=0.01"}


class GsbClient:
    def __init__(self, log: Any = None, base_url: str = BASE_URL, ssl_context: Any = None):
        self.base = base_url.rstrip("/")
        self.log = log
        self._ssl = ssl_context if ssl_context is not None else ssl.create_default_context()  # Windows sertifika deposu
        self.pending: Optional[Pending] = None

    def _note(self, level: str, msg: str) -> None:
        if self.log:
            getattr(self.log, level)(msg)

    def _new_session(self) -> aiohttp.ClientSession:
        return aiohttp.ClientSession(
            cookie_jar=aiohttp.CookieJar(unsafe=self.base.startswith("http://")),
            connector=aiohttp.TCPConnector(ssl=self._ssl),
            headers={"User-Agent": USER_AGENT, "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.7,en;q=0.5",
                     "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})

    async def _req(self, s: aiohttp.ClientSession, method: str, url: str, timeout=(4.0, 8.0), **kw) -> Tuple[int, Dict[str, str], str, str]:
        if not same_host(url, self.base):
            raise ValueError("Güvenlik engeli: izin verilmeyen hedef adres.")
        t = aiohttp.ClientTimeout(sock_connect=timeout[0], sock_read=timeout[1], total=sum(timeout) + 4)
        async with s.request(method, url, timeout=t, **kw) as r:
            return r.status, dict(r.headers), await r.text(errors="replace"), str(r.url)

    @staticmethod
    def _is_ssl_error(e: BaseException) -> bool:
        return isinstance(e, (aiohttp.ClientSSLError, aiohttp.ClientConnectorCertificateError, ssl.SSLError))

    async def fetch_status(self, timeout: float = 6.0) -> Status:
        """Portali sorgular (durum degistirmez). Giris yapilmamissa authenticated=False doner."""
        async with self._new_session() as s:
            try:
                code, _, text, final = await self._req(s, "GET", self.base + "/", timeout=(timeout / 2, timeout))
                if not same_host(final, self.base):
                    return Status(False, False, error="Portal farklı bir adrese yönlendirdi.")
                if code >= 400:
                    return Status(True, False, error=f"HTTP {code}")
                return parse_index_page(text)
            except (aiohttp.ClientError, ssl.SSLError) as e:
                if self._is_ssl_error(e):
                    return Status(False, False, error="GSB portalının SSL sertifikası doğrulanamadı (sahte ağ ya da cihaz saati hatası olabilir).")
                return Status(False, False, error=f"GSB portalına erişilemiyor ({e.__class__.__name__}). GSB Wi-Fi'ye bağlı mısın?")
            except asyncio.TimeoutError:
                return Status(False, False, error="GSB portalı zaman aşımına uğradı.")

    async def login(self, tc: str, password: str, policy: str = "ask", max_retries: int = 5,
                    progress: Optional[Callable[[str], None]] = None) -> LoginResult:
        """Giris. policy: ask (onay iste) | auto (diger cihazi otomatik cikar) | never (dokunma)."""
        tc, password = (tc or "").strip(), (password or "").strip()
        if not tc or not password:
            return LoginResult("invalid_credentials", "T.C. kimlik numarası veya şifre girilmemiş.")
        say = progress or (lambda m: None)
        kick_cycles = 0
        kicked = False
        for attempt in range(1, max(1, max_retries) + 1):
            tmo = (min(2.5 + 0.5 * max(0, attempt - 2), 4.5), min(4.0 + max(0, attempt - 2), 8.0))
            s = self._new_session()
            keep = False
            try:
                say(f"Portal kapısı açılıyor (deneme {attempt}/{max_retries})…")
                _, _, page, _ = await self._req(s, "GET", self.base + "/login.html", timeout=tmo)
                if not page_has_login_form(page):
                    st = parse_index_page(page)
                    if st.authenticated:
                        return LoginResult("already_connected", "GSB Wi-Fi oturumun zaten açık.", attempt, status_info=st)
                if page_has_captcha(page):
                    return LoginResult("captcha_required", "Portal güvenlik doğrulaması (CAPTCHA) istedi. Lütfen tarayıcıdan tamamla.", attempt)
                form = {"j_username": tc, "j_password": password, "submit": "Giriş"}
                vs = extract_view_state(page)
                if vs:
                    form["javax.faces.ViewState"] = vs
                say("Kimlik doğrulanıyor…")
                code, headers, body, final = await self._req(
                    s, "POST", self.base + "/j_spring_security_check", timeout=tmo, data=form, allow_redirects=False,
                    headers={"Referer": self.base + "/login.html", "Origin": self.base})
                loc = _resolve(self.base, headers.get("Location", "")) if headers.get("Location") else ""
                if loc and not same_host(loc, self.base):
                    return LoginResult("error", "Portal beklenmeyen bir dış adrese yönlendirdi; güvenlik nedeniyle durduruldu.", attempt)
                if 300 <= code < 400 and loc:
                    if any(m in loc.lower() for m in ("error", "fail", "hata", "denied")):
                        return LoginResult("invalid_credentials", "T.C. kimlik numarası veya şifre hatalı.", attempt)
                    _, _, body, final = await self._req(s, "GET", loc, timeout=(4.0, 6.0))
                if page_has_captcha(body):
                    return LoginResult("captcha_required", "Portal doğrulama (CAPTCHA) istedi. Tarayıcıdan giriş yap.", attempt)
                if looks_like_max_device(body, loc or final):
                    pend = parse_max_device(body, s, loc or final, self.base)
                    summary = pend.summary if pend else "Başka bir cihazda aktif oturum var."
                    if policy == "never":
                        return LoginResult("other_device", "Hesabında başka bir cihaz bağlı; ayar gereği oturumu sonlandırılmadı.", attempt, summary=summary)
                    if policy == "ask":
                        if pend is None:
                            return LoginResult("other_device", "Başka bir cihaz bağlı ama sonlandırma formu sayfada bulunamadı.", attempt, summary=summary)
                        keep = True
                        return LoginResult("needs_confirmation", "Başka bir cihaz bağlı. Sonlandırmak için onayın bekleniyor.", attempt, pending=pend, summary=summary)
                    if pend is None or kick_cycles >= 2:
                        return LoginResult("other_device", "Diğer cihazın oturumu otomatik sonlandırılamadı.", attempt, summary=summary)
                    kick_cycles += 1
                    say("Başka cihazdaki oturum sonlandırılıyor…")
                    ok, msg = await self.execute_kick(pend)
                    if not ok:
                        return LoginResult("error", msg, attempt)
                    kicked = True
                    await asyncio.sleep(1.5)
                    continue
                if any(m in body.lower() for m in INVALID_CRED_MARKERS):
                    return LoginResult("invalid_credentials", "T.C. kimlik numarası veya şifre hatalı.", attempt)
                st = parse_index_page(body)
                if not st.authenticated:
                    _, _, verify, _ = await self._req(s, "GET", self.base + "/index.html", timeout=(4.0, 6.0))
                    st = parse_index_page(verify)
                if st.authenticated:
                    return LoginResult("connected", "Diğer cihaz çıkarıldı ve GSB Wi-Fi bağlantısı kuruldu!" if kicked
                                       else "GSB Wi-Fi bağlantısı kuruldu!", attempt, kicked, st)
            except (aiohttp.ClientError, ssl.SSLError) as e:
                if self._is_ssl_error(e):
                    self._note("error", "SSL sertifikası doğrulanamadı: giriş durduruldu, şifre gönderilmedi.")
                    return LoginResult("ssl_error", "Portalın SSL sertifikası doğrulanamadı (sahte Wi-Fi ağı ya da cihaz saati hatası olabilir). Şifren gönderilmedi.", attempt)
                self._note("warning", f"Deneme {attempt}: ağ hatası ({e.__class__.__name__})")
            except asyncio.TimeoutError:
                self._note("warning", f"Deneme {attempt}: portal yanıt vermedi (yoğun olabilir)")
            finally:
                if not keep:
                    await s.close()
            if attempt < max_retries:
                await asyncio.sleep(min(0.35 * (1.35 ** (attempt - 1)), 2.4) + random.uniform(0.05, 0.28))
        return LoginResult("unreachable", f"{max_retries} denemede portaldan giriş onayı alınamadı.", max_retries)

    async def execute_kick(self, p: Pending, timeout: float = 12.0) -> Tuple[bool, str]:
        try:
            code, _, body, _ = await self._req(p.session, "POST", p.action_url, timeout=(5.0, timeout), data=kick_payload(p),
                                               allow_redirects=False, headers={**AJAX_HEADERS, "Referer": p.referer, "Origin": self.base})
            m = REDIRECT_XML_RE.search(body)
            if m:
                red = _resolve(self.base, m.group(1))
                if same_host(red, self.base):
                    try:
                        await self._req(p.session, "GET", red, timeout=(5.0, timeout))
                    except (aiohttp.ClientError, asyncio.TimeoutError):
                        pass
                return True, "Diğer cihazın oturumu sonlandırıldı."
            if code < 400 and "<error" not in body.lower():
                return True, "Diğer cihazın oturumu sonlandırıldı."
            return False, f"Oturum sonlandırma portal tarafından reddedildi (HTTP {code})."
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            return False, f"Oturum sonlandırma ağ hatası ({e.__class__.__name__})."

    async def discard_pending(self) -> None:
        p, self.pending = self.pending, None
        if p is not None:
            try:
                await p.session.close()
            except Exception:
                pass

    async def confirm_kick(self, tc: str, password: str, p: Pending, progress: Optional[Callable[[str], None]] = None) -> LoginResult:
        """Onaylanan 'diger cihazi cikar': onay penceresi eskidiyse (ViewState gecersiz) taze oturumla yeniden dener."""
        stale = time.time() - p.created_at > 90
        ok = False
        if not stale:
            ok, _ = await self.execute_kick(p)
        try:
            await p.session.close()
        except Exception:
            pass
        if ok:
            await asyncio.sleep(1.4)
        res = await self.login(tc, password, "auto", 4, progress)
        if res.status in ("connected", "already_connected"):
            res.kicked, res.message = True, "Diğer cihaz çıkarıldı ve GSB Wi-Fi bağlantısı kuruldu!"
        return res

    async def end_session(self, timeout: float = 8.0) -> Tuple[bool, str]:
        async with self._new_session() as s:
            try:
                _, _, page, _ = await self._req(s, "GET", self.base + "/index.html", timeout=(4.0, timeout))
                if page_has_login_form(page):
                    return True, "Aktif bir GSB oturumu zaten yok."
                params = find_end_session(page, self.base)
                if not params:
                    return False, "Oturum sonlandırma formu sayfada bulunamadı."
                action, form_name, source, vs = params
                data = {"javax.faces.partial.ajax": "true", "javax.faces.source": source, "javax.faces.partial.execute": "@all",
                        "javax.faces.ViewState": vs, form_name: form_name, source: source}
                code, _, body, _ = await self._req(s, "POST", action, timeout=(4.0, timeout), data=data, allow_redirects=False,
                                                   headers={**AJAX_HEADERS, "Referer": self.base + "/index.html", "Origin": self.base})
                low = body.lower()
                if 300 <= code < 400 or (code == 200 and "<partial-response" in low and "<error" not in low):
                    return True, "Oturum sonlandırıldı."
                return False, f"Oturum sonlandırma beklenmeyen yanıt döndürdü (HTTP {code})."
            except (aiohttp.ClientError, asyncio.TimeoutError, ssl.SSLError) as e:
                return False, f"Oturum sonlandırma hatası ({e.__class__.__name__})."
