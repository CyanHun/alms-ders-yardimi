"""KYK Yemek modulu arayuzu icin gercek Edge (Playwright) uctan uca MANUEL testi.

pytest bunu toplamaz (dosya adi test_ ile baslamaz, __test__ = False). Calistirma (depo kokunden):

    python tests/manual_menu_ui.py            # headless Edge
    python tests/manual_menu_ui.py --headed   # gorunur Edge penceresi

Gecici bir klasorde izole demo sunucu kullanir; gercek hesap/ayar verilerine dokunmaz.
Il geneli menu CANLI olarak kykyurtmenu.com'dan alinir; internet baglantisi gerekir.
Gereksinim: pip install playwright  (Edge kanali icin Microsoft Edge kurulu olmali).
"""
import argparse
import asyncio
import os
import sys
import tempfile
from pathlib import Path

__test__ = False  # pytest bu modulu test olarak toplamasin

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.dirname(HERE), HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

CITY = "Nevşehir"
OTHER = "Niğde"
DAY = "2026-12-18"
DAY_TR = "18.12.2026"
DORM = "Ürgüp Başhisar Öğrenci Yurdu (Erkek)"
SOUP = "Mercimek Çorba / Düğün Çorba"
PICKLE = "Turşu"
LOCAL_ITEM = "Yerel Test Öğesi E2E-9471"
LIVE = 30000  # canli kaynak icin bekleme (ms)


async def _after_content(locator):
    """.foreign h2::after icerigini (il geneli etiketi) dondurur. Async Locator alir (handle/coroutine degil)."""
    await locator.wait_for(state="visible")
    return await locator.evaluate("h => getComputedStyle(h, '::after').content")


