import asyncio
import datetime
import html
import re
import time
import unicodedata

import aiohttp
from aiohttp import web


CITIES = """Adana Adıyaman Afyonkarahisar Ağrı Aksaray Amasya Ankara Antalya Ardahan Artvin Aydın Balıkesir Bartın Batman Bayburt Bilecik Bingöl Bitlis Bolu Burdur Bursa Çanakkale Çankırı Çorum Denizli Diyarbakır Düzce Edirne Elazığ Erzincan Erzurum Eskişehir Gaziantep Giresun Gümüşhane Hakkari Hatay Iğdır Isparta İstanbul İzmir Kahramanmaraş Karabük Karaman Kars Kastamonu Kayseri Kırıkkale Kırklareli Kırşehir Kilis Kocaeli Konya Kütahya Malatya Manisa Mardin Mersin Muğla Muş Nevşehir Niğde Ordu Osmaniye Rize Sakarya Samsun Siirt Sinop Sivas Şanlıurfa Şırnak Tekirdağ Tokat Trabzon Tunceli Uşak Van Yalova Yozgat Zonguldak""".split()

# Hazır yurt adları. Kullanıcılar her il için kendi yurt adlarını da ekleyebilir.
DORMS = {
    "Nevşehir": ["Ürgüp Başhisar Öğrenci Yurdu (Erkek)"],
}

MEALS = ("morning", "evening")
MEAL_NAMES = {
    "kahvalti": "morning", "sabah": "morning", "sabah kahvaltisi": "morning",
    "aksam": "evening", "aksam yemegi": "evening",
}
MAX_ITEMS = 24
MAX_ITEM_LEN = 160
MAX_NAME = 80
MAX_CUSTOM = 30
MAX_DAYS = 400
MAX_IMPORT_DAYS = 62
MAX_IMPORT_TEXT = 60000
DATE_LINE = re.compile(
    r"(?:(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})[./](\d{1,2})[./](\d{4}))(?:\s+[^\W\d_]+)?\s*:?"
)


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


def clean(text):
    text = unicodedata.normalize("NFC", str(text))
    text = "".join(c for c in text if unicodedata.category(c)[0] != "C" or c in "\t ")
    return " ".join(text.split())


def fold(text):
    text = text.replace("I", "ı").replace("İ", "i").lower()
    return " ".join(text.translate(str.maketrans("çğıöşü", "cgiosu")).split())


def check_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        raise ValueError("Tarih YYYY-AA-GG biçiminde olmalı.")
    try:
        day = datetime.date.fromisoformat(value)
    except ValueError:
        raise ValueError("Takvimde olmayan bir tarih: " + value) from None
    if not 2000 <= day.year <= 2100:
        raise ValueError("Tarih 2000-2100 aralığında olmalı.")
    return value


def date_line(line):
    match = DATE_LINE.fullmatch(line)
    if not match:
        return None
    if match[1]:
        year, month, day = match[1], match[2], match[3]
    else:
        year, month, day = match[6], match[5], match[4]
    return check_date(f"{int(year):04d}-{int(month):02d}-{int(day):02d}")


def items(value):
    if value is None:
        return []
    if isinstance(value, str):
        value = value.splitlines()
    if not isinstance(value, list):
        raise ValueError("Yemek listesi geçersiz.")
    foods = []
    for raw in value:
        if not isinstance(raw, str):
            raise ValueError("Yemek listesi geçersiz.")
        food = re.sub(r"^[-•*·–]+\s*", "", clean(raw))
        if not food:
            continue
        if len(food) > MAX_ITEM_LEN:
            raise ValueError(f"\"{food[:30]}…\" çok uzun (en çok {MAX_ITEM_LEN} karakter).")
        foods.append(food)
    if len(foods) > MAX_ITEMS:
        raise ValueError(f"Bir öğünde en çok {MAX_ITEMS} yemek olabilir.")
    return foods


