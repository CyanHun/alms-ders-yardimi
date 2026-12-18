"""GSB Pulse modulu: sayfa ayristirma ve sahte yerel bir portala karsi giris / diger cihaz / cikis akislari."""
import asyncio
import importlib.util
import os
import sys

import pytest
from aiohttp import web

HERE = os.path.dirname(os.path.abspath(__file__))
MOD_DIR = os.path.join(HERE, "..", "moduller", "gsb-pulse")


def _load():
    spec = importlib.util.spec_from_file_location("cyan_ext_gsb_pulse", os.path.join(MOD_DIR, "__init__.py"),
                                                  submodule_search_locations=[MOD_DIR])
    pkg = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = pkg
    spec.loader.exec_module(pkg)
    return pkg, sys.modules[spec.name + ".portal"] if (spec.name + ".portal") in sys.modules else importlib.import_module(spec.name + ".portal")


pkg, portal = _load()

INDEX_EN = """<?xml version='1.0' encoding='UTF-8' ?>
<html xmlns="http://www.w3.org/1999/xhtml"><body>
<span class="myinfo">TEST KULLANICI</span>
<form id="mainPanel:kota" method="post" action="/index.html">
<table>
  <tr><td>Session Time:</td><td>0 Day 1 h 12 m 5 s</td></tr>
  <tr><td>Login Time:</td><td>16/12/2026 00:23:35</td></tr>
</table>
<table>
  <tr><td>Package Type:</td><td>Social Media</td></tr>
  <tr><td>Total Quota (MB):</td><td>5120.0</td></tr>
  <tr><td>Total Remaining Quota (MB):</td><td>4556.14</td></tr>
  <tr><td>Remaining Quota Time:</td><td>15 Day 23 h 36 m 24 s</td></tr>
</table>
<table>
  <tr><td>Package Type:</td><td>Total</td></tr>
  <tr><td>Total Quota (MB):</td><td>32768.0</td></tr>
  <tr><td>Total Remaining Quota (MB):</td><td>20581.72</td></tr>
  <tr><td>Start Date:</td><td>01.12.2026</td></tr>
  <tr><td>Expiration Date:</td><td>31.12.2026</td></tr>
  <tr><td>Remaining Quota Time:</td><td>15 Day 23 h 36 m 24 s</td></tr>
</table>
<input type="hidden" name="javax.faces.ViewState" value="12345:67890" />
</form>
<form id="servisUpdateForm" name="servisUpdateForm" method="post" action="/index.html">
  <button id="servisUpdateForm:j_idt127" name="servisUpdateForm:j_idt127" type="submit"><span>End Session</span></button>
  <input type="hidden" name="javax.faces.ViewState" value="12345:67890" />
</form>
<span class="myinfosmall">4.0.5 - 2026-12-11T17:37:10Z</span>
</body></html>"""

INDEX_TR = """<html><body>
<span class="myinfo">AYSE YILMAZ</span>
<form id="mainPanel:kota" method="post" action="/index.html"><table>
  <tr><td>Oturum Süresi:</td><td>0 Gün 0 s 45 dk 10 sn</td></tr>
  <tr><td>Paket Tipi:</td><td>Toplam</td></tr>
  <tr><td>Toplam Kota (MB):</td><td>32.768,00</td></tr>
  <tr><td>Toplam Kalan Kota (MB):</td><td>16.384,50</td></tr>
  <tr><td>Kalan Kota Zamanı:</td><td>10 Gün 12 s 0 dk 0 sn</td></tr>
</table></form>
<form id="servisUpdateForm" name="servisUpdateForm" method="post" action="/index.html">
  <button id="servisUpdateForm:j_idt127" type="submit"><span>Oturumu Sonlandır</span></button>
  <input type="hidden" name="javax.faces.ViewState" value="TRSTATE:99" />
</form></body></html>"""

MAX_DEVICE = """<html><head><title>Maksimum Cihaz Hakkı Dolu</title></head><body>
<p>Maksimum giriş sayısına ulaştınız.</p>
<table><tr><td>Aktif Oturum IP: 10.22.4.18</td><td>Giriş: 16/12/2026 00:01</td></tr></table>
<form id="maxForm" name="maxForm" method="post" action="/maksimumCihazHakkiDolu.html">
  <input type="hidden" name="maxForm" value="maxForm" />
  <input type="hidden" name="javax.faces.ViewState" value="KICK_VS_999" />
  <button id="maxForm:j_idt45" name="maxForm:j_idt45" onclick="PrimeFaces.ab({s:'maxForm:j_idt45'});return false;"><span>Sonlandır</span></button>
</form></body></html>"""

