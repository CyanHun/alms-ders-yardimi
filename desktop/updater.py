"""Guncelleyici: yeni surumu denetler, indirir, SHA-256 ile dogrular ve kurulum dosyasini calistirir.

Kaynak:
- Varsayilan: GitHub surumleri (etiket 'masaustu-vX.Y.Z', varlik '...Kurulum-X.Y.Z.exe').
  GitHub, varliklarin SHA-256'sini 'digest' alaninda verir. Depo ozelse disaridan erisilemez.
- Ya da bir manifest adresi (or. kendi sunucun): {"version": "0.6.1", "url": "https://...exe",
  "sha256": "...", "notes": "..."}
Parmak izi bilinmeyen ya da tutmayan dosya ASLA calistirilmaz.
"""
import asyncio
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import time
from typing import Any, Dict, Optional, Tuple

import aiohttp

log = logging.getLogger("almscore.update")

GITHUB_REPO = "CyanHun/alms-ders-yardimi"
TAG_RE = re.compile(r"^masaustu-v(\d+(?:\.\d+)*)$")
SETUP_RE = re.compile(r"Kurulum-(\d+(?:\.\d+)*)\.exe$", re.I)
CHECK_EVERY_S = 30 * 60


def parse_version(v: str) -> Tuple[int, ...]:
    try:
        return tuple(int(x) for x in str(v).strip().lstrip("v").split("."))
    except ValueError:
        return (0,)


def newer(a: str, b: str) -> bool:
    """a, b'den yeni mi?"""
    pa, pb = parse_version(a), parse_version(b)
    n = max(len(pa), len(pb))
    return pa + (0,) * (n - len(pa)) > pb + (0,) * (n - len(pb))


def pick_github_release(releases: Any, current: str, include_prerelease: bool = True) -> Optional[Dict[str, Any]]:
    """GitHub surum listesinden kurulabilecek en yeni surum (mevcut surumden yeni degilse None)."""
    best = None
    for r in releases or []:
        if r.get("draft") or (r.get("prerelease") and not include_prerelease):
            continue
        m = TAG_RE.match(r.get("tag_name") or "")
        if not m:
            continue
        ver = m.group(1)
        asset = next((a for a in r.get("assets") or [] if (match := SETUP_RE.search(a.get("name") or "")) and match.group(1) == ver), None)
        if not asset:
            continue
        digest = asset.get("digest") or ""
        sha = digest.split(":", 1)[1] if digest.startswith("sha256:") else None
        cand = {"version": ver, "url": asset.get("browser_download_url"), "sha256": sha,
                "name": asset.get("name"), "size": asset.get("size") or 0, "notes": r.get("body") or "",
                "page": r.get("html_url")}
        if best is None or newer(ver, best["version"]):
            best = cand
    return best if best and newer(best["version"], current) else None


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


