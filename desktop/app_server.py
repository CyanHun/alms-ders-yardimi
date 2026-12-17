"""Masaustu uygulamasinin yerel API sunucusu (arayuz ile motor arasindaki kopru).

Guvenlik:
- Sadece 127.0.0.1 dinlenir (agdaki baska cihazlar erisemez).
- Her acilista rastgele bir anahtar uretilir; /api/* sadece 'X-App-Token' basligiyla calisir.
  Anahtar arayuze URL'nin # kismiyla verilir (sunucuya/loglara gitmez). Bilgisayardaki baska bir web sitesi
  ya da program anahtari bilmeden API'yi kullanamaz.
- Host basligi kontrol edilir (DNS rebinding'e karsi).
"""
import asyncio
import hmac
import logging
import os
import re
import secrets
import sys
import time
import traceback
from logging.handlers import RotatingFileHandler
from typing import Any, Dict, List, Optional

from aiohttp import web

from almscore import AlmsClient, Engine
from almscore.client import AlmsError
from almscore.timeutil import TR_OFFSET

from almscore.materials import build_materials, week_map

from . import resources
from .downloader import DownloadManager, default_download_dir, open_in_explorer, windows_downloads_dir
from .secure_storage import SecureStorage

log = logging.getLogger("almscore.app")
UI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
APP_VERSION = "0.5.0"


def setup_logging(log_dir: str) -> None:
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    fmt.converter = lambda t: time.gmtime(t + TR_OFFSET)
    fh = RotatingFileHandler(os.path.join(log_dir, "app.log"), maxBytes=5 * 1024 * 1024, backupCount=5,
                             encoding="utf-8")
    fh.setFormatter(fmt)
    fh.setLevel(logging.DEBUG)
    handlers = [fh]
    if sys.stderr is not None:  # paketlenmis (konsolsuz) uygulamada stderr yok
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        sh.setLevel(logging.INFO)
        handlers.append(sh)
    lg = logging.getLogger("almscore")
    lg.setLevel(logging.DEBUG)
    lg.handlers = handlers
    lg.propagate = False


def tail(path: str, lines: int) -> List[str]:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            data = b""
            while size > 0 and data.count(b"\n") <= lines:
                step = min(65536, size)
                size -= step
                f.seek(size)
                data = f.read(step) + data
        return data.decode("utf-8", "replace").splitlines()[-lines:]
    except FileNotFoundError:
        return []


