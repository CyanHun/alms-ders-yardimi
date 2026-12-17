"""VDS paneli: web sunucusu. Isin kendisi almscore cekirdeginde, tarayici vds_player'da."""
import asyncio
import logging
import os
import re
import time
import traceback
from logging.handlers import RotatingFileHandler
from typing import List

from aiohttp import web

from almscore import AlmsClient, Engine, Storage
from almscore.client import AlmsError
from almscore.timeutil import stamp_tr, TR_OFFSET
from vds_player import XvfbChromiumPlayer, capture_screen

CONFIG_DIR = "/config"
LOG_DIR = os.path.join(CONFIG_DIR, "logs")
SHOT_DIR = os.path.join(LOG_DIR, "shots")
STATIC_INDEX = "/app/static/index.html"


# ---------------------------------------------------------------- log
def setup_logging() -> logging.Logger:
    os.makedirs(SHOT_DIR, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    fmt.converter = lambda t: time.gmtime(t + TR_OFFSET)  # Turkiye saati
    fh = RotatingFileHandler(os.path.join(LOG_DIR, "panel.log"), maxBytes=5 * 1024 * 1024, backupCount=10,
                             encoding="utf-8")
    fh.setFormatter(fmt)
    fh.setLevel(logging.DEBUG)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    sh.setLevel(logging.INFO)
    # Sadece kendi loglarimiz (aiohttp erisim kayitlari dosyaya girmesin)
    for name in ("almscore", "panel"):
        lg = logging.getLogger(name)
        lg.setLevel(logging.DEBUG)
        lg.addHandler(fh)
        lg.addHandler(sh)
        lg.propagate = False
    return logging.getLogger("panel")


log = setup_logging()
storage = Storage(CONFIG_DIR, os.environ.get("ALMSP_USERNAME", ""), os.environ.get("ALMSP_PASSWORD", ""))
engine = Engine(AlmsClient(storage), XvfbChromiumPlayer(SHOT_DIR), storage)


# ---------------------------------------------------------------- sayfalar
async def handle_index(request: web.Request):
    return web.FileResponse(STATIC_INDEX)


async def handle_state(request: web.Request):
    scan_error = None
    if request.query.get("refresh") == "1" or not engine.cached_lessons:
        try:
            await engine.scan()
        except Exception as e:
            scan_error = str(e)
    return web.json_response(engine.state(scan_error))


async def handle_account_get(request: web.Request):
    return web.json_response({"ok": True, "account": engine.client.account_public()})


async def handle_account_set(request: web.Request):
    body = await request.json()
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    if not password and username == engine.client.username:
        password = engine.client.password  # sadece tekrar dene
    if not username or not password:
        return web.json_response({"ok": False, "error": "Kullanıcı adı ve şifre gerekli."}, status=400)
    try:
        await engine.set_account(username, password)
    except AlmsError as e:
        return web.json_response({"ok": False, "error": str(e), "account": engine.client.account_public()},
                                 status=400)
    return web.json_response({"ok": True, "account": engine.client.account_public()})


async def handle_open(request: web.Request):
    body = await request.json()
    info = await engine.open_lesson(int(body["slot"]), str(body["activityId"]))
    return web.json_response({"ok": True, "slot": info, "slots": engine.slots_public()})


async def handle_close(request: web.Request):
    body = await request.json()
    slot = int(body.get("slot", 0))
    for s in (engine.slot_ids if slot == 0 else [slot]):
        await engine.close_slot(s)
    return web.json_response({"ok": True, "slots": engine.slots_public()})


async def handle_fill(request: web.Request):
    res = await engine.fill()
    return web.json_response({"ok": True, **res, "slots": engine.slots_public()})


async def handle_sync(request: web.Request):
    body = await request.json() if request.can_read_body else {}
    res = await engine.sync_progress(only_active=bool(body.get("onlyActive", False)))
    return web.json_response({"ok": True, **res, "slots": engine.slots_public(), "lessons": engine.cached_lessons})


async def handle_settings(request: web.Request):
    try:
        settings = await engine.update_settings(await request.json())
    except ValueError as e:
        return web.json_response({"ok": False, "error": str(e)}, status=400)
    return web.json_response({"ok": True, "settings": settings})


# ---------------------------------------------------------------- loglar ve ekran goruntuleri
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
    name = f"{stamp_tr()}_elle.png"
    ok = await asyncio.get_running_loop().run_in_executor(None, capture_screen, os.path.join(SHOT_DIR, name),
                                                          SHOT_DIR)
    if ok:
        log.info(f"Elle ekran goruntusu alindi: {name}")
    return web.json_response({"ok": ok, "name": name if ok else None})


# ---------------------------------------------------------------- uygulama
async def on_startup(app: web.Application):
    await engine.start()


async def on_cleanup(app: web.Application):
    await engine.stop()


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
    app.router.add_post("/api/account", handle_account_set)
    app.router.add_get("/api/logs", handle_logs)
    app.router.add_get("/api/shots", handle_shots)
    app.router.add_get("/api/shots/{name}", handle_shot_file)
    app.router.add_post("/api/screenshot", handle_take_shot)
    return app


if __name__ == "__main__":
    web.run_app(create_app(), host="0.0.0.0", port=8090, access_log=None)
