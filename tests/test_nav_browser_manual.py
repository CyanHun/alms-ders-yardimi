"""Kisayol kategorileri icin gercek Edge (Playwright) uctan uca MANUEL testi.

pytest bunu toplamaz: test_ ile baslayan fonksiyon yok, __test__ = False ve her sey yalnizca
__main__ altinda baslar. Calistirma (depo kokunden):

    python tests/test_nav_browser_manual.py            # gorunur Edge penceresi
    python tests/test_nav_browser_manual.py --headless

Gecici bir klasorde demo sunucu kullanir; gercek hesap/ayar verilerine dokunmaz.
Gereksinim: pip install playwright  (Edge kanali icin Microsoft Edge kurulu olmali).
"""
import argparse
import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

__test__ = False  # pytest bu modulu test olarak toplamasin

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.dirname(HERE), HERE):
    if p not in sys.path:
        sys.path.insert(0, p)


async def _until(cond, what, timeout=8.0):
    """Sunucu tarafi durumunu (srv.nav_groups) bekler."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        await asyncio.sleep(0.1)
    raise AssertionError("Beklenen durum olusmadi: " + what)


def _group(srv, name):
    return next((g for g in srv.nav_groups if g["name"] == name), None)


async def _menu(page, target, label):
    """Hedefe sag tiklar ve baglam menusunden etiketi iceren ogeyi secer."""
    if target is None:  # bos alan: dogrudan kisayol rayina contextmenu
        await page.locator("#nav-scroll").dispatch_event("contextmenu")
    else:
        await target.click(button="right")
    menu = page.locator("#nav-menu")
    await menu.wait_for(state="visible")
    await menu.locator("button", has_text=label).first.click()
    await menu.wait_for(state="hidden")


async def _name_dialog(page, value):
    dlg = page.locator("#cat-dialog")
    await dlg.wait_for(state="visible")
    await page.fill("#cat-name", value)
    await page.click("#cat-yes")


def _cat(page, name):
    return page.locator(".nav-cat", has=page.locator(".nav-cat-name", has_text=name))


async def senaryo(srv, base, http, headless):
    from playwright.async_api import async_playwright, expect

    # Demo giris: gercek kimlik bilgisi yok, yalnizca demo istemcisinin bellegi
    srv.engine.client.username = "demo"
    srv.engine.client.password = "demo"

    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="msedge", headless=headless, slow_mo=0 if headless else 120)
        page = await browser.new_page(viewport={"width": 1280, "height": 860})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            await page.goto(srv.url)
            await expect(page.locator("#app-view")).to_be_visible(timeout=15000)
            rail = page.locator("#nav-scroll")
            await expect(rail.locator(".nav-cat")).to_have_count(0)
            print("1) Uygulama acildi, kategori yok")

            # --- Olustur (bos alana sag tik -> Kategori ekle)
            await _menu(page, None, "Kategori ekle")
            await _name_dialog(page, "  Okul   İşleri ")
            await expect(_cat(page, "Okul İşleri")).to_have_count(1)
            await _until(lambda: _group(srv, "Okul İşleri") is not None, "kategori olusturuldu")
            assert _group(srv, "Okul İşleri")["items"] == []
            print("2) Kategori olusturuldu")

            # --- Ayni ad (buyuk/kucuk harf farkli) reddedilir
            await _menu(page, None, "Kategori ekle")
            await _name_dialog(page, "okul işleri")
            await expect(page.locator("#cat-err")).to_be_visible()
            await expect(page.locator("#cat-dialog")).to_be_visible()
            await page.click("#cat-no")
            await expect(page.locator("#cat-dialog")).to_be_hidden()
            assert len(srv.nav_groups) == 1
            print("3) Ayni adla ikinci kategori engellendi")

            # --- Tasi (kisayola sag tik -> “Okul İşleri” kategorisine tasi)
            dersler = rail.locator('a.nav[data-view="dersler"]')
            await _menu(page, dersler, "Okul İşleri")
            okul = _cat(page, "Okul İşleri")
            await expect(okul.locator('.nav-cat-body a.nav[data-view="dersler"]')).to_have_count(1)
            await expect(okul.locator(".nav-cat-count")).to_have_text("1")
            await _until(lambda: _group(srv, "Okul İşleri")["items"] == ["dersler"], "dersler tasindi")
            print("4) Dersler kategoriye tasindi")

            # --- Yeni kategoriye tasi
            await _menu(page, rail.locator('a.nav[data-view="materyaller"]'), "Yeni kategoriye")
            await _name_dialog(page, "Dosyalar")
            dosya = _cat(page, "Dosyalar")
            await expect(dosya.locator('a.nav[data-view="materyaller"]')).to_have_count(1)
            await _until(lambda: (_group(srv, "Dosyalar") or {}).get("items") == ["materyaller"], "yeni kategoriye tasindi")
            print("5) Materyaller yeni kategoriye tasindi")

            # --- Kategoriler arasi tasi
            await _menu(page, rail.locator('a.nav[data-view="dersler"]'), "Dosyalar")
            await _until(lambda: _group(srv, "Dosyalar")["items"] == ["materyaller", "dersler"]
                         and _group(srv, "Okul İşleri")["items"] == [], "kategoriler arasi tasima")
            await expect(okul.locator(".nav-cat-count")).to_have_text("0")
            await expect(dosya.locator(".nav-cat-count")).to_have_text("2")
            print("6) Dersler diger kategoriye tasindi")

            # --- Yeniden adlandir (baslik sag tik)
            await _menu(page, okul.locator(".nav-cat-head"), "Yeniden adlandır")
            await expect(page.locator("#cat-name")).to_have_value("Okul İşleri")
            await _name_dialog(page, "Okul")
            await expect(_cat(page, "Okul")).to_have_count(1)
            await _until(lambda: _group(srv, "Okul") is not None and _group(srv, "Okul İşleri") is None, "yeniden adlandirildi")
            print("7) Kategori yeniden adlandirildi")

            # --- Kapat / ac (basliga sol tik)
            head = dosya.locator(".nav-cat-head")
            await head.click()
            await expect(dosya).to_have_class("nav-cat closed")
            await expect(dosya.locator(".nav-cat-body")).to_be_hidden()
            await expect(head).to_have_attribute("aria-expanded", "false")
            await _until(lambda: _group(srv, "Dosyalar")["collapsed"] is True, "kapandi")
            print("8) Kategori kapatildi")

            # --- Kalicilik: yenileyince durum korunur
            await page.reload()
            await expect(page.locator("#app-view")).to_be_visible(timeout=15000)
            dosya = _cat(page, "Dosyalar")
            await expect(dosya).to_have_class("nav-cat closed")
            await expect(dosya.locator(".nav-cat-count")).to_have_text("2")
            await expect(_cat(page, "Okul")).to_have_count(1)
            stored = srv.storage.load_settings()["navGroups"]
            assert [g["name"] for g in stored] == ["Okul", "Dosyalar"], stored
            print("9) Yenileme sonrasi kategoriler ve kapali durum korundu")

            head = dosya.locator(".nav-cat-head")
            await head.click()
            await expect(dosya).to_have_class("nav-cat")
            await expect(dosya.locator(".nav-cat-body")).to_be_visible()
            await expect(head).to_have_attribute("aria-expanded", "true")
            await _until(lambda: _group(srv, "Dosyalar")["collapsed"] is False, "acildi")
            print("10) Kategori acildi")

            # --- Kategoriden cikar
            await _menu(page, dosya.locator('a.nav[data-view="dersler"]'), "Kategoriden çıkar")
            await _until(lambda: _group(srv, "Dosyalar")["items"] == ["materyaller"], "kategoriden cikarildi")
            await expect(rail.locator(':scope > a.nav[data-view="dersler"]')).to_have_count(1)
            print("11) Dersler kategoriden cikarildi")

            # --- Sil: once vazgec, sonra onayla; kisayollar korunur
            await _menu(page, dosya.locator(".nav-cat-head"), "Sil")
            await expect(page.locator("#confirm")).to_be_visible()
            await page.locator("#confirm button[value=no]").click()
            await expect(page.locator("#confirm")).to_be_hidden()
            assert _group(srv, "Dosyalar") is not None
            await _menu(page, dosya.locator(".nav-cat-head"), "Sil")
            await page.click("#confirm-yes")
            await expect(_cat(page, "Dosyalar")).to_have_count(0)
            await _until(lambda: _group(srv, "Dosyalar") is None, "silindi")
            await expect(rail.locator(':scope > a.nav[data-view="materyaller"]')).to_have_count(1)
            print("12) Kategori silindi, kisayol korundu")

            await _menu(page, _cat(page, "Okul").locator(".nav-cat-head"), "Sil")
            await page.click("#confirm-yes")
            await expect(rail.locator(".nav-cat")).to_have_count(0)
            await _until(lambda: srv.nav_groups == [], "tum kategoriler silindi")
            for v in ("ozet", "bolmeler", "dersler", "materyaller", "moduller"):
                await expect(rail.locator(f'a.nav[data-view="{v}"]')).to_have_count(1)
            assert srv.storage.load_settings()["navGroups"] == []
            print("13) Tum kategoriler silindi, cekirdek kisayollar yerinde")

            assert not errors, "Sayfa hatalari: " + "; ".join(errors)
        finally:
            await browser.close()


async def main(headless):
    from test_app_server import _with_server

    with tempfile.TemporaryDirectory(prefix="cyan-nav-e2e-", ignore_cleanup_errors=True) as tmp:
        await _with_server(Path(tmp), lambda srv, base, http: senaryo(srv, base, http, headless))
    print("TAMAM: kategori uctan uca testi gecti")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--headless", action="store_true", help="Edge penceresini gostermeden calistir")
    asyncio.run(main(ap.parse_args().headless))
