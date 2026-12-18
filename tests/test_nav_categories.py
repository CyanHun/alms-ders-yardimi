"""Kisayol kategorileri (navGroups): API dogrulamasi ve kalicilik."""
import asyncio

import pytest

from desktop.app_server import AppServer
from test_app_server import _with_server


def run(coro):
    return asyncio.run(coro)


def grp(gid="g-abcd", name="Dersler", items=None, collapsed=False):
    return {"id": gid, "name": name, "collapsed": collapsed, "items": list(items or [])}


async def _post(http, base, srv, body):
    async with http.post(base + "/api/settings", json=body, headers={"X-App-Token": srv.token}) as r:
        return r.status, await r.json()


async def _state(http, base, srv):
    async with http.get(base + "/api/state", headers={"X-App-Token": srv.token}) as r:
        assert r.status == 200
        return await r.json()


def test_gecerli_kategoriler_kaydedilir_ve_normalize_edilir(tmp_path):
    async def fn(srv, base, http):
        st = await _state(http, base, srv)
        assert st["settings"]["navGroups"] == []

        groups = [grp("g-ders1", "  Okul   işleri ", ["dersler", "materyaller", "dersler"]),
                  grp("g-modul2", "Modüller", ["m-kyk-yemek"], collapsed=True),
                  grp("g-bos3", "Boş", [])]
        status, js = await _post(http, base, srv, {"navOrder": ["materyaller", "ozet"], "navGroups": groups})
        assert status == 200 and js["ok"]
        want = [grp("g-ders1", "Okul işleri", ["dersler", "materyaller"]),
                grp("g-modul2", "Modüller", ["m-kyk-yemek"], collapsed=True),
                grp("g-bos3", "Boş", [])]
        assert js["settings"]["navGroups"] == want
        assert js["settings"]["navOrder"] == ["materyaller", "ozet"]
        assert srv.nav_groups == want
        assert (await _state(http, base, srv))["settings"]["navGroups"] == want

        # Yalnizca navGroups gonderilince sira korunur; bos liste tum kategorileri siler
        status, js = await _post(http, base, srv, {"navGroups": [grp("g-tek4", "Tek", ["ozet"])]})
        assert status == 200
        assert js["settings"]["navOrder"] == ["materyaller", "ozet"]
        assert js["settings"]["navGroups"] == [grp("g-tek4", "Tek", ["ozet"])]
        status, js = await _post(http, base, srv, {"navGroups": []})
        assert status == 200 and js["settings"]["navGroups"] == []

        # Sinir degerler: 40 karakter ad ve 30 kategori kabul edilir
        many = [grp(f"g-k{i:03d}", f"K{i}") for i in range(30)]
        many[0]["name"] = "a" * 40
        status, js = await _post(http, base, srv, {"navGroups": many})
        assert status == 200 and len(js["settings"]["navGroups"]) == 30
    run(_with_server(tmp_path, fn))


GECERSIZ = [
    pytest.param("liste-degil", id="liste-degil"),
    pytest.param({"id": "g-abcd"}, id="nesne"),
    pytest.param([grp(f"g-k{i:03d}", f"K{i}") for i in range(31)], id="31-kategori"),
    pytest.param(["g-abcd"], id="oge-nesne-degil"),
    pytest.param([grp(gid="abcd")], id="onek-yok"),
    pytest.param([grp(gid="g-ab")], id="kimlik-kisa"),
    pytest.param([grp(gid="g-" + "a" * 25)], id="kimlik-uzun"),
    pytest.param([grp(gid="g-ABCD")], id="kimlik-buyuk-harf"),
    pytest.param([grp(gid=123)], id="kimlik-sayi"),
    pytest.param([grp("g-abcd", "A"), grp("g-abcd", "B")], id="kimlik-tekrar"),
    pytest.param([grp(name="")], id="ad-bos"),
    pytest.param([grp(name="   ")], id="ad-bosluk"),
    pytest.param([grp(name="a" * 41)], id="ad-41"),
    pytest.param([grp(name="kötü\x07ad")], id="ad-kontrol-karakteri"),
    pytest.param([grp(name="kötü\x85ad")], id="ad-c1-karakteri"),
    pytest.param([grp(name=None)], id="ad-yok"),
    pytest.param([grp("g-aaaa", "Okul"), grp("g-bbbb", "OKUL")], id="ad-tekrar-buyuk-kucuk"),
    pytest.param([grp("g-aaaa", "Okul"), grp("g-bbbb", " Okul ")], id="ad-tekrar-bosluk"),
    pytest.param([{**grp(), "collapsed": "evet"}], id="collapsed-metin"),
    pytest.param([{**grp(), "collapsed": 1}], id="collapsed-sayi"),
    pytest.param([{**grp(), "items": "dersler"}], id="items-metin"),
    pytest.param([grp(items=["bilinmeyen"])], id="items-bilinmeyen-gorunum"),
    pytest.param([grp(items=["m-A"])], id="items-modul-kimligi"),
    pytest.param([grp(items=[5])], id="items-sayi"),
    pytest.param([grp(items=["ozet"] * 501)], id="items-501"),
    pytest.param([grp("g-aaaa", "A", ["dersler"]), grp("g-bbbb", "B", ["dersler"])], id="iki-kategoride-ayni-kisayol"),
]


