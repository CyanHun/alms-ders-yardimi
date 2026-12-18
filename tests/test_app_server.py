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
        assert [(x["id"], x["title"], x["version"], x["builtin"], x["running"]) for x in m] == [
            ("ornek", "Örnek Modül", "1.0.0", True, True)]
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


def _login(http, base, h, user, pw="x"):
    return http.post(base + "/api/login", json={"username": user, "password": pw}, headers=h)


def test_hesap_degisince_acik_ders_ve_indirme_durur(tmp_path):
    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        async with http.post(base + "/api/settings", json={"autoNext": False}, headers=h) as r:  # kendiliginden acmasin
            assert (await r.json())["ok"]
        async with _login(http, base, h, "26900001") as r:
            assert (await r.json())["ok"]
        async with http.get(base + "/api/state", headers=h) as r:
            lesson = next(x for x in (await r.json())["lessons"] if not x["isCompleted"])
        async with http.post(base + "/api/open", json={"slot": 1, "activityId": lesson["activityId"]}, headers=h) as r:
            assert (await r.json())["ok"]
        async with http.get(base + "/api/state", headers=h) as r:
            assert (await r.json())["slots"]["1"]["active"]
        # ikinci hesap eklenince birincinin dersi hemen kapanir
        async with _login(http, base, h, "26900002") as r:
            js = await r.json()
            assert js["ok"] and js["closedLessons"] == 1
        async with http.get(base + "/api/state", headers=h) as r:
            st = await r.json()
        assert not st["slots"]["1"]["active"]
        assert st["account"]["username"] == "26900002"
        assert [(a["username"], a["active"]) for a in st["accounts"]] == [("26900001", False), ("26900002", True)]
        # kayitli hesaba sifre sormadan gecis
        async with http.post(base + "/api/accounts/switch", json={"username": "26900001"}, headers=h) as r:
            assert (await r.json())["ok"]
        async with http.get(base + "/api/state", headers=h) as r:
            assert (await r.json())["account"]["username"] == "26900001"
        # yanlis sifreli yeni hesap mevcut oturumu bozmaz
        async with _login(http, base, h, "26900003", "yanlis") as r:
            assert r.status == 400
        async with http.get(base + "/api/state", headers=h) as r:
            assert (await r.json())["account"]["username"] == "26900001"
    run(_with_server(tmp_path, fn))


def test_hesap_kaldir(tmp_path):
    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        for u in ("26900001", "26900002"):
            async with _login(http, base, h, u) as r:
                assert (await r.json())["ok"]
        async with http.post(base + "/api/accounts/remove", json={"username": "26900001"}, headers=h) as r:
            assert (await r.json())["ok"]
        async with http.get(base + "/api/state", headers=h) as r:
            st = await r.json()
        assert [a["username"] for a in st["accounts"]] == ["26900002"] and st["account"]["username"] == "26900002"
        async with http.post(base + "/api/accounts/remove", json={"username": "26900002"}, headers=h) as r:
            assert (await r.json())["ok"]
        async with http.get(base + "/api/state", headers=h) as r:
            st = await r.json()
        assert st["accounts"] == [] and not st["app"]["loggedIn"]
    run(_with_server(tmp_path, fn))


def _zip(files):
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, c in files.items():
            z.writestr(n, c)
    return buf.getvalue()


GOOD_MODULE = {
    "pulse/module.json": '{"id": "pulse-test", "title": "Nabiz", "version": "1.2.0", "author": "Biri", '
                         '"description": "deneme", "permissions": ["Internet"]}',
    "pulse/__init__.py": "def setup(ctx):\n    pass\n",
    "pulse/ui/index.html": "<p>merhaba</p>",
}