class AppServer:
    def __init__(self, engine: Engine, storage: SecureStorage, demo: bool = False):
        self.engine = engine
        self.storage = storage
        self.demo = demo
        self.token = secrets.token_urlsafe(32)
        self.port: Optional[int] = None
        self.runner: Optional[web.AppRunner] = None
        st = storage.load_settings()
        self.show_windows = bool(st.get("showWindows", False))
        self.download_dir = st.get("downloadDir") or default_download_dir()
        self.split_weeks = bool(st.get("splitWeeks", True))
        self.include_assignments = bool(st.get("includeAssignments", False))
        self.downloads = DownloadManager(engine.client, lambda: {"downloadDir": self.download_dir,
                                                                 "splitWeeks": self.split_weeks})
        self._materials: Dict[str, Dict[str, Any]] = {}  # classId -> {"ts", "items"}
        self.folder_picker = None  # pencere modunda app.py ayarlar: () -> Optional[str]
        if hasattr(engine.player, "headless"):
            engine.player.headless = not self.show_windows

    # ------------------------------------------------------------------ sunucu
    def make_app(self) -> web.Application:
        app = web.Application(middlewares=[self._guard])
        r = app.router
        r.add_get("/", self.index)
        r.add_static("/ui/", UI_DIR)
        r.add_get("/api/state", self.state)
        r.add_post("/api/login", self.login)
        r.add_post("/api/logout", self.logout)
        r.add_post("/api/open", self.open)
        r.add_post("/api/close", self.close)
        r.add_post("/api/fill", self.fill)
        r.add_post("/api/sync", self.sync)
        r.add_post("/api/refresh", self.refresh)
        r.add_post("/api/settings", self.settings)
        r.add_get("/api/logs", self.logs)
        r.add_get("/api/materials", self.materials)
        r.add_post("/api/download", self.download)
        r.add_get("/api/downloads", self.downloads_state)
        r.add_post("/api/downloads/clear", self.downloads_clear)
        r.add_post("/api/open-folder", self.open_folder)
        r.add_post("/api/pick-folder", self.pick_folder)
        return app

    async def start(self, port: int = 0) -> str:
        self.runner = web.AppRunner(self.make_app(), access_log=None)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", port)
        await site.start()
        self.port = site._server.sockets[0].getsockname()[1]
        log.info(f"Uygulama sunucusu: 127.0.0.1:{self.port}{' (DEMO)' if self.demo else ''}")
        return self.url

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/#t={self.token}"

    async def stop(self) -> None:
        await self.downloads.stop()
        if self.runner:
            await self.runner.cleanup()

    @web.middleware
    async def _guard(self, request: web.Request, handler):
        host = request.headers.get("Host", "")
        if self.port and host not in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
            return web.Response(status=403, text="host")
        if request.path.startswith("/api/"):
            tok = request.headers.get("X-App-Token", "")
            if not hmac.compare_digest(tok, self.token):
                return web.json_response({"ok": False, "error": "yetkisiz"}, status=401)
        try:
            return await handler(request)
        except web.HTTPException:
            raise
        except (AlmsError, ValueError) as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        except Exception as e:
            log.error(f"Uygulama API hatasi {request.method} {request.path}: {e}\n{traceback.format_exc()}")
            return web.json_response({"ok": False, "error": str(e)}, status=500)

    # ------------------------------------------------------------------ uclar
    async def index(self, request: web.Request):
        resp = web.FileResponse(os.path.join(UI_DIR, "index.html"))
        resp.headers["Cache-Control"] = "no-store"
        return resp

    async def _slot_details(self) -> Dict[int, Any]:
        slots = self.engine.slots_public()
        state_fn = getattr(self.engine.player, "state", None)
        for s, info in slots.items():
            info["player"] = (await state_fn(s)) if (state_fn and info["active"]) else {}
        return slots

    async def state(self, request: web.Request):
        eng = self.engine
        st = eng.state()
        st["slots"] = await self._slot_details()
        st["settings"].update(self._extra_settings())
        st["app"] = {"version": APP_VERSION, "demo": self.demo, "loggedIn": bool(eng.client.username and
                                                                                    eng.client.password)}
        st["system"] = resources.suggest_for_this_pc(eng.player.max_slots)
        return web.json_response(st)

    async def login(self, request: web.Request):
        body = await request.json()
        username = str(body.get("username") or "").strip()
        password = str(body.get("password") or "")
        if not username or not password:
            raise ValueError("Öğrenci numarası ve şifre gerekli.")
        await self.engine.set_account(username, password)
        # 7/24 mod aciksa dakikalik donguyu beklemeden bolmeleri hemen doldur
        asyncio.create_task(self.engine.auto_fill())
        return web.json_response({"ok": True, "account": self.engine.client.account_public()})

    async def logout(self, request: web.Request):
        for s in list(self.engine.slot_ids):
            await self.engine.close_slot(s)
        self.storage.forget_credentials()
        c = self.engine.client
        c.username = c.password = ""
        c.access_token = None
        c.profile = {}
        self.engine.cached_lessons = []
        self.engine.courses = []
        log.info("Hesaptan cikis yapildi, sifre Windows kasasindan silindi")
        return web.json_response({"ok": True})

    async def open(self, request: web.Request):
        body = await request.json()
        info = await self.engine.open_lesson(int(body["slot"]), str(body["activityId"]))
        return web.json_response({"ok": True, "slot": info})

    async def close(self, request: web.Request):
        body = await request.json()
        slot = int(body.get("slot", 0))
        for s in (self.engine.slot_ids if slot == 0 else [slot]):
            await self.engine.close_slot(s)
        return web.json_response({"ok": True})

    async def fill(self, request: web.Request):
        return web.json_response({"ok": True, **(await self.engine.fill())})

    async def sync(self, request: web.Request):
        return web.json_response({"ok": True, **(await self.engine.sync_progress(only_active=False))})

    async def refresh(self, request: web.Request):
        await self.engine.scan()
        return web.json_response({"ok": True})

    def _extra_settings(self) -> Dict[str, Any]:
        return {"showWindows": self.show_windows, "downloadDir": self.download_dir, "splitWeeks": self.split_weeks,
                "includeAssignments": self.include_assignments,
                "folderPresets": {"app": default_download_dir(), "windows": windows_downloads_dir()},
                "canPickFolder": self.folder_picker is not None}

    async def settings(self, request: web.Request):
        body = await request.json()
        note = None
        if "downloadDir" in body:
            d = str(body.pop("downloadDir") or "").strip()
            if not d or not os.path.isabs(d):
                raise ValueError("İndirme klasörü tam bir yol olmalı (örn. C:\\Users\\...\\Downloads).")
            self.download_dir = os.path.normpath(d)
        if "splitWeeks" in body:
            self.split_weeks = bool(body.pop("splitWeeks"))
        if "includeAssignments" in body:
            self.include_assignments = bool(body.pop("includeAssignments"))
            self._materials.clear()
        if "showWindows" in body:
            self.show_windows = bool(body.pop("showWindows"))
            player = self.engine.player
            if hasattr(player, "headless") and player.headless == self.show_windows:
                player.headless = not self.show_windows
                if any(i["active"] for i in self.engine.slots_public().values()):
                    note = "Pencere ayarı, açık bölmeler kapanıp yeniden açıldığında uygulanacak."
                elif getattr(player, "browser", None):
                    await player.shutdown()  # sonraki derste yeni ayarla acilir
        settings = await self.engine.update_settings(body)
        extra = self._extra_settings()
        keep = {k: extra[k] for k in ("showWindows", "downloadDir", "splitWeeks", "includeAssignments")}
        all_settings = {**self.storage.load_settings(), **keep}
        self.storage.save_settings({k: v for k, v in all_settings.items() if k != "maxSlots"})
        return web.json_response({"ok": True, "settings": {**settings, **extra}, "note": note})

    # ------------------------------------------------------------------ materyaller
    def _course(self, class_id: str) -> Dict[str, str]:
        c = next((c for c in self.engine.courses if c["classId"] == class_id), None)
        if not c:
            raise ValueError("Ders bulunamadı.")
        return c

    async def _course_materials(self, class_id: str, refresh: bool = False) -> List[Dict[str, Any]]:
        cached = self._materials.get(class_id)
        if cached and not refresh and time.time() - cached["ts"] < 600:
            return cached["items"]
        course = self._course(class_id)
        client = self.engine.client
        menu, acts = await asyncio.gather(client.content_menu(course), client.activities(course))
        items = build_materials(course, acts, week_map(menu), self.include_assignments)
        self._materials[class_id] = {"ts": time.time(), "items": items}
        return items

    async def _items_for(self, class_id: str, refresh: bool = False) -> List[Dict[str, Any]]:
        """Bir dersin ya da 'ALL' ise tum derslerin materyalleri (ders sirasinda)."""
        if class_id != "ALL":
            return await self._course_materials(class_id, refresh)
        lists = await asyncio.gather(*(self._course_materials(c["classId"], refresh) for c in self.engine.courses),
                                     return_exceptions=True)
        out: List[Dict[str, Any]] = []
        for c, res in zip(self.engine.courses, lists):
            if isinstance(res, Exception):
                log.warning(f"Materyaller alinamadi: {c['title']}: {res}")
                continue
            out.extend(res)
        return out

    async def materials(self, request: web.Request):
        class_id = request.query.get("classId")
        if not class_id:
            return web.json_response({"ok": True, "courses": [{"title": c["title"], "classId": c["classId"]}
                                                              for c in self.engine.courses]})
        items = await self._items_for(class_id, request.query.get("refresh") == "1")
        st = {j["key"]: j["status"] for j in self.downloads.jobs.values()}
        from .downloader import target_path
        for it in items:
            p = target_path(self.download_dir, it, self.split_weeks)
            it["downloaded"] = os.path.exists(p) and (not it["size"] or os.path.getsize(p) == it["size"])
            it["job"] = st.get(it["key"])
        return web.json_response({"ok": True, "items": [{k: v for k, v in it.items() if k != "filePath"}
                                                        for it in items]})

    async def download(self, request: web.Request):
        body = await request.json()
        keys = set(body.get("keys") or [])
        items = await self._items_for(str(body.get("classId") or ""))
        # "all": true -> secilen kapsamin (ders ya da ALL) tum dosyalari
        chosen = items if body.get("all") else [it for it in items if it["key"] in keys]
        if not chosen:
            raise ValueError("İndirilecek dosya seçilmedi.")
        return web.json_response({"ok": True, "added": self.downloads.enqueue(chosen)})

    async def downloads_state(self, request: web.Request):
        return web.json_response({"ok": True, **self.downloads.public(), "downloadDir": self.download_dir})

    async def downloads_clear(self, request: web.Request):
        self.downloads.clear_finished()
        return web.json_response({"ok": True})

    async def open_folder(self, request: web.Request):
        body = await request.json()
        base = os.path.normcase(os.path.abspath(self.download_dir))
        path = os.path.abspath(str(body.get("path") or self.download_dir))
        # Sadece indirme klasoru ve icindekiler acilabilir
        if os.path.commonpath([base, os.path.normcase(path)]) != base:
            raise ValueError("Sadece indirme klasörü açılabilir.")
        await asyncio.get_running_loop().run_in_executor(None, open_in_explorer, path)
        return web.json_response({"ok": True})

    async def pick_folder(self, request: web.Request):
        if not self.folder_picker:
            raise ValueError("Klasör seçme penceresi sadece uygulama penceresinde kullanılabilir.")
        path = await asyncio.get_running_loop().run_in_executor(None, self.folder_picker, self.download_dir)
        return web.json_response({"ok": True, "path": path})

    async def logs(self, request: web.Request):
        lines = max(10, min(int(request.query.get("lines", "300")), 3000))
        level = request.query.get("level", "info")
        rows = tail(os.path.join(self.storage.log_dir(), "app.log"), lines * (4 if level != "all" else 1))
        if level == "info":
            rows = [r for r in rows if " DEBUG " not in r[:30]]
        elif level == "error":
            rows = [r for r in rows if " WARNING " in r[:30] or " ERROR " in r[:30]]
        return web.json_response({"ok": True, "lines": rows[-lines:]})