class Updater:
    def __init__(self, current: str, folder: str, settings):
        self.current = current
        self.folder = os.path.join(folder, "updates")
        self.settings = settings  # () -> {"updateMode": "otomatik"|"bildir"|"kapali", "updateUrl": str}
        self.state: Dict[str, Any] = {"status": "idle", "latest": None, "error": None, "progress": 0,
                                      "checkedAt": 0, "notes": "", "page": None}
        self.ready_path: Optional[str] = None
        self._lock = asyncio.Lock()

    def public(self) -> Dict[str, Any]:
        return {**self.state, "current": self.current, "mode": self.settings().get("updateMode", "otomatik")}

    def rejected(self, version):
        try:
            with open(os.path.join(self.folder, "rejected.txt"), encoding="utf8") as f:
                return f.read().strip() == version
        except OSError:
            return False

    async def check(self) -> Optional[Dict[str, Any]]:
        async with self._lock:
            self.state.update(status="checking", error=None)
            try:
                info = await self._fetch_latest()
            except Exception as e:
                self.state.update(status="error", error=str(e)[:200], checkedAt=time.time())
                log.warning(f"Guncelleme denetlenemedi: {e}")
                return None
            self.state["checkedAt"] = time.time()
            if info and self.rejected(info["version"]):
                self.state.update(status="error", error="Kurulum geri alındı. Yeni sürüm bekleniyor.")
                return None
            if not info:
                self.state.update(status="uptodate", latest=self.current)
                log.info(f"Guncelleme yok (surum {self.current})")
                return None
            self.state.update(status="available", latest=info["version"], notes=info.get("notes", "")[:2000],
                              page=info.get("page"))
            self._info = info
            log.info(f"Yeni surum var: {info['version']} (simdiki {self.current})")
            return info

    async def _fetch_latest(self) -> Optional[Dict[str, Any]]:
        url = (self.settings().get("updateUrl") or "").strip()
        timeout = aiohttp.ClientTimeout(total=30)
        headers = {"User-Agent": "ALMS-Ders-Izleme-Guncelleyici", "Accept": "application/vnd.github+json"}
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as http:
            if url:
                async with http.get(url) as r:
                    if r.status != 200:
                        raise RuntimeError(f"Güncelleme adresi yanıt vermedi (HTTP {r.status})")
                    m = json.loads(await r.text())
                if not m.get("version") or not m.get("url"):
                    raise RuntimeError("Güncelleme bilgisi eksik (version/url).")
                return m if newer(m["version"], self.current) else None
            api = f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=20"
            async with http.get(api) as r:
                if r.status == 404:
                    raise RuntimeError("Güncelleme kaynağına ulaşılamadı (GitHub deposu özel olabilir).")
                if r.status != 200:
                    raise RuntimeError(f"GitHub yanıt vermedi (HTTP {r.status})")
                releases = await r.json()
        return pick_github_release(releases, self.current, include_prerelease=False)

    async def download(self) -> Optional[str]:
        async with self._lock:
            info = getattr(self, "_info", None)
            if info and self.ready_path and getattr(self, "_downloaded", None) == info and os.path.isfile(self.ready_path):
                return self.ready_path
            path = await self._download()
            if path:
                self._downloaded = info
            return path

    async def _download(self) -> Optional[str]:
        info = getattr(self, "_info", None)
        if not info:
            return None
        if not info.get("sha256"):
            self.state.update(status="error", error="Güncellemenin parmak izi (SHA-256) yok; güvenlik için kurulmadı.")
            return None
        os.makedirs(self.folder, exist_ok=True)
        name = os.path.basename(info.get("name") or f"Kurulum-{info['version']}.exe")
        dest = os.path.join(self.folder, name)
        part = dest + ".part"
        self.state.update(status="downloading", progress=0)
        try:
            timeout = aiohttp.ClientTimeout(total=None, sock_read=120)
            async with aiohttp.ClientSession(timeout=timeout, headers={"User-Agent": "ALMS-Ders-Izleme"}) as http:
                async with http.get(info["url"]) as r:
                    if r.status != 200:
                        raise RuntimeError(f"İndirilemedi (HTTP {r.status})")
                    total = int(r.headers.get("Content-Length") or info.get("size") or 0)
                    done = 0
                    with open(part, "wb") as f:
                        async for block in r.content.iter_chunked(256 * 1024):
                            f.write(block)
                            done += len(block)
                            if total:
                                self.state["progress"] = round(100 * done / total)
            got = await asyncio.get_running_loop().run_in_executor(None, sha256_file, part)
            if got.lower() != info["sha256"].lower():
                os.remove(part)
                raise RuntimeError("İndirilen dosyanın parmak izi tutmuyor; silindi, kurulmadı.")
            os.replace(part, dest)
            with open(dest + ".json", "w", encoding="utf-8") as f:
                json.dump({"version": info["version"], "sha256": got}, f)
        except Exception as e:
            try:
                os.remove(part)
            except OSError:
                pass
            self.state.update(status="error", error=str(e)[:200])
            log.warning(f"Guncelleme indirilemedi: {e}")
            return None
        self.ready_path = dest
        self.state.update(status="ready", progress=100)
        log.info(f"Guncelleme hazir ve dogrulandi: {info['version']}")
        return dest

    def pending_ready(self) -> Optional[str]:
        """Daha once indirilip dogrulanmis, simdikinden yeni bir kurulum dosyasi varsa yolu."""
        if not os.path.isdir(self.folder):
            return None
        for f in os.listdir(self.folder):
            if not f.lower().endswith(".exe"):
                continue
            p = os.path.join(self.folder, f)
            try:
                meta = json.load(open(p + ".json", encoding="utf-8"))
            except Exception:
                continue
            if not self.rejected(meta.get("version")) and newer(meta.get("version", "0"), self.current) and sha256_file(p) == meta.get("sha256"):
                return p
        return None

    def launch_installer(self, path: str) -> None:
        """Kurulumu sessiz guncelleme kipinde baslatir; kurulum uygulamanin kapanmasini bekler, sonra acar."""
        if sys.platform != "win32":  # pragma: no cover
            raise RuntimeError("Güncelleme sadece Windows'ta kurulabilir.")
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        args = [path, "/sessiz", "/guncelle", "/baslat", f"/bekle={os.getenv('CYAN_WORKER') or os.getpid()}"]
        if getattr(sys, "frozen", False):  # nereye kuruluysa oraya guncelle
            args.append(f"/hedef={os.path.dirname(sys.executable)}")
        env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
        env.pop("CYAN_WORKER", None)
        env.pop("CYAN_SAFE_MODE", None)
        subprocess.Popen(args, creationflags=flags, close_fds=True, env=env)
        self.state["status"] = "installing"
        log.info(f"Guncelleme kuruluyor: {os.path.basename(path)}")

    def cleanup_old(self) -> None:
        """Simdiki surume esit/eski kurulum dosyalarini siler."""
        if not os.path.isdir(self.folder):
            return
        for f in os.listdir(self.folder):
            p = os.path.join(self.folder, f)
            if f.endswith(".json"):
                continue
            try:
                meta = json.load(open(p + ".json", encoding="utf-8"))
                if not newer(meta.get("version", "0"), self.current):
                    os.remove(p)
                    os.remove(p + ".json")
            except Exception:
                pass