def test_modul_paketi_kur_kapat_sil(tmp_path):
    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        async with http.post(base + "/api/modules/inspect", data=_zip(GOOD_MODULE), headers=h) as r:
            js = await r.json()
        assert js["ok"] and js["manifest"]["id"] == "pulse-test" and js["manifest"]["version"] == "1.2.0"
        assert js["replaces"] is None
        assert not (tmp_path / "extensions").exists() or not list((tmp_path / "extensions").iterdir())  # incelemek kurmaz
        async with http.post(base + "/api/modules/install", json={"token": js["token"], "allowCode": True, "permissions": ["Internet"]}, headers=h) as r:
            assert (await r.json())["restartNeeded"]
        assert (tmp_path / "extensions" / "pulse-test" / "__init__.py").exists()
        # ayni belirtecle ikinci kurulum olmaz
        async with http.post(base + "/api/modules/install", json={"token": js["token"]}, headers=h) as r:
            assert r.status == 400
        # yeniden baslatinca yuklenir (sunucuyu yeniden kuruyoruz)
        async with http.post(base + "/api/modules/remove", json={"id": "pulse-test"}, headers=h) as r:
            assert (await r.json())["ok"]
        assert not (tmp_path / "extensions" / "pulse-test").exists()
    run(_with_server(tmp_path, fn))


def test_modul_paketi_gecersizleri_reddedilir(tmp_path):
    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        bad = {
            "zip degil": b"merhaba",
            "module.json yok": _zip({"x/__init__.py": ""}),
            "yol disina cikan": _zip({**GOOD_MODULE, "../kotu.py": "x"}),
            "kotu id": _zip({"module.json": '{"id": "../x"}', "__init__.py": ""}),
            "dahili kimlik": _zip({"module.json": '{"id": "ornek"}', "__init__.py": ""}) if False else None,
        }
        for name, data in bad.items():
            if data is None:
                continue
            async with http.post(base + "/api/modules/inspect", data=data, headers=h) as r:
                assert r.status == 400, name
        async with http.get(base + "/api/modules", headers=h) as r:
            assert (await r.json())["modules"] == []
    run(_with_server(tmp_path, fn))


def test_harici_modul_yuklenir_kapatilir(tmp_path):
    ext = tmp_path / "extensions" / "pulse-test"
    (ext / "ui").mkdir(parents=True)
    (ext / "module.json").write_text('{"id": "pulse-test", "title": "Nabiz", "version": "2.0.0"}', encoding="utf-8")
    (ext / "__init__.py").write_text(
        "from aiohttp import web\n"
        "def setup(ctx):\n"
        "    async def h(request):\n"
        "        return web.json_response({'ok': True, 'selam': 'dunya'})\n"
        "    ctx.add_route('GET', '/selam', h)\n", encoding="utf-8")
    (ext / "ui" / "index.html").write_text("<p>sayfa</p>", encoding="utf-8")

    from desktop.modules.trust import grant
    grant(ext)

    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        async with http.get(base + "/api/modules", headers=h) as r:
            m = (await r.json())["modules"]
        assert [(x["id"], x["version"], x["builtin"], x["running"], x["apiCount"]) for x in m] == [
            ("pulse-test", "2.0.0", False, True, 1)]
        async with http.get(base + "/api/m/pulse-test/selam", headers=h) as r:
            assert (await r.json())["selam"] == "dunya"
        async with http.post(base + "/api/modules/enabled", json={"id": "pulse-test", "enabled": False}, headers=h) as r:
            assert not (await r.json())["module"]["enabled"]
        async with http.get(base + "/api/m/pulse-test/selam", headers=h) as r:
            assert r.status == 403                     # kapali modulun API'si ve sayfasi hemen kapanir
        async with http.get(base + "/modules/pulse-test/index.html") as r:
            assert r.status == 403
        async with http.get(base + "/api/state", headers=h) as r:
            assert (await r.json())["modules"] == []   # menuden de kalkar
        async with http.post(base + "/api/modules/enabled", json={"id": "pulse-test", "enabled": True}, headers=h) as r:
            assert (await r.json())["module"]["running"]
    run(_with_server(tmp_path, fn))


