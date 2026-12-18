import asyncio
import html
import re
import time

import aiohttp
from aiohttp import web


CITIES = """Adana Adıyaman Afyonkarahisar Ağrı Aksaray Amasya Ankara Antalya Ardahan Artvin Aydın Balıkesir Bartın Batman Bayburt Bilecik Bingöl Bitlis Bolu Burdur Bursa Çanakkale Çankırı Çorum Denizli Diyarbakır Düzce Edirne Elazığ Erzincan Erzurum Eskişehir Gaziantep Giresun Gümüşhane Hakkari Hatay Iğdır Isparta İstanbul İzmir Kahramanmaraş Karabük Karaman Kars Kastamonu Kayseri Kırıkkale Kırklareli Kırşehir Kilis Kocaeli Konya Kütahya Malatya Manisa Mardin Mersin Muğla Muş Nevşehir Niğde Ordu Osmaniye Rize Sakarya Samsun Siirt Sinop Sivas Şanlıurfa Şırnak Tekirdağ Tokat Trabzon Tunceli Uşak Van Yalova Yozgat Zonguldak""".split()


def source(city):
    if city not in CITIES:
        raise ValueError("Listeden bir il seçin.")
    slug = city.replace("İ", "i").lower().translate(str.maketrans("çğıöşü", "cgiosu"))
    return "https://kykyemek.org/" + slug + "/"


def parse_menu(page):
    days = {}
    parts = re.split(r'data-date="(\d{4}-\d\d-\d\d)"', page)
    for date, block in zip(parts[1::2], parts[2::2]):
        meals = {}
        for part in block.split('class="day__meal"')[1:]:
            title, _, foods = part.partition("<ul>")
            key = "morning" if "Kahvaltı" in title else "evening" if "Akşam" in title else None
            if key:
                items = re.findall(r"<li>(.*?)</li>", foods.partition("</ul>")[0], re.S)
                if items:
                    meals[key] = [html.unescape(re.sub("<[^>]+>", "", i)).strip()[:160] for i in items[:24]]
        if meals:
            days[date] = meals
    return days


async def download(city):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=14)) as session:
        async with session.get(source(city), allow_redirects=False) as response:
            if response.status != 200:
                raise ValueError("Menü kaynağı yanıt vermedi.")
            page = await response.text()
    days = parse_menu(page)
    if not days:
        raise ValueError("Menü yayımlanmamış.")
    return days


def setup(ctx):
    lock = asyncio.Lock()

    async def cities(request):
        return web.json_response(dict(cities=CITIES, selected=ctx.load_settings().get("city")))

    async def menu(request):
        body = await request.json()
        city = body.get("city")
        url = source(city)
        async with lock:
            data = ctx.load_settings()
            cache = data.setdefault("cache", {})
            entry = cache.get(city, {})
            warning = ""
            age = time.time() - entry.get("time", 0)
            if age > 21600 or (body.get("refresh") and age > 30):
                try:
                    days = await download(city)
                    entry = cache[city] = dict(time=int(time.time()), days=days)
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                    warning = "Kaynağa ulaşılamadı veya menü yayımlanmadı."
                    if entry:
                        warning += " Kayıtlı liste gösteriliyor."
            data["city"] = city
            ctx.save_settings(data)
        return web.json_response(dict(source=url, warning=warning, **entry))

    ctx.add_route("GET", "/cities", cities)
    ctx.add_route("POST", "/menu", menu)