def parse_import(text):
    """Toplu metni {tarih: {öğün: [yemekler]}} sözlüğüne çevirir, hataları satır numarasıyla döndürür."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("İçe aktarılacak metin boş.")
    if len(text) > MAX_IMPORT_TEXT:
        raise ValueError("Metin çok uzun; daha az günle tekrar deneyin.")
    days, errors, current = {}, [], None
    for number, raw in enumerate(text.splitlines(), 1):
        line = clean(raw)
        if not line or line.startswith("#"):
            continue
        try:
            date = date_line(line)
        except ValueError as error:
            errors.append(f"{number}. satır: {error}")
            current = None
            continue
        if date:
            if date in days:
                errors.append(f"{number}. satır: {date} tarihi birden fazla kez yazılmış.")
            days.setdefault(date, {})
            current = date
            continue
        head, colon, rest = line.partition(":")
        key = MEAL_NAMES.get(fold(head)) if colon else None
        if not key:
            errors.append(f"{number}. satır: tarih ya da \"Kahvaltı:\" / \"Akşam:\" ile başlamalı.")
            continue
        if not current:
            errors.append(f"{number}. satır: öğünden önce geçerli bir tarih satırı yazın.")
            continue
        if key in days[current]:
            errors.append(f"{number}. satır: {current} için bu öğün zaten yazılmış.")
            continue
        try:
            foods = items(re.split(r"[,;](?![^()]*\))", rest))
        except ValueError as error:
            errors.append(f"{number}. satır: {error}")
            continue
        if not foods:
            errors.append(f"{number}. satır: öğünde yemek yok.")
            continue
        days[current][key] = foods
    for date, meals in days.items():
        if not meals:
            errors.append(f"{date}: kahvaltı veya akşam satırı yok.")
    if not days and not errors:
        errors.append("Hiç tarih satırı bulunamadı.")
    if len(days) > MAX_IMPORT_DAYS:
        errors.append(f"Tek seferde en çok {MAX_IMPORT_DAYS} gün aktarılabilir.")
    if len(errors) > 25:
        errors = errors[:25] + [f"… ve {len(errors) - 25} hata daha."]
    return days, errors


def setup(ctx):
    lock = asyncio.Lock()

    def customs(data, city, create=False):
        store = data.get("dorms")
        if not isinstance(store, dict):
            store = {}
            if create:
                data["dorms"] = store
        names = store.get(city)
        if not isinstance(names, list):
            names = []
            if create:
                store[city] = names
        return names

    def custom_map(data):
        store = data.get("dorms")
        if not isinstance(store, dict):
            return {}
        return {c: [n for n in v if isinstance(n, str)] for c, v in store.items() if c in CITIES and isinstance(v, list)}

    def check_dorm(data, city, name):
        source(city)
        if not isinstance(name, str) or not clean(name):
            raise ValueError("Bir yurt seçin.")
        name = clean(name)
        if name not in DORMS.get(city, []) + customs(data, city):
            raise ValueError("Bu yurt seçilen ilin listesinde yok; önce yurt adını ekleyin.")
        return name

    def book(data, city, dorm, create=False):
        store = data.get("local")
        if not isinstance(store, dict):
            if not create:
                return {}
            store = data["local"] = {}
        by_city = store.get(city)
        if not isinstance(by_city, dict):
            if not create:
                return {}
            by_city = store[city] = {}
        days = by_city.get(dorm)
        if not isinstance(days, dict):
            if not create:
                return {}
            days = by_city[dorm] = {}
        return days

    def prune(data, city, dorm):
        store = data.get("local", {})
        if not store.get(city, {}).get(dorm):
            store.get(city, {}).pop(dorm, None)
        if city in store and not store[city]:
            store.pop(city)

    def handler(fn):
        async def wrapped(request):
            try:
                body = {}
                if request.method == "POST":
                    try:
                        body = await request.json()
                    except Exception:
                        raise ValueError("Geçersiz istek.") from None
                    if not isinstance(body, dict):
                        raise ValueError("Geçersiz istek.")
                return web.json_response(await fn(body))
            except ValueError as error:
                return web.json_response(dict(ok=False, error=str(error)), status=400)
        return wrapped

    async def cities(body):
        data = ctx.load_settings()
        return dict(
            cities=CITIES, selected=data.get("city"), dorm=data.get("dorm") or "",
            presets=DORMS, custom=custom_map(data),
        )

    async def menu(body):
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
        return dict(source=url, warning=warning, city=city, **entry)

    async def select(body):
        city = body.get("city")
        source(city)
        async with lock:
            data = ctx.load_settings()
            dorm = check_dorm(data, city, body.get("dorm")) if body.get("dorm") else ""
            if data.get("city") != city or (data.get("dorm") or "") != dorm:
                data["city"], data["dorm"] = city, dorm
                ctx.save_settings(data)
            return dict(city=city, dorm=dorm, days=book(data, city, dorm) if dorm else {})

    async def dorm_add(body):
        city = body.get("city")
        source(city)
        name = clean(body.get("name") or "")
        if len(name) < 3:
            raise ValueError("Yurt adı en az 3 karakter olmalı.")
        if len(name) > MAX_NAME:
            raise ValueError(f"Yurt adı en çok {MAX_NAME} karakter olabilir.")
        async with lock:
            data = ctx.load_settings()
            names = customs(data, city, create=True)
            existing = [n for n in DORMS.get(city, []) + names if n.casefold() == name.casefold()]
            if existing:
                name = existing[0]
            else:
                if len(names) >= MAX_CUSTOM:
                    raise ValueError(f"Bir il için en çok {MAX_CUSTOM} özel yurt eklenebilir.")
                names.append(name)
            data["city"], data["dorm"] = city, name
            ctx.save_settings(data)
            return dict(dorm=name, custom=custom_map(data), days=book(data, city, name))

    async def dorm_remove(body):
        city = body.get("city")
        source(city)
        name = clean(body.get("name") or "")
        if name in DORMS.get(city, []):
            raise ValueError("Hazır yurtlar listeden kaldırılamaz.")
        async with lock:
            data = ctx.load_settings()
            names = customs(data, city)
            if name not in names:
                raise ValueError("Bu yurt listede yok.")
            names.remove(name)
            if not names:
                data.get("dorms", {}).pop(city, None)
            if data.get("dorm") == name:
                data["dorm"] = ""
            ctx.save_settings(data)
            return dict(custom=custom_map(data))

    async def local_save(body):
        city = body.get("city")
        date = check_date(body.get("date"))
        morning, evening = items(body.get("morning")), items(body.get("evening"))
        if not morning and not evening:
            raise ValueError("En az bir öğüne yemek yazın ya da kaydı silin.")
        async with lock:
            data = ctx.load_settings()
            dorm = check_dorm(data, city, body.get("dorm"))
            days = book(data, city, dorm, create=True)
            if date not in days and len(days) >= MAX_DAYS:
                raise ValueError(f"Bu yurt için en çok {MAX_DAYS} gün saklanabilir; eski günleri silin.")
            entry = dict(updated=int(time.time()), origin="manual")
            entry.update({k: v for k, v in zip(MEALS, (morning, evening)) if v})
            days[date] = entry
            ctx.save_settings(data)
            return dict(days=days)

    async def local_delete(body):
        city = body.get("city")
        date = check_date(body.get("date"))
        async with lock:
            data = ctx.load_settings()
            dorm = check_dorm(data, city, body.get("dorm"))
            days = book(data, city, dorm)
            if date in days:
                del days[date]
                prune(data, city, dorm)
                ctx.save_settings(data)
            return dict(days=days)

    async def local_import(body):
        city = body.get("city")
        overwrite = body.get("overwrite") is True
        check = body.get("check") is True
        parsed, errors = parse_import(body.get("text"))
        async with lock:
            data = ctx.load_settings()
            dorm = check_dorm(data, city, body.get("dorm"))
            days = book(data, city, dorm)
            conflicts = sorted(d for d in parsed if d in days)
            incoming = {d: m for d, m in parsed.items() if overwrite or d not in days}
            if len(set(days) | set(incoming)) > MAX_DAYS:
                errors.append(f"Bu yurt için en çok {MAX_DAYS} gün saklanabilir; eski günleri silin.")
            result = dict(valid=not errors, errors=errors, dates=sorted(parsed), conflicts=conflicts,
                          overwrite=overwrite, saved=[])
            if errors or check:
                return result
            if incoming:
                days = book(data, city, dorm, create=True)
                now = int(time.time())
                for date, meals in incoming.items():
                    days[date] = dict(meals, updated=now, origin="import")
                ctx.save_settings(data)
            result.update(saved=sorted(incoming), skipped=[] if overwrite else conflicts, days=days)
            return result

    ctx.add_route("GET", "/cities", handler(cities))
    ctx.add_route("POST", "/menu", handler(menu))
    ctx.add_route("POST", "/select", handler(select))
    ctx.add_route("POST", "/dorm/add", handler(dorm_add))
    ctx.add_route("POST", "/dorm/remove", handler(dorm_remove))
    ctx.add_route("POST", "/local/save", handler(local_save))
    ctx.add_route("POST", "/local/delete", handler(local_delete))
    ctx.add_route("POST", "/local/import", handler(local_import))