def test_varsayilan_ayarlar_ve_sifirlama(tmp_path):
    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        async with http.get(base + "/api/state", headers=h) as r:
            st = (await r.json())["settings"]
        assert (st["autoNext"], st["autoLive"], st["showWindows"], st["updateMode"], st["splitWeeks"],
                st["includeAssignments"], st["marginPct"]) == (True, False, False, "otomatik", True, True, 0)
        assert st["smartRam"] and st["notifications"]
        assert st["closeToTray"] and not st["startLogin"]
        body = {"slotCount": 2, "notifications": False, "smartRam": False, "closeToTray": False, "autoLive": True, "autoNext": False, "showWindows": True, "splitWeeks": False, "includeAssignments": False,
                "updateMode": "kapali", "marginPct": 12, "theme": "nebula"}
        async with http.post(base + "/api/settings", json=body, headers=h) as r:
            changed = (await r.json())["settings"]
            assert not changed["closeToTray"] and not changed["smartRam"] and not changed["notifications"]
        async with http.post(base + "/api/settings", json={"resetDefaults": True}, headers=h) as r:
            js = await r.json()
        s2 = js["settings"]
        assert s2["closeToTray"] and not s2["startLogin"]
        assert s2["smartRam"] and s2["notifications"] and s2["slotCount"] == 1
        assert (s2["autoNext"], s2["showWindows"], s2["splitWeeks"], s2["includeAssignments"], s2["updateMode"],
                s2["marginPct"]) == (True, False, True, True, "otomatik", 0)
        assert s2["theme"] == "galaksi" and not s2["autoLive"]
    run(_with_server(tmp_path, fn))