@pytest.mark.parametrize("bad", GECERSIZ)
def test_gecersiz_kategoriler_reddedilir_ve_durum_degismez(tmp_path, bad):
    async def fn(srv, base, http):
        good = [grp("g-iyi1", "İyi", ["dersler"])]
        status, _ = await _post(http, base, srv, {"navOrder": ["dersler"], "navGroups": good})
        assert status == 200
        saved = srv.storage.load_settings()

        status, js = await _post(http, base, srv, {"navOrder": ["ozet", "bolmeler"], "navGroups": bad})
        assert status == 400 and js["ok"] is False and js["error"]
        # Ne bellekte ne diskte degisiklik olmamali (navOrder dahil)
        assert srv.nav_groups == good
        assert srv.nav_order == ["dersler"]
        assert srv.storage.load_settings().get("navGroups") == saved.get("navGroups") == good
        assert srv.storage.load_settings().get("navOrder") == ["dersler"]
        st = await _state(http, base, srv)
        assert st["settings"]["navGroups"] == good and st["settings"]["navOrder"] == ["dersler"]
    run(_with_server(tmp_path, fn))


def test_kategoriler_yeniden_baslatmada_korunur(tmp_path):
    groups = [grp("g-kalici1", "Kalıcı", ["materyaller", "m-cyan-pdf"], collapsed=True),
              grp("g-kalici2", "Diğer", [])]

    async def kaydet(srv, base, http):
        status, _ = await _post(http, base, srv, {"navOrder": ["moduller", "ozet"], "navGroups": groups})
        assert status == 200
        assert srv.storage.load_settings()["navGroups"] == groups

    async def oku(srv, base, http):
        assert srv.nav_groups == groups
        assert srv.nav_order == ["moduller", "ozet"]
        st = await _state(http, base, srv)
        assert st["settings"]["navGroups"] == groups
        # Baska bir ayar degisikligi kategorileri silmemeli
        status, js = await _post(http, base, srv, {"theme": "amoled"})
        assert status == 200 and js["settings"]["navGroups"] == groups
        assert srv.storage.load_settings()["navGroups"] == groups

    run(_with_server(tmp_path, kaydet))
    run(_with_server(tmp_path, oku))


def test_bozuk_kayitli_kategoriler_bos_liste_olarak_yuklenir(tmp_path):
    async def boz(srv, base, http):
        st = srv.storage.load_settings()
        st["navGroups"] = [grp("g-aaaa", "Aynı", ["dersler"]), grp("g-bbbb", "aynı", [])]
        srv.storage.save_settings(st)

    async def oku(srv, base, http):
        assert srv.nav_groups == []
        assert (await _state(http, base, srv))["settings"]["navGroups"] == []
        status, js = await _post(http, base, srv, {"navGroups": [grp()]})
        assert status == 200 and js["settings"]["navGroups"] == [grp()]

    run(_with_server(tmp_path, boz))
    run(_with_server(tmp_path, oku))


def test_dogrulayici_dogrudan():
    out = AppServer._check_nav_groups([{"id": "g-x1y2", "name": "\tA  B\n", "items": ["ozet", "ozet"]}])
    assert out == [{"id": "g-x1y2", "name": "A B", "collapsed": False, "items": ["ozet"]}]
    with pytest.raises(ValueError):
        AppServer._check_nav_groups(None)