LOGIN = """<html><head><script src="/javax.faces.resource/captcha/captcha.js.html"></script></head><body>
<form name="f" action="/j_spring_security_check" method="POST">
<input type="text" name="j_username" /><input type="password" name="j_password" />
<input type="hidden" name="javax.faces.ViewState" value="LOGINVS" /></form></body></html>"""


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- saf ayristirma
def test_ingilizce_ve_turkce_kota_sayfasi():
    st = portal.parse_index_page(INDEX_EN)
    assert st.authenticated and st.owner == "TEST KULLANICI" and st.version == "4.0.5 - 2026-12-11T17:37:10Z"
    assert st.session_seconds == 3600 + 12 * 60 + 5 and len(st.packages) == 2
    p, so = st.primary(), st.social()
    assert (p.total_mb, round(p.remaining_mb, 2), so.remaining_mb) == (32768.0, 20581.72, 4556.14)
    assert p.daily_budget_mb > 1000 and p.end_date == "31.12.2026"
    tr = portal.parse_index_page(INDEX_TR).primary()
    assert (tr.total_mb, tr.remaining_mb, round(tr.percent_remaining, 1)) == (32768.0, 16384.5, 50.0)
    assert portal.find_end_session(INDEX_TR)[2:] == ("servisUpdateForm:j_idt127", "TRSTATE:99")


def test_giris_sayfasi_oturum_degil_ve_captcha_yanlis_alarmi():
    assert not portal.parse_index_page(LOGIN).authenticated
    assert portal.page_has_login_form(LOGIN) and not portal.page_has_captcha(LOGIN)  # kullanilmayan betik sayilmaz
    assert portal.page_has_captcha("<body><div>Lütfen güvenlik kodu girin</div></body>")
    assert portal.extract_view_state(LOGIN) == "LOGINVS"


def test_sayi_ve_sure_ayristirma():
    assert portal.parse_number("32.768,00") == 32768.0 and portal.parse_number("4556.14") == 4556.14
    assert portal.parse_number("1,5 GB") == 1536.0 and portal.parse_number("abc") is None and portal.parse_number("-3") is None
    assert portal.parse_duration_seconds("15 Gün 23 s 36 dk 24 sn") == 15 * 86400 + 23 * 3600 + 36 * 60 + 24
    assert portal.parse_duration_seconds("0 Day 2 h 15 m 40 s") == 2 * 3600 + 15 * 60 + 40
    assert portal.parse_duration_seconds("01:15:30") == 4530 and portal.parse_duration_seconds("") == 0


def test_maksimum_cihaz_formu_ve_diger_cihaz_istegi():
    assert portal.looks_like_max_device(MAX_DEVICE, "/maksimumCihazHakkiDolu.html")
    p = portal.parse_max_device(MAX_DEVICE, None, "https://wifi.gsb.gov.tr/maksimumCihazHakkiDolu.html")
    assert p.source_id == "maxForm:j_idt45" and p.view_state == "KICK_VS_999" and "10.22.4.18" in p.summary
    data = portal.kick_payload(p)
    assert data["javax.faces.partial.ajax"] == "true" and data["javax.faces.source"] == "maxForm:j_idt45"
    assert data["javax.faces.ViewState"] == "KICK_VS_999" and data["maxForm"] == "maxForm"
    assert portal.same_host("https://wifi.gsb.gov.tr/x") and not portal.same_host("https://evil.example/x")
    assert not portal.same_host("http://wifi.gsb.gov.tr/x")  # https zorunlu


def test_harici_adrese_istek_atilmaz():
    async def fn():
        c = portal.GsbClient()
        async with c._new_session() as s:
            with pytest.raises(ValueError):
                await c._req(s, "GET", "https://evil.example/")
    run(fn())


# ---------------------------------------------------------------- sahte portala karsi akislar
class FakePortal:
    """wifi.gsb.gov.tr'nin giris / kota / maksimum cihaz davranisini taklit eden yerel sunucu (http, sadece test)."""

    def __init__(self, other_device=False, captcha=False, redirect_out=False):
        self.other_device, self.captcha, self.redirect_out = other_device, captcha, redirect_out
        self.logged = set()
        self.kicked = False
        self.posts = []

    def app(self):
        a = web.Application()
        a.router.add_get("/login.html", self.login_page)
        a.router.add_post("/j_spring_security_check", self.check)
        a.router.add_get("/index.html", self.index)
        a.router.add_get("/", self.index)
        a.router.add_get("/maksimumCihazHakkiDolu.html", self.maxpage)
        a.router.add_post("/maksimumCihazHakkiDolu.html", self.kick)
        a.router.add_post("/index.html", self.end)
        return a

    async def login_page(self, r):
        return web.Response(text=(LOGIN.replace("</form>", "</form><p>güvenlik kodu</p>") if self.captcha else LOGIN), content_type="text/html")

    def _sid(self, r):
        return r.cookies.get("SID")

    async def check(self, r):
        d = await r.post()
        self.posts.append(dict(d))
        if self.redirect_out:
            raise web.HTTPFound("https://evil.example/steal")
        if d.get("j_username") != "12345678901" or d.get("j_password") != "dogru":
            raise web.HTTPFound("/login.html?error=true")
        if self.other_device and not self.kicked:
            resp = web.HTTPFound("/maksimumCihazHakkiDolu.html")
        else:
            resp = web.HTTPFound("/index.html")
            resp.set_cookie("SID", "ok")
        raise resp

    async def maxpage(self, r):
        return web.Response(text=MAX_DEVICE, content_type="text/html")

    async def kick(self, r):
        d = await r.post()
        assert d["javax.faces.source"] == "maxForm:j_idt45" and d["javax.faces.ViewState"] == "KICK_VS_999"
        self.kicked = True
        return web.Response(text='<?xml version="1.0"?><partial-response><redirect url="/login.html"/></partial-response>', content_type="text/xml")

    async def index(self, r):
        if self._sid(r):
            return web.Response(text=INDEX_EN, content_type="text/html")
        return web.Response(text=LOGIN, content_type="text/html")

    async def end(self, r):
        d = await r.post()
        assert d["javax.faces.source"] == "servisUpdateForm:j_idt127"
        resp = web.Response(text="<partial-response><redirect url='/login.html'/></partial-response>", content_type="text/xml")
        resp.del_cookie("SID")
        return resp