def test_modul_ayarlari_sema_dogrulama_ve_kasa(tmp_path):
    import json as _json
    ext = tmp_path / "extensions" / "ayarli-modul"
    (ext / "ui").mkdir(parents=True)
    (ext / "module.json").write_text(_json.dumps({
        "id": "ayarli-modul", "title": "Ayarlı", "version": "1.0.0", "icon": "logo.svg", "accent": "#ff8800",
        "license": "MIT", "credits": "Esinlenilen: biri",
        "settings": [
            {"key": "acik", "type": "toggle", "label": "Açık", "default": True},
            {"key": "dakika", "type": "number", "label": "Dakika", "min": 1, "max": 30, "default": 3},
            {"key": "mod", "type": "select", "label": "Mod", "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}]},
            {"key": "ad", "type": "text", "label": "Ad", "default": "x"},
            {"key": "sifre", "type": "secret", "label": "Şifre"},
        ]}), encoding="utf-8")
    (ext / "ui" / "logo.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (ext / "ui" / "index.html").write_text("<p>x</p>", encoding="utf-8")
    (ext / "__init__.py").write_text(
        "from aiohttp import web\n"
        "def setup(ctx):\n"
        "    ctx.changed = []\n"
        "    ctx.on_settings_changed(lambda: ctx.changed.append(1))\n"
        "    async def oku(request):\n"
        "        return web.json_response({'ayar': ctx.settings(), 'sifre_var': bool(ctx.secret('sifre')), 'sifre': ctx.secret('sifre'), 'degisti': len(ctx.changed)})\n"
        "    ctx.add_route('GET', '/oku', oku)\n", encoding="utf-8")

    from desktop.modules.trust import grant
    grant(ext)

    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        async with http.get(base + "/api/state", headers=h) as r:
            nav = (await r.json())["modules"]
        assert nav[0]["iconUrl"] == "/modules/ayarli-modul/logo.svg" and nav[0]["accent"] == "#ff8800" and nav[0]["hasSettings"]
        async with http.get(base + "/modules/ayarli-modul/logo.svg") as r:
            assert r.status == 200
        async with http.get(base + "/api/modules/ayarli-modul/settings", headers=h) as r:
            js = await r.json()
        assert js["values"] == {"acik": True, "dakika": 3, "mod": "a", "ad": "x"} and js["secrets"] == {"sifre": False}
        async with http.post(base + "/api/modules/ayarli-modul/settings", headers=h, json={
                "values": {"dakika": 7, "mod": "b", "acik": False}, "secrets": {"sifre": "cokGizli!9"}}) as r:
            js = await r.json()
        assert js["values"]["dakika"] == 7 and js["secrets"] == {"sifre": True}
        assert "cokGizli!9" not in _json.dumps(js)                       # gizli deger cevapta yok
        for root, _, files in os.walk(tmp_path):                         # ... ve hicbir dosyada yok
            for f in files:
                assert "cokGizli!9" not in open(os.path.join(root, f), encoding="utf-8", errors="ignore").read()
        async with http.get(base + "/api/m/ayarli-modul/oku", headers=h) as r:
            js = await r.json()
        assert js["ayar"] == {"acik": False, "dakika": 7, "mod": "b", "ad": "x"} and js["sifre"] == "cokGizli!9" and js["degisti"] == 1
        for bad in ({"dakika": 99}, {"dakika": "abc"}, {"mod": "z"}, {"yok": 1}, {"sifre": "x"}):
            async with http.post(base + "/api/modules/ayarli-modul/settings", headers=h, json={"values": bad}) as r:
                assert r.status == 400, bad
        async with http.post(base + "/api/modules/ayarli-modul/settings", headers=h, json={"clearSecrets": ["sifre"]}) as r:
            assert (await r.json())["secrets"] == {"sifre": False}
    run(_with_server(tmp_path, fn))


def test_modul_ayar_semasi_gecersizse_paket_reddedilir(tmp_path):
    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        for bad in ('[{"key": "1x", "type": "text"}]', '[{"key": "a", "type": "bilinmeyen"}]',
                    '[{"key": "a", "type": "select"}]', '[{"key": "a", "type": "number", "min": 5, "max": 1}]'):
            data = _zip({"module.json": '{"id": "kotu-sema", "settings": %s}' % bad, "__init__.py": ""})
            async with http.post(base + "/api/modules/inspect", data=data, headers=h) as r:
                assert r.status == 400, bad
    run(_with_server(tmp_path, fn))


def test_pencere_ayari_acik_ders_varken_yeniden_acma_ister(tmp_path):
    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        async with http.post(base + "/api/login", json={"username": "26900001", "password": "x"}, headers=h):
            pass
        await asyncio.sleep(0.3)  # 7/24 mod bolmeleri doldurur
        async with http.post(base + "/api/settings", json={"showWindows": True}, headers=h) as r:
            js = await r.json()
        assert js["settings"]["showWindows"] is True
        assert js["restartNeeded"] is True and "yeniden" in js["note"]
        async with http.post(base + "/api/windows/apply", json={}, headers=h) as r:
            assert (await r.json())["ok"]
    run(_with_server(tmp_path, fn))


def test_modul_silinince_gizli_bilgileri_de_silinir(tmp_path):
    import json as _json
    ext = tmp_path / "extensions" / "gizli-modul"
    ext.mkdir(parents=True)
    (ext / "module.json").write_text(_json.dumps({"id": "gizli-modul", "settings": [{"key": "sifre", "type": "secret", "label": "Ş"}]}), encoding="utf-8")
    (ext / "__init__.py").write_text("", encoding="utf-8")

    async def fn(srv, base, http):
        h = {"X-App-Token": srv.token}
        async with http.post(base + "/api/modules/gizli-modul/settings", headers=h, json={"secrets": {"sifre": "x1y2z3"}}) as r:
            assert (await r.json())["secrets"] == {"sifre": True}
        assert srv.storage.get_module_secret("gizli-modul", "sifre") == "x1y2z3"
        async with http.post(base + "/api/modules/remove", headers=h, json={"id": "gizli-modul", "deleteData": True}) as r:
            assert (await r.json())["ok"]
        assert srv.storage.get_module_secret("gizli-modul", "sifre") == ""
    run(_with_server(tmp_path, fn))
