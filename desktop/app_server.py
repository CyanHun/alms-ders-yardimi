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
from pathlib import Path
import io
import zipfile
import json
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

from almscore import Engine
from almscore.client import AlmsError
from almscore.timeutil import TR_OFFSET

from almscore.materials import build_materials, week_map

from . import resources, store, background
from .modules import paket, trust
from .downloader import DownloadManager, default_download_dir, open_in_explorer, windows_downloads_dir
from .secure_storage import SecureStorage
from .updater import CHECK_EVERY_S, Updater, newer, TAG_RE

log = logging.getLogger("almscore.app")
UI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
APP_VERSION = "0.8.14"
# Guncellemeden once acik bolmeler, ALMS'nin sayim blogunu tamamladiginda (kaybolacak sure bu kadar sn'den az) kapatilir
DRAIN_MAX_UNSAVED_S = 30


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


DESKTOP_DEFAULTS = {
    "smartRam": True,
    "notifications": True,
    "closeToTray": True,
    "startLogin": True,
}


class AppServer:
    def __init__(self, engine: Engine, storage: SecureStorage, demo: bool = False):
        self.engine = engine
        self.storage = storage
        self.demo = demo
        self.token = secrets.token_urlsafe(32)
        self.port: Optional[int] = None
        self.runner: Optional[web.AppRunner] = None
        st = storage.load_settings()
        self.notifications = bool(st.get("notifications", DESKTOP_DEFAULTS["notifications"]))
        self.smart_ram = bool(st.get("smartRam", DESKTOP_DEFAULTS["smartRam"]))
        self.can_start = not demo and sys.platform == "win32" and bool(getattr(sys, "frozen", False))
        self.start_login = self.can_start and background.startup()
        self.monitor = background.Monitor(self)
        self.close_to_tray = bool(st.get("closeToTray", DESKTOP_DEFAULTS["closeToTray"]))
        self.show_windows = bool(st.get("showWindows", False))
        self.download_dir = st.get("downloadDir") or default_download_dir()
        self.split_weeks = bool(st.get("splitWeeks", True))
        self.include_assignments = bool(st.get("includeAssignments", True))
        self.downloads = DownloadManager(engine.client, lambda: {"downloadDir": self.download_dir,
                                                                 "splitWeeks": self.split_weeks})
        self._materials: Dict[str, Dict[str, Any]] = {}  # classId -> {"ts", "items"}
        self.folder_picker = None  # pencere modunda app.py ayarlar: () -> Optional[str]
        self.update_mode = st.get("updateMode", "otomatik")  # otomatik | bildir | kapali
        self.theme = st.get("theme", "galaksi")
        self.update_url = st.get("updateUrl", "")
        self.disabled_modules = set(st.get("disabledModules") or [])
        self.removed_modules: set = set()
        self._pending_modules: Dict[str, Dict[str, Any]] = {}  # inceleme sonrasi kurulmayi bekleyen paketler
        self.updater = Updater(APP_VERSION, storage.folder,
                               lambda: {"updateMode": self.update_mode, "updateUrl": self.update_url})
        self.nav_order = st.get("navOrder", [])
        try:
            self.nav_groups = self._check_nav_groups(st.get("navGroups") or [])
        except ValueError:
            self.nav_groups = []
        self.restart_requested = False
        self.request_quit = None  # app.py ayarlar: uygulamayi kapatir (guncelleme kurulurken)
        self.draining = False     # guncelleme icin bolmeler bosaltiliyor
        self._bg: List[asyncio.Task] = []
        if hasattr(engine.player, "headless"):
            engine.player.headless = not self.show_windows

    def make_app(self) -> web.Application:
        app = web.Application(middlewares=[self._guard], client_max_size=paket.MAX_ZIP + 1024 * 1024)
        r = app.router
        r.add_get("/", self.index)
        r.add_static("/ui/", UI_DIR)
        r.add_get("/api/state", self.state)
        r.add_post("/api/login", self.login)
        r.add_post("/api/logout", self.logout)
        r.add_post("/api/accounts/switch", self.account_switch)
        r.add_post("/api/accounts/remove", self.account_remove)
        r.add_post("/api/open", self.open)
        r.add_post("/api/close", self.close)
        r.add_post("/api/fill", self.fill)
        r.add_post("/api/sync", self.sync)
        r.add_post("/api/refresh", self.refresh)
        r.add_post("/api/settings", self.settings)
        r.add_post("/api/windows/apply", self.windows_apply)
        r.add_get("/api/logs", self.logs)
        r.add_get("/api/materials", self.materials)
        r.add_post("/api/download", self.download)
        r.add_get("/api/downloads", self.downloads_state)
        r.add_post("/api/downloads/clear", self.downloads_clear)
        r.add_post("/api/open-folder", self.open_folder)
        r.add_post("/api/pick-folder", self.pick_folder)
        r.add_get("/api/update", self.update_state)
        r.add_post("/api/update/check", self.update_check)
        r.add_post("/api/update/install", self.update_install)
        r.add_get("/api/releases", self.release_list)
        r.add_post("/api/store/inspect", self.store_inspect)
        r.add_post("/api/modules/revoke", self.revoke)
        r.add_post("/api/restart", self.restart)
        r.add_get("/api/modules", self.modules_list)
        r.add_get("/api/modules/{mid}/settings", self.module_settings_get)
        r.add_post("/api/modules/{mid}/settings", self.module_settings_set)
        r.add_post("/api/modules/enabled", self.module_enabled)
        r.add_post("/api/modules/inspect", self.module_inspect)
        r.add_post("/api/modules/install", self.module_install)
        r.add_post("/api/modules/remove", self.module_remove)
        from . import modules as mods
        mods.load_all(app, self)
        return app

    async def start(self, port: int = 0) -> str:
        self.runner = web.AppRunner(self.make_app(), access_log=None)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", port)
        await site.start()
        self.port = site._server.sockets[0].getsockname()[1]
        log.info(f"Uygulama sunucusu: 127.0.0.1:{self.port}{' (DEMO)' if self.demo else ''}")
        if not self.demo and not os.getenv("CYAN_SAFE_MODE"):
            self.updater.cleanup_old()
            self._bg.append(asyncio.create_task(self._update_loop()))
        self._bg.append(asyncio.create_task(self.monitor.run()))
        return self.url

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/#t={self.token}"

    async def stop(self) -> None:
        for t in self._bg:
            t.cancel()
        await self.downloads.stop()
        if self.runner:
            await self.runner.cleanup()

    @web.middleware
    async def _guard(self, request: web.Request, handler):
        host = request.headers.get("Host", "")
        if self.port and host not in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
            return web.Response(status=403, text="host")
        m = re.match(r"^/(?:api/m|modules)/([a-z0-9-]+)/", request.path)
        if m and (m.group(1) in self.disabled_modules or m.group(1) in self.removed_modules):
            return web.json_response({"ok": False, "error": "Bu modül kapalı."}, status=403)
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
        st["safeMode"] = os.environ.get("CYAN_SAFE_MODE") == "1"
        st["update"] = {**self.updater.public(), "draining": self.draining}
        st["modules"] = self.modules_public()
        st["accounts"] = self.storage.list_accounts()
        st["switching"] = eng.switching
        return web.json_response(st)

    async def _stop_everything(self, reason: str) -> Dict[str, int]:
        """Hesap degisirken/silinirken eski hesabin tum islerini hemen durdurur: acik dersler kapatilir,
        indirmeler iptal edilir, materyal onbellegi temizlenir."""
        eng = self.engine
        closed = await eng.close_all_slots()
        cancelled = await self.downloads.cancel_all()
        self.downloads.jobs.clear()
        self.downloads.order.clear()
        self._materials.clear()
        log.info(f"{reason}: {closed} acik ders kapatildi, {cancelled} indirme iptal edildi")
        return {"closedLessons": closed, "cancelledDownloads": cancelled}

    async def _switch_to(self, username: str, password: str) -> Dict[str, Any]:
        """Hesap ekler/degistirir. Once yeni bilgiler denenir (yanlissa hicbir sey durmaz); sonra eski hesabin
        isleri durdurulur, yeni hesaba gecilir."""
        eng, c = self.engine, self.engine.client
        profile = await c.check_login(username, password)
        stopped = {"closedLessons": 0, "cancelledDownloads": 0}
        if eng.switching:
            raise ValueError("Hesap değiştiriliyor, birazdan tekrar deneyin.")
        eng.switching = True
        try:
            if c.username and c.username != username:
                stopped = await self._stop_everything(f"Hesap degisiyor ({c.username} -> {username})")
            await eng.set_account(username, password)
            name = (c.profile or {}).get("fullName") or profile.get("fullName", "")
            self.storage.set_account_name(username, name)
        finally:
            eng.switching = False
        # 7/24 mod aciksa dakikalik donguyu beklemeden bolmeleri hemen doldur
        asyncio.create_task(self.engine.auto_fill())
        return stopped

    async def login(self, request: web.Request):
        body = await request.json()
        username = str(body.get("username") or "").strip()
        password = str(body.get("password") or "")
        if not username or not password:
            raise ValueError("Öğrenci numarası ve şifre gerekli.")
        stopped = await self._switch_to(username, password)
        return web.json_response({"ok": True, "account": self.engine.client.account_public(), **stopped})

    async def account_switch(self, request: web.Request):
        """Kayitli bir hesaba gecer (sifre Windows kasasindan okunur)."""
        body = await request.json()
        username = str(body.get("username") or "").strip()
        if not self.storage.has_account(username):
            raise ValueError("Bu hesap kayıtlı değil.")
        if username == self.engine.client.username:
            return web.json_response({"ok": True, "account": self.engine.client.account_public(),
                                      "closedLessons": 0, "cancelledDownloads": 0})
        password = self.storage.get_password(username)
        if not password:
            raise ValueError("Bu hesabın şifresi Windows kasasında bulunamadı. Hesabı kaldırıp yeniden ekleyin.")
        stopped = await self._switch_to(username, password)
        return web.json_response({"ok": True, "account": self.engine.client.account_public(), **stopped})

    async def _forget_active(self) -> None:
        c = self.engine.client
        self.engine.switching = True
        try:
            await self._stop_everything(f"Hesap siliniyor ({c.username})")
            self.storage.forget_credentials()
            c.username = c.password = ""
            c.access_token = None
            c.profile = {}
            self.engine.reset_account_state()
        finally:
            self.engine.switching = False

    async def logout(self, request: web.Request):
        await self._forget_active()
        log.info("Hesaptan cikis yapildi, sifre Windows kasasindan silindi")
        return web.json_response({"ok": True})

    async def account_remove(self, request: web.Request):
        body = await request.json()
        username = str(body.get("username") or "").strip()
        if not self.storage.has_account(username):
            raise ValueError("Bu hesap kayıtlı değil.")
        if username == self.engine.client.username:
            await self._forget_active()
        else:
            self.storage.remove_account(username)
        log.info(f"Hesap kaldirildi: {username}")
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

    NAV_VIEW_RE = re.compile(r"ozet|bolmeler|dersler|materyaller|moduller|m-[a-z0-9-]{2,40}")
    NAV_GROUP_ID_RE = re.compile(r"g-[a-z0-9]{4,24}")

    @classmethod
    def _check_nav_groups(cls, raw: Any) -> List[Dict[str, Any]]:
        """Kisayol kategorilerini dogrular; her kisayol en fazla bir kategoride olabilir."""
        if not isinstance(raw, list) or len(raw) > 30:
            raise ValueError("Kategori listesi geçersiz.")
        out: List[Dict[str, Any]] = []
        ids, names, used = set(), set(), set()
        for g in raw:
            if not isinstance(g, dict):
                raise ValueError("Kategori listesi geçersiz.")
            gid, name, items = g.get("id"), g.get("name"), g.get("items", [])
            collapsed = g.get("collapsed", False)
            if not isinstance(gid, str) or not cls.NAV_GROUP_ID_RE.fullmatch(gid) or gid in ids:
                raise ValueError("Kategori kimliği geçersiz.")
            if not isinstance(name, str):
                raise ValueError("Kategori adı geçersiz.")
            # str.split C1 (orn. U+0085) ve U+001C-001F'yi bosluk sayip siler; birlestirmeden once reddet.
            if any((ord(c) < 32 or 127 <= ord(c) < 160) and c not in " \t\n\r\v\f" for c in name):
                raise ValueError("Kategori adı 1-40 karakter olmalı.")
            name = " ".join(name.split())
            if not 1 <= len(name) <= 40:
                raise ValueError("Kategori adı 1-40 karakter olmalı.")
            if name.casefold() in names:
                raise ValueError("Aynı adla iki kategori olamaz.")
            if not isinstance(collapsed, bool):
                raise ValueError("Kategori durumu geçersiz.")
            if not isinstance(items, list) or len(items) > 500 or not all(
                    isinstance(x, str) and cls.NAV_VIEW_RE.fullmatch(x) for x in items):
                raise ValueError("Kategori kısayolları geçersiz.")
            items = list(dict.fromkeys(items))
            if used.intersection(items):
                raise ValueError("Bir kısayol birden fazla kategoride olamaz.")
            used.update(items)
            ids.add(gid)
            names.add(name.casefold())
            out.append({"id": gid, "name": name, "collapsed": collapsed, "items": items})
        return out

    def _extra_settings(self) -> Dict[str, Any]:
        return {"navOrder": self.nav_order, "navGroups": self.nav_groups, "notifications": self.notifications, "smartRam": self.smart_ram,
                "ramLimit": self.engine.ram_limit, "startLogin": self.start_login, "canStart": self.can_start,
                "modePending": getattr(self.engine.player, "window_mode_stale", lambda: False)(),
                "closeToTray": self.close_to_tray, "showWindows": self.show_windows, "downloadDir": self.download_dir, "splitWeeks": self.split_weeks,
                "includeAssignments": self.include_assignments, "updateMode": self.update_mode, "theme": self.theme,
                "updateUrl": self.update_url,
                "folderPresets": {"app": default_download_dir(), "windows": windows_downloads_dir()},
                "canPickFolder": self.folder_picker is not None}

    async def settings(self, request: web.Request):
        body = await request.json()
        note = None
        restart_needed = False
        if body.pop("resetDefaults", False):  # indirme klasoru korunur
            body.update(DESKTOP_DEFAULTS, startLogin=self.can_start and DESKTOP_DEFAULTS["startLogin"], slotCount=1, showWindows=False, splitWeeks=True, includeAssignments=True, updateMode="otomatik",
                        theme="galaksi", autoNext=True, autoLive=False, marginPct=0)
            note = "Ayarlar varsayılana döndürüldü."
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
        if "updateMode" in body:
            mode = str(body.pop("updateMode"))
            if mode not in ("otomatik", "bildir", "kapali"):
                raise ValueError("Güncelleme modu: otomatik, bildir ya da kapali.")
            self.update_mode = mode
        if "theme" in body:
            t = str(body.pop("theme"))
            if t not in ("galaksi", "gece", "nebula", "okyanus", "amoled", "aydinlik"):
                raise ValueError("Bilinmeyen tema.")
            self.theme = t
        if "updateUrl" in body:
            u = str(body.pop("updateUrl") or "").strip()
            if u and not u.startswith("https://"):
                raise ValueError("Güncelleme adresi https:// ile başlamalı.")
            self.update_url = u
        if "navOrder" in body:
            order = body.pop("navOrder")
            if not isinstance(order, list) or len(order) > 500 or not all(
                isinstance(x, str) and re.fullmatch(r"ozet|bolmeler|dersler|materyaller|moduller|m-[a-z0-9-]{2,40}", x)
                for x in order
            ):
                raise ValueError("Menü sırası geçersiz.")
            new_order = list(dict.fromkeys(order))
        else:
            new_order = None
        if "navGroups" in body:
            self.nav_groups = self._check_nav_groups(body.pop("navGroups"))
        if new_order is not None:
            self.nav_order = new_order
        if "startLogin" in body:
            requested = body.pop("startLogin") is True
            if requested and not self.can_start:
                raise ValueError("Başlangıç ayarı kurulu Windows uygulamasında kullanılabilir.")
            if requested != self.start_login:
                self.start_login = background.startup(requested)
        if "smartRam" in body:
            self.smart_ram = body.pop("smartRam") is True
            if not self.smart_ram:
                self.engine.ram_limit = None
        if "notifications" in body:
            self.notifications = body.pop("notifications") is True
        if "closeToTray" in body:
            self.close_to_tray = body.pop("closeToTray") is True
        if "showWindows" in body:
            self.show_windows = bool(body.pop("showWindows"))
            player = self.engine.player
            if hasattr(player, "headless") and player.headless == self.show_windows:
                player.headless = not self.show_windows
                if any(i["active"] for i in self.engine.slots_public().values()):
                    note = "Pencere ayarı için açık derslerin yeniden açılması gerekiyor."
                    restart_needed = True
                elif getattr(player, "browser", None):
                    await player.shutdown()  # sonraki derste yeni ayarla acilir
        settings = await self.engine.update_settings(body)
        extra = self._extra_settings()
        keep = {k: extra[k] for k in ("navOrder", "navGroups", "smartRam", "notifications", "closeToTray", "showWindows", "downloadDir", "splitWeeks", "includeAssignments",
                                      "updateMode", "updateUrl", "theme")}
        keep["disabledModules"] = sorted(self.disabled_modules)
        all_settings = {**self.storage.load_settings(), **keep}
        self.storage.save_settings({k: v for k, v in all_settings.items() if k != "maxSlots"})
        return web.json_response({"ok": True, "settings": {**settings, **extra}, "note": note,
                                  "restartNeeded": restart_needed})

    async def windows_apply(self, request: web.Request):
        """Pencere modu degisince acik dersleri kapatir (son veri gonderilir), tarayiciyi yeni modda yeniden acar."""
        eng, player = self.engine, self.engine.player
        closed = await eng.close_all_slots()
        if hasattr(player, "shutdown"):
            await player.shutdown()
        log.info(f"Pencere modu uygulandi ({'gorunur' if self.show_windows else 'gizli'}): {closed} ders yeniden acilacak")
        asyncio.create_task(eng.auto_fill())
        return web.json_response({"ok": True, "closedLessons": closed})

    async def _update_loop(self) -> None:
        await asyncio.sleep(10)  # acilisi yavaslatmasin
        while True:
            try:
                if self.update_mode != "kapali" and not self.draining:
                    info = await self.updater.check()
                    if info and self.update_mode == "otomatik":
                        path = await self.updater.download()
                        if path:
                            await self._drain_and_install(path)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning(f"Guncelleme dongusu: {e}")
            await asyncio.sleep(CHECK_EVERY_S)

    async def _drain_and_install(self, path: str, max_wait_s: float = 400) -> None:
        """Yeni ders acmayi durdurur; her bolmeyi ALMS blogunu tamamladiginda kapatir; hepsi kapaninca kurar."""
        if self.draining:
            return
        self.draining = True
        saved_auto_next = self.engine.auto_next
        self.engine.auto_next = False  # gecici, kaydedilmez
        log.info("Guncelleme icin bolmeler, sayim bloklari tamamlandikca kapatilacak")
        t0 = time.time()
        state_fn = getattr(self.engine.player, "state", None)
        try:
            while True:
                active = [s for s, i in self.engine.slots_public().items() if i["active"]]
                if not active:
                    break
                for s in active:
                    st = (await state_fn(s)) if state_fn else {}
                    if (st.get("unsavedSeconds") or 0) < DRAIN_MAX_UNSAVED_S or time.time() - t0 > max_wait_s:
                        await self.engine.close_slot(s)
                await asyncio.sleep(5)
            await self._install(path)
        except Exception:
            self.engine.auto_next = saved_auto_next
            self.draining = False
            raise

    async def _install(self, path: str) -> None:
        await asyncio.get_running_loop().run_in_executor(None, self.updater.launch_installer, path)
        await asyncio.sleep(1)
        if self.request_quit:
            self.request_quit()

    async def update_state(self, request: web.Request):
        return web.json_response({"ok": True, **self.updater.public(), "draining": self.draining})

    async def update_check(self, request: web.Request):
        info = await self.updater.check()
        return web.json_response({"ok": True, "available": bool(info), **self.updater.public()})

    async def update_install(self, request: web.Request):
        """Kullanici 'Simdi guncelle' dedi: indir (gerekirse), bolmeleri hemen kapat, kur."""
        if self.demo:
            raise ValueError("Demo modunda güncelleme kurulmaz.")
        path = self.updater.ready_path or self.updater.pending_ready()
        if not path:
            if not getattr(self.updater, "_info", None):
                await self.updater.check()
            path = await self.updater.download()
        if not path:
            raise ValueError(self.updater.state.get("error") or "Kurulacak güncelleme yok.")
        asyncio.create_task(self._drain_and_install(path, max_wait_s=0))
        return web.json_response({"ok": True})

    async def restart(self, request):
        if self.draining or self.updater.state["status"] == "installing":
            raise ValueError("Güncelleme kuruluyor. Lütfen bekle.")
        if not self.request_quit or not os.getenv("CYAN_WORKER"):
            raise ValueError("Yeniden başlatma kurulu Windows uygulamasında kullanılabilir.")
        if not self.restart_requested:
            self.restart_requested = True
            asyncio.get_running_loop().call_later(0.5, self.request_quit)
        return web.json_response({"ok": True})

    def modules_public(self) -> List[Dict[str, Any]]:
        """Sol menude gosterilecek modul girisleri (sadece acik ve calisan moduller)."""
        from . import modules as mods
        return [{"id": m.id, "title": m.title, "icon": m.icon, "iconUrl": self._icon_url(m), "accent": m.accent,
                 "hasSettings": bool(m.settings), "version": m.version, "sidebar": getattr(m, "sidebar", True)}
                for m in mods.loaded() if m.loaded and m.id not in self.disabled_modules and m.ui_dir]

    @staticmethod
    def _icon_url(m) -> str:
        return f"/modules/{m.id}/{m.icon}" if (m.icon.lower().endswith(paket.IMAGE_EXT) and m.ui_dir) else ""

    def _module_detail(self, m) -> Dict[str, Any]:
        enabled = m.id not in self.disabled_modules
        info = {} if m.builtin else store.profile(m.id, m.version, m.path)
        screens = []
        if not info and not m.builtin:
            try:
                root = Path(m.path)
                manifest = json.loads((root / "module.json").read_text(encoding="utf-8-sig"))
                def read_image(name):
                    path = root / "ui" / name
                    if not path.resolve().is_relative_to(root.resolve()) or path.stat().st_size > 600000:
                        return b""
                    return path.read_bytes()
                screens = paket.preview_data(manifest.get("screenshots"), read_image)
            except (OSError, ValueError, AttributeError):
                pass
        return {"id": m.id, "title": m.title, "icon": m.icon, "version": m.version, "author": m.author,
                "description": m.description, "permissions": m.permissions, "homepage": m.homepage,
                "builtin": m.builtin, "enabled": enabled, "running": bool(m.loaded and enabled),
                "restartNeeded": m.pending or (enabled and not m.loaded and not m.error), "hasPage": bool(m.ui_dir),
                "apiCount": len(m.routes), "path": m.path, "error": m.error, "iconUrl": self._icon_url(m) if enabled and m.loaded else "",
                "screens": screens, **info,
                "accent": m.accent, "license": m.license, "credits": m.credits, "hasSettings": bool(m.settings)}

    async def modules_list(self, request: web.Request):
        from . import modules as mods
        installed = {m.id for m in mods.loaded()}
        return web.json_response({"ok": True, "modules": [self._module_detail(m) for m in mods.loaded()],
                                  "catalog": [c for c in mods.CATALOG if c["id"] not in installed],
                                  "extensionsDir": mods.extensions_dir(self)})

    async def _save_disabled(self) -> None:
        self.storage.save_settings({**self.storage.load_settings(), "disabledModules": sorted(self.disabled_modules)})

    def _settings_view(self, m) -> Dict[str, Any]:
        saved = {}
        try:
            with open(os.path.join(self.storage.folder, "modules", m.id, "config.json"), encoding="utf-8") as f:
                saved = json.load(f)
        except Exception:
            pass
        values = {f["key"]: saved.get(f["key"], f.get("default")) for f in m.settings if f["type"] != "secret"}
        secrets = {f["key"]: bool(self.storage.get_module_secret(m.id, f["key"])) for f in m.settings if f["type"] == "secret"}
        return {"ok": True, "schema": m.settings, "values": values, "secrets": secrets}

    async def module_settings_get(self, request: web.Request):
        from . import modules as mods
        m = mods.get(request.match_info["mid"])
        if not m:
            raise ValueError("Böyle bir modül yok.")
        return web.json_response(self._settings_view(m))

    async def module_settings_set(self, request: web.Request):
        """Ayarlar sekmesinden kaydet. Gizli alanlar: bos gonderilirse degismez; clear listesindekiler silinir."""
        from . import modules as mods
        m = mods.get(request.match_info["mid"])
        if not m:
            raise ValueError("Böyle bir modül yok.")
        body = await request.json()
        clean = paket.validate_values(m.settings, body.get("values") or {})
        secret_keys = {f["key"] for f in m.settings if f["type"] == "secret"}
        new_secrets = {k: str(v) for k, v in (body.get("secrets") or {}).items() if k in secret_keys and str(v)}
        cleared = [k for k in (body.get("clearSecrets") or []) if k in secret_keys]
        ctx = m.ctx or mods.ModuleContext(m.id, None, self)
        ctx.save_config(clean)
        for k, v in new_secrets.items():
            self.storage.set_module_secret(m.id, k, v)
        for k in cleared:
            self.storage.set_module_secret(m.id, k, "")
        for fn in list(getattr(ctx, "_listeners", [])):
            try:
                res = fn()
                if asyncio.iscoroutine(res):
                    await res
            except Exception as e:
                log.warning(f"Modul ayar dinleyicisi hatasi ({m.id}): {e}")
        log.info(f"Modul ayarlari kaydedildi: {m.id} (alanlar: {', '.join(sorted(clean))}"
                 f"{'; gizli: ' + ', '.join(sorted(new_secrets)) if new_secrets else ''})")
        return web.json_response(self._settings_view(m))

    async def module_enabled(self, request: web.Request):
        from . import modules as mods
        body = await request.json()
        mid, enabled = str(body.get("id") or ""), bool(body.get("enabled"))
        m = mods.get(mid)
        if not m:
            raise ValueError("Böyle bir modül yok.")
        if enabled and not m.builtin and not trust.trusted(m.path):
            raise ValueError("Bu paketi çalıştırmak için mağazadan veya ZIP ile yeniden onaylayın.")
        (self.disabled_modules.discard if enabled else self.disabled_modules.add)(mid)
        await self._save_disabled()
        log.info(f"Modul {'etkinlestirildi' if enabled else 'devre disi birakildi'}: {mid}")
        return web.json_response({"ok": True, "module": self._module_detail(m)})

    async def release_list(self, request):
        from . import modules as mods
        rows = await store.releases()
        self.store_items = {mid: item for mid, item in store.catalog(rows).items()
                            if store.profile(mid, item["version"])}
        items = []
        for mid, item in self.store_items.items():
            current = mods.get(mid)
            status = "Kur"
            if current:
                status = "Güncelle" if newer(item["version"], current.version) else "Kurulu"
                if item["version"] == current.version and not trust.trusted(current.path):
                    status = "Yeniden kur"
            profile = store.profile(mid, item["version"])
            if current and current.version == item["version"] and not store.profile(mid, current.version, current.path):
                status = "Yeniden kur"
            items.append({**item, **profile, "status": status,
                          "summary": item["summary"] or profile["description"]})
        history = [dict(version=TAG_RE.fullmatch(r["tag_name"]).group(1), date=r["published_at"][:10],
                        notes=(r.get("body") or "")[:2500]) for r in rows if TAG_RE.fullmatch(r["tag_name"])]
        return web.json_response(dict(ok=True, history=history, items=items))

    async def store_inspect(self, request):
        item = getattr(self, "store_items", {}).get((await request.json()).get("id"))
        if not item:
            raise ValueError("Mağazayı yenileyin.")
        return self.inspect_data(await store.download(item), item)

    async def revoke(self, request):
        from . import modules as mods
        m = mods.get((await request.json()).get("id"))
        if not m or m.builtin:
            raise ValueError("Harici modül bulunamadı.")
        trust.grant(m.path, False)
        self.disabled_modules.add(m.id)
        await self._save_disabled()
        return web.json_response({"ok": True})

    async def module_inspect(self, request: web.Request):
        """Yuklenen .zip paketini inceler (kod calistirmaz); onay icin bilgisini dondurur."""
        from . import modules as mods
        return self.inspect_data(await request.read())

    def inspect_data(self, data, item=None):
        from . import modules as mods
        meta, prefix, warnings = paket.inspect_zip(data, {m.id for m in mods.loaded() if m.builtin})
        if item and (item["id"], item["version"]) != (meta["id"], meta["version"]):
            raise ValueError("Mağaza kaydı ile paket uyuşmuyor.")
        existing = mods.get(meta["id"])
        token = secrets.token_urlsafe(12)
        if not item and meta.get("screenshots"):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                def read_image(name):
                    info = archive.getinfo(prefix + "ui/" + name)
                    return archive.read(info) if info.file_size <= 600000 else b""
                meta["screens"] = paket.preview_data(meta["screenshots"], read_image)
        expected = store.APPROVED[meta["id"]]["fingerprint"] if item else None
        self._pending_modules = {token: {"data": data, "prefix": prefix, "meta": meta, "expected": expected}}  # tek bekleyen paket
        return web.json_response({"ok": True, "token": token, "manifest": meta, "warnings": warnings,
                                  "replaces": ({"version": existing.version} if existing else None)})

    async def module_install(self, request: web.Request):
        from . import modules as mods
        body = await request.json()
        pend = self._pending_modules.pop(str(body.get("token") or ""), None)
        if not pend:
            raise ValueError("Paket bulunamadı ya da süresi doldu, yeniden seçin.")
        meta = pend["meta"]
        if body.get("allowCode") is not True or body.get("permissions") != meta["permissions"]:
            raise ValueError("Kod çalıştırma izni ve tüm beyan edilen izinler onaylanmalı.")
        dest = os.path.join(mods.extensions_dir(self), meta["id"])
        paket.extract(pend["data"], pend["prefix"], dest, pend.get("expected"))
        trust.grant(dest)
        self.disabled_modules.discard(meta["id"])
        await self._save_disabled()
        self.removed_modules.discard(meta["id"])
        mods.mark_installed(self, meta, dest)
        log.info(f"Modul paketi kuruldu: {meta['id']} {meta['version']} (yeniden baslatinca etkin olur)")
        return web.json_response({"ok": True, "manifest": meta, "restartNeeded": True})

    async def module_remove(self, request: web.Request):
        from . import modules as mods
        body = await request.json()
        mid = str(body.get("id") or "")
        m = mods.get(mid)
        secret_keys = [f["key"] for f in (m.settings if m else []) if f["type"] == "secret"]
        mods.remove_external(self, mid, bool(body.get("deleteData")))
        trust.grant(m.path, False)
        for k in secret_keys:  # modul silinince Windows kasasindaki gizli bilgileri de silinir
            self.storage.set_module_secret(mid, k, "")
        self.disabled_modules.discard(mid)
        await self._save_disabled()
        log.info(f"Modul silindi: {mid}")
        return web.json_response({"ok": True})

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