async def _with_portal(fake, fn):
    from aiohttp.test_utils import TestServer
    srv = TestServer(fake.app())
    await srv.start_server()
    try:
        client = portal.GsbClient(base_url=f"http://127.0.0.1:{srv.port}")
        return await fn(client)
    finally:
        await srv.close()


def test_giris_basarili_yanlis_sifre_ve_durum():
    fake = FakePortal()

    async def fn(c):
        bad = await c.login("12345678901", "yanlis", "ask", 2)
        assert bad.status == "invalid_credentials"
        ok = await c.login("12345678901", "dogru", "ask", 2)
        assert ok.status == "connected" and ok.status_info.owner == "TEST KULLANICI"
        assert fake.posts[-1]["j_username"] == "12345678901" and fake.posts[-1]["javax.faces.ViewState"] == "LOGINVS"
        empty = await c.login("", "", "ask", 1)
        assert empty.status == "invalid_credentials"
    run(_with_portal(fake, fn))


def test_diger_cihaz_politikalari():
    async def never(c):
        r = await c.login("12345678901", "dogru", "never", 2)
        assert r.status == "other_device" and "10.22.4.18" in r.summary

    async def ask(c):
        r = await c.login("12345678901", "dogru", "ask", 2)
        assert r.status == "needs_confirmation" and r.pending is not None
        res = await c.confirm_kick("12345678901", "dogru", r.pending)
        assert res.status == "connected" and res.kicked

    async def auto(c):
        r = await c.login("12345678901", "dogru", "auto", 3)
        assert r.status == "connected" and r.kicked
    for policy, fn in (("never", never), ("ask", ask), ("auto", auto)):
        fake = FakePortal(other_device=True)
        run(_with_portal(fake, fn))
        assert fake.kicked == (policy != "never")


def test_captcha_asilmaz_ve_harici_yonlendirme_durdurulur():
    async def captcha(c):
        r = await c.login("12345678901", "dogru", "ask", 2)
        assert r.status == "captcha_required"
    run(_with_portal(FakePortal(captcha=True), captcha))

    fake = FakePortal(redirect_out=True)

    async def redirect(c):
        r = await c.login("12345678901", "dogru", "ask", 2)
        assert r.status == "error" and "dış adrese" in r.message
    run(_with_portal(fake, redirect))


def test_cikis_ve_ulasilamayan_portal():
    async def fn(c):
        await c.login("12345678901", "dogru", "ask", 2)
        ok, msg = await c.end_session()
        assert ok
        st = await c.fetch_status()
        assert st.reachable and not st.authenticated
    run(_with_portal(FakePortal(), fn))

    async def down():
        c = portal.GsbClient(base_url="http://127.0.0.1:9")
        st = await c.fetch_status(timeout=1.0)
        assert not st.reachable and st.error
    run(down())


# ---------------------------------------------------------------- gecmis
def test_kota_gecmisi(tmp_path):
    h = pkg.History(str(tmp_path / "g.json"))
    st = portal.parse_index_page(INDEX_EN)
    t0 = 1_800_000_000
    h.add(st, now=t0)
    h.add(st, now=t0 + 60)                       # ayni deger, 10 dakikadan sik: yazilmaz
    assert len(h.rows) == 1
    st.packages[1].remaining_mb -= 500
    h.add(st, now=t0 + 120)
    assert len(h.rows) == 2 and pkg.History(str(tmp_path / "g.json")).rows == h.rows
    assert pkg.mask_tc("12345678901") == "123••••••01" and pkg.mask_tc("") == ""


def test_daily_report_handles_renewal_and_missing_social(tmp_path):
    import time
    h = pkg.History(str(tmp_path / "g.json"))
    t = time.mktime((2026, 12, 16, 12, 0, 0, 0, 0, -1))
    h.rows = [[t-86400, 900, 1000, None], [t, 700, 1000, 90], [t+1, 600, 1000, 70],
              [t+2, 1000, 1000, 100], [t+3, 980, 1000, None]]
    today, yesterday = h.daily(now=t+4)
    assert today == dict(date="2026-12-16", used=120, social=20, reset=True)
    assert yesterday["used"] is None
    assert h.today_used_mb(t+4) is None
