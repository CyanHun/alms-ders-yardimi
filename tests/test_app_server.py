"""Yerel API sunucusu: anahtar ve Host korumasi, demo ile uctan uca."""
import asyncio
import os

import aiohttp

from almscore import Engine
from desktop.app import MemoryKeyring
from desktop.app_server import AppServer
from desktop.demo import DemoClient, DemoPlayer
from desktop.secure_storage import SecureStorage


def run(coro):
    return asyncio.run(coro)


async def _with_server(tmp_path, fn):
    storage = SecureStorage(str(tmp_path), MemoryKeyring())
    engine = Engine(DemoClient(storage), DemoPlayer(), storage)
    await engine.start(run_loop=False)
    srv = AppServer(engine, storage, demo=True)
    await srv.start(0)
    base = f"http://127.0.0.1:{srv.port}"
    try:
        async with aiohttp.ClientSession() as http:
            return await fn(srv, base, http)
    finally:
        await srv.stop()
        await engine.stop()


def test_anahtarsiz_api_reddedilir(tmp_path):
    async def fn(srv, base, http):
        async with http.get(base + "/api/state") as r:
            assert r.status == 401
        async with http.get(base + "/api/state", headers={"X-App-Token": "yanlis"}) as r:
            assert r.status == 401
        async with http.get(base + "/api/state", headers={"X-App-Token": srv.token}) as r:
            assert r.status == 200
    run(_with_server(tmp_path, fn))


def test_yabanci_host_reddedilir(tmp_path):
    async def fn(srv, base, http):
        async with http.get(base + "/", headers={"Host": "kotu-site.com"}) as r:
            assert r.status == 403
    run(_with_server(tmp_path, fn))


def test_demo_giris_doldurma_ayar_cikis(tmp_path):
    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        async with http.post(base + "/api/login", json={"username": "26900000", "password": "yanlis"}, headers=h) as r:
            assert r.status == 400
        async with http.post(base + "/api/login", json={"username": "26900000", "password": "x"}, headers=h) as r:
            assert r.status == 200
        await asyncio.sleep(0.3)  # giristen sonra 7/24 mod bolmeleri kendiliginden doldurur
        async with http.post(base + "/api/fill", json={}, headers=h) as r:
            assert (await r.json())["opened"] == []  # zaten dolu
        async with http.get(base + "/api/state", headers=h) as r:
            st = await r.json()
            assert st["app"]["loggedIn"] and st["slots"]["1"]["player"]["playing"]
        async with http.post(base + "/api/settings", json={"slotCount": 2}, headers=h) as r:
            assert (await r.json())["settings"]["slotCount"] == 2
        async with http.post(base + "/api/settings", json={"slotCount": 99}, headers=h) as r:
            assert r.status == 400
        async with http.post(base + "/api/logout", json={}, headers=h) as r:
            assert r.status == 200
        async with http.get(base + "/api/state", headers=h) as r:
            assert (await r.json())["app"]["loggedIn"] is False
    run(_with_server(tmp_path, fn))


def test_tum_derslerin_materyalleri_ve_toplu_indirme(tmp_path):
    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        srv.download_dir = str(tmp_path / "indir")
        async with http.post(base + "/api/login", json={"username": "26900000", "password": "x"}, headers=h) as r:
            assert r.status == 200
        async with http.get(base + "/api/materials?classId=ALL", headers=h) as r:
            items = (await r.json())["items"]
        assert len({i["courseTitle"] for i in items}) == 4 and len(items) == 11
        async with http.post(base + "/api/download", json={"classId": "ALL", "all": True}, headers=h) as r:
            assert (await r.json())["added"] == 11
        for _ in range(300):
            await asyncio.sleep(0.05)
            async with http.get(base + "/api/downloads", headers=h) as r:
                c = (await r.json())["counts"]
            if c.get("done", 0) == 11:
                break
        assert c == {"done": 11}
        assert (tmp_path / "indir" / "Matematik - I" / "2. Hafta" / "Cozumler.pdf").exists()
    run(_with_server(tmp_path, fn))


def test_modul_yukleme_ve_api_korumasi(tmp_path, monkeypatch):
    import shutil
    import desktop.modules as mods
    pkgdir = tmp_path / "modpkgs"
    shutil.copytree(os.path.join(os.path.dirname(mods.__file__), "_ornek"), pkgdir / "ornekmod")
    monkeypatch.setattr(mods, "__path__", [str(pkgdir)])
    monkeypatch.setattr(mods, "__name__", "desktop.modules")
    import sys as _sys
    _sys.path.insert(0, str(tmp_path))

    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        async with http.get(base + "/api/modules", headers=h) as r:
            m = (await r.json())["modules"]
        assert m == [{"id": "ornek", "title": "Örnek Modül", "icon": "🧩"}]
        async with http.get(base + "/api/m/ornek/durum") as r:
            assert r.status == 401  # anahtarsiz
        async with http.post(base + "/api/m/ornek/arttir", headers=h) as r:
            assert (await r.json())["sayac"] == 1
        async with http.get(base + "/modules/ornek/index.html") as r:
            assert r.status == 200 and "Örnek Modül" in await r.text()
    try:
        run(_with_server(tmp_path, fn))
    finally:
        _sys.path.remove(str(tmp_path))


def test_sablon_modul_yuklenmez(tmp_path):
    async def fn(srv, base, http):
        async with http.get(base + "/api/modules", headers={"X-App-Token": srv.token}) as r:
            assert (await r.json())["modules"] == []
    run(_with_server(tmp_path, fn))
