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
import time
import traceback
from logging.handlers import RotatingFileHandler
from typing import Any, Dict, List, Optional

from aiohttp import web

from almscore import AlmsClient, Engine
from almscore.client import AlmsError
from almscore.timeutil import TR_OFFSET

from . import resources
from .secure_storage import SecureStorage

log = logging.getLogger("almscore.app")
UI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
APP_VERSION = "0.3.0"


def setup_logging(log_dir: str) -> None:
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    fmt.converter = lambda t: time.gmtime(t + TR_OFFSET)
    fh = RotatingFileHandler(os.path.join(log_dir, "app.log"), maxBytes=5 * 1024 * 1024, backupCount=5,
                             encoding="utf-8")
    fh.setFormatter(fmt)
    fh.setLevel(logging.DEBUG)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    sh.setLevel(logging.INFO)
    lg = logging.getLogger("almscore")
    lg.setLevel(logging.DEBUG)
    lg.handlers = [fh, sh]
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
        st["settings"]["showWindows"] = self.show_windows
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

    async def settings(self, request: web.Request):
        body = await request.json()
        note = None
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
        all_settings = {**self.storage.load_settings(), "showWindows": self.show_windows}
        self.storage.save_settings({k: v for k, v in all_settings.items() if k != "maxSlots"})
        return web.json_response({"ok": True, "settings": {**settings, "showWindows": self.show_windows},
                                  "note": note})

    async def logs(self, request: web.Request):
        lines = max(10, min(int(request.query.get("lines", "300")), 3000))
        level = request.query.get("level", "info")
        rows = tail(os.path.join(self.storage.log_dir(), "app.log"), lines * (4 if level != "all" else 1))
        if level == "info":
            rows = [r for r in rows if " DEBUG " not in r[:30]]
        elif level == "error":
            rows = [r for r in rows if " WARNING " in r[:30] or " ERROR " in r[:30]]
        return web.json_response({"ok": True, "lines": rows[-lines:]})