async def senaryo(srv, headless):
    from playwright.async_api import async_playwright, expect

    # Demo giris: gercek kimlik bilgisi yok, yalnizca demo istemcisinin bellegi
    srv.engine.client.username = "demo"
    srv.engine.client.password = "demo"

    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="msedge", headless=headless, slow_mo=0 if headless else 120)
        page = await browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            await page.goto(srv.url)
            app = page.locator("#app-view")
            await expect(app).to_be_visible(timeout=15000)
            await app.locator('[data-view="m-kyk-yemek"]').first.click()
            await expect(page.locator("#module-frame")).to_be_visible()
            print("1) KYK Yemek modulu acildi")

            f = page.frame_locator("#module-frame")
            city, day = f.locator("#city"), f.locator("#day")
            await expect(f.locator("#city option")).to_have_count(82, timeout=15000)  # "Il sec" + 81 il
            await expect(f.locator("#empty")).to_be_visible()

            # --- Klavye ile il arama: N -> Nevsehir, N -> Nigde, N -> Nevsehir
            await city.focus()
            await city.press("n")
            await expect(city).to_have_value(CITY)
            await city.press("n")
            await expect(city).to_have_value(OTHER)
            await city.press("n")
            await expect(city).to_have_value(CITY)
            print("2) N tusu ile Nevşehir <-> Niğde arasinda gecildi")

            # --- Nevsehir acikca secili, tarih 2026-12-18
            await city.select_option(CITY)
            await day.fill(DAY)
            await expect(day).to_have_value(DAY)
            await expect(f.locator("#kind")).to_have_text("İl geneli menü")
            await expect(f.locator("#place")).to_contain_text(CITY)
            await expect(f.locator("#dormView")).to_be_hidden()
            box = f.locator("#cityBox")
            await expect(box).to_be_visible()
            print("3) Nevşehir ve 2026-12-18 secildi")

            # --- Canli il menusu
            meals = f.locator("#cityMeals")
            await expect(meals.locator(".item", has_text=SOUP)).to_have_count(1, timeout=LIVE)
            await expect(meals.locator(".item", has_text=PICKLE).first).to_be_visible(timeout=LIVE)
            source = f.locator("#citySource")
            await expect(source).to_contain_text("İl geneli (" + CITY + ")")
            await expect(source).to_contain_text(DAY_TR)
            await expect(f.locator("#cityBanner")).to_contain_text("İl geneli menü.")
            await expect(f.locator("#err")).to_have_text("")
            print("4) Canli menu: " + SOUP + " ve " + PICKLE + " gorundu")

            # --- Yurt secili, yerel kayit yok: il menusu otomatik ve ayri etiketli
            await f.locator("#dorm").select_option(DORM)
            await expect(f.locator("#kind")).to_have_text("Yurt menüsü · yerel kayıt")
            await expect(f.locator("#place")).to_have_text(CITY + " · " + DORM)
            await expect(f.locator("#dormView")).to_be_visible()
            await expect(f.locator("#dormMeals")).to_contain_text("Bu tarih için yerel kayıt yok.")
            await expect(f.locator("#dormSource")).to_contain_text("Yerel kayıt yok · " + DORM)
            await expect(box).to_be_visible()
            banner = f.locator("#cityBanner")
            await expect(banner).to_have_class("banner strong")
            await expect(banner).to_contain_text("Bu yurt verisi değildir.")
            await expect(banner).to_contain_text("otomatik gösteriliyor")
            await expect(banner).to_contain_text(CITY + " il geneli kaynağıdır")
            await expect(banner.locator("strong", has_text=DORM)).to_have_count(1)
            await expect(f.locator("#toggleCity")).to_be_hidden()
            await expect(meals.locator(".item", has_text=SOUP)).to_have_count(1, timeout=LIVE)
            await expect(meals.locator(".item", has_text=PICKLE).first).to_be_visible()
            await expect(meals).to_have_class("two foreign")
            label = await _after_content(meals.locator("h2").first)
            assert "il geneli" in label, "il geneli etiketi yok: " + repr(label)
            # Il menusu yurt gorunumunun icinde degil, ayri bolumde
            assert await f.locator("#dormView #cityMeals").count() == 0
            assert await f.locator("#dormMeals .item", has_text=SOUP).count() == 0
            print("5) Yurt secili: il menusu otomatik, ayri ve 'Bu yurt verisi değildir' etiketiyle gosterildi")

            # --- Yurda yerel kayit eklenince il menusu gizlenir; istenince karsilastirma olarak gosterilir
            await f.locator("#edMorning").fill("Yerel Test İçeceği E2E-9471\n" + LOCAL_ITEM)
            await f.locator("#save").click()
            await expect(f.locator("#edState")).to_have_text("Kaydedildi ✓")
            await expect(f.locator("#dormMeals .item", has_text=LOCAL_ITEM)).to_have_count(1)
            await expect(box).to_be_hidden()
            toggle = f.locator("#toggleCity")
            await expect(toggle).to_be_visible()
            await expect(toggle).to_have_text("İl geneli menüyü ayrıca göster (" + CITY + ")")
            await toggle.click()
            await expect(toggle).to_have_attribute("aria-expanded", "true")
            await expect(box).to_be_visible()
            await expect(banner).to_contain_text("Bu yurt verisi değildir.")
            await expect(banner).to_contain_text("Yalnızca karşılaştırma için gösterilir.")
            await expect(meals.locator(".item", has_text=SOUP)).to_have_count(1, timeout=LIVE)
            await expect(meals.locator(".item", has_text=PICKLE).first).to_be_visible()
            assert await f.locator("#cityMeals .item", has_text=LOCAL_ITEM).count() == 0
            print("6) Yerel kayit varken il menusu yalnizca istenince, ayri etiketle gosterildi")

            await expect(f.locator("#err")).to_have_text("")
            assert not errors, "Sayfa hatalari: " + "; ".join(errors)
        finally:
            await browser.close()


async def main(headless):
    from test_app_server import _with_server
    from test_student_modules import prepare

    with tempfile.TemporaryDirectory(prefix="cyan-menu-e2e-", ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        prepare(folder)
        await _with_server(folder, lambda srv, base, http: senaryo(srv, headless))
    print("TAMAM: KYK Yemek arayuz testi gecti")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--headed", action="store_true", help="Edge penceresini goster")
    asyncio.run(main(not ap.parse_args().headed))
