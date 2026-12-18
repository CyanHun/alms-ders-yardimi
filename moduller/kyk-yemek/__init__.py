import asyncio
import datetime
import html
import json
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


SOURCE_BASE = "https://www.kykyurtmenu.com/"
MEAL_SLUG = {"morning": "kahvalti", "evening": "aksam"}
MEAL_LABEL = {"morning": "Kahvaltı", "evening": "Akşam"}
MONTHS = ("ocak", "subat", "mart", "nisan", "mayis", "haziran",
          "temmuz", "agustos", "eylul", "ekim", "kasim", "aralik")
MAX_PAGE = 2_000_000
MAX_CACHE = 120
CACHE_TTL = 21600
CACHE_TTL_MISSING = 3600
LD_SCRIPT = re.compile(
    r"<script\b[^>]*\btype\s*=\s*[\"']?application/ld\+json[\"']?[^>]*>(.*?)</script\s*>", re.S | re.I
)


def check_city(city):
    if city not in CITIES:
        raise ValueError("Listeden bir il seçin.")
    return city


def source(city, date, meal):
    """İl, tarih ve öğün için kykyurtmenu.com adresini döndürür."""
    check_city(city)
    check_date(date)
    if meal not in MEAL_SLUG:
        raise ValueError("Öğün kahvaltı veya akşam olmalı.")
    return f"{SOURCE_BASE}{fold(city).replace(' ', '-')}/{MEAL_SLUG[meal]}?date={date}"


def verify_page(page, city, date, meal):
    """Sayfa başlığındaki şehir, tarih ve öğünün istenenle aynı olduğunu doğrular."""
    match = re.search(r"<title[^>]*>(.*?)</title\s*>", page, re.S | re.I)
    if not match:
        raise ValueError("Kaynak sayfada başlık yok; doğrulanamadı.")
    title = fold(clean(html.unescape(match[1])))
    if not re.search(r"(?<!\w)" + re.escape(fold(city)) + r"(?!\w)", title):
        raise ValueError("Kaynak başka bir il için yanıt döndürdü.")
    day = datetime.date.fromisoformat(date)
    if not re.search(rf"(?<!\d)0?{day.day} {MONTHS[day.month - 1]} {day.year}(?!\d)", title):
        raise ValueError("Kaynak başka bir tarih için yanıt döndürdü.")
    want, other = ("kahvalti", "aksam") if meal == "morning" else ("aksam", "kahvalti")
    if want not in title or other in title:
        raise ValueError("Kaynak başka bir öğün için yanıt döndürdü.")


def _walk(node, depth=0):
    if depth > 8:
        return
    if isinstance(node, list):
        for item in node:
            yield from _walk(item, depth + 1)
    elif isinstance(node, dict):
        yield node
        for value in node.values():
            if isinstance(value, (list, dict)):
                yield from _walk(value, depth + 1)


def _as_list(value):
    return value if isinstance(value, list) else [] if value is None else [value]


def _types(obj):
    return {t for t in _as_list(obj.get("@type")) if isinstance(t, str)}


def _name(element):
    name = element
    if isinstance(element, dict):
        name = element.get("name")
        if not name and isinstance(element.get("item"), dict):
            name = element["item"].get("name")
    return clean(html.unescape(name)) if isinstance(name, str) else ""


def group_items(mains, menu):
    """Menü öğelerini ana yemeklere göre gruplar; alternatifler ' / ' ile birleşir."""
    if not menu:
        return [m[:MAX_ITEM_LEN] for m in mains][:MAX_ITEMS]
    if not mains:
        return [m[:MAX_ITEM_LEN] for m in menu][:MAX_ITEMS]
    keys = {m.casefold() for m in mains}
    groups = []
    for name in menu:
        if name.casefold() in keys or not groups:
            groups.append([name])
        elif name.casefold() not in (n.casefold() for n in groups[-1]):
            groups[-1].append(name)
    seen = {n.casefold() for g in groups for n in g}
    groups += [[m] for m in mains if m.casefold() not in seen]
    return [" / ".join(g)[:MAX_ITEM_LEN] for g in groups][:MAX_ITEMS]


def parse_meal(page):
    """application/ld+json içindeki ItemList (ana yemekler) ve Menu (tüm öğeler) verisini birleştirir."""
    mains, menu = [], []
    for match in LD_SCRIPT.finditer(page):
        try:
            data = json.loads(match[1].strip())
        except ValueError:
            continue
        for obj in _walk(data):
            kinds = _types(obj)
            if "ItemList" in kinds and not mains:
                elements = _as_list(obj.get("itemListElement"))
                elements.sort(key=lambda e: e.get("position") if isinstance(e, dict)
                              and isinstance(e.get("position"), (int, float)) else float("inf"))
                mains = [n for n in map(_name, elements) if n]
            if "Menu" in kinds and not menu:
                found = []
                for section in _as_list(obj.get("hasMenuSection")) + [obj]:
                    if isinstance(section, dict):
                        found += [n for n in map(_name, _as_list(section.get("hasMenuItem"))) if n]
                menu = found
    return group_items(mains, menu)


async def fetch_meal(session, city, date, meal):
    """Dönüş: dict(items=[...] | None, note=str, error=bool). error=True ise sonuç önbelleğe yazılmaz."""
    url = source(city, date, meal)
    label = MEAL_LABEL[meal]
    try:
        async with session.get(url, allow_redirects=False) as response:
            if response.status == 404 or 300 <= response.status < 400:
                return dict(items=None, note=f"{label} menüsü bu tarih için yayımlanmamış.", error=False)
            if response.status != 200:
                return dict(items=None, note=f"{label}: kaynak HTTP {response.status} döndürdü.", error=True)
            raw = await response.content.read(MAX_PAGE + 1)
            if len(raw) > MAX_PAGE:
                return dict(items=None, note=f"{label}: kaynak sayfa çok büyük.", error=True)
            page = raw.decode(response.charset or "utf-8", errors="replace")
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return dict(items=None, note=f"{label}: kaynağa ulaşılamadı.", error=True)
    try:
        verify_page(page, city, date, meal)
    except ValueError as error:
        return dict(items=None, note=f"{label}: {error}", error=True)
    items = parse_meal(page)
    if not items:
        return dict(items=None, note=f"{label} menüsü sayfada yok.", error=False)
    return dict(items=items, note="", error=False)


async def download(city, date):
    """İl+tarih için iki öğünü paralel indirir: {meal: fetch_meal sonucu}."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; KYKYemekModulu/1.2)"}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=14), headers=headers) as session:
        results = await asyncio.gather(*(fetch_meal(session, city, date, m) for m in MEALS))
    return dict(zip(MEALS, results))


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
        check_city(city)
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

    def cached(data, key):
        """Önbellek girdisini doğrulayıp temiz bir kopya döndürür (yoksa None)."""
        store = data.get("cityCache")
        entry = store.get(key) if isinstance(store, dict) else None
        if not isinstance(entry, dict) or not isinstance(entry.get("time"), (int, float)):
            return None
        meals, notes = entry.get("meals"), entry.get("notes")
        meals = {m: [i for i in meals[m] if isinstance(i, str)] for m in MEALS
                 if isinstance(meals, dict) and isinstance(meals.get(m), list)}
        notes = {m: notes[m] for m in MEALS if isinstance(notes, dict) and isinstance(notes.get(m), str)}
        return dict(time=int(entry["time"]), meals=meals, notes=notes)

    async def menu(body):
        city = check_city(body.get("city"))
        date = check_date(body.get("date"))
        key = f"{city}|{date}"
        async with lock:
            entry = cached(ctx.load_settings(), key)
        warning, fresh = "", None
        age = time.time() - (entry or {}).get("time", 0)
        ttl = CACHE_TTL if entry and all(m in entry["meals"] for m in MEALS) else CACHE_TTL_MISSING
        if not entry or age > ttl or (body.get("refresh") is True and age > 30):
            results = await download(city, date)
            fresh = dict(time=int(time.time()), meals={}, notes={})
            errors = []
            for meal, result in results.items():
                if result["error"]:
                    errors.append(result["note"])
                    if entry and meal in entry["meals"]:
                        fresh["meals"][meal] = entry["meals"][meal]
                    else:
                        fresh["notes"][meal] = result["note"]
                elif result["items"]:
                    fresh["meals"][meal] = result["items"]
                else:
                    fresh["notes"][meal] = result["note"]
            if errors:
                warning = " ".join(errors) + (" Kayıtlı liste gösteriliyor." if entry else "")
                if len(errors) == len(MEALS):
                    fresh = None  # hiçbir şey doğrulanmadı; önbelleğe yazma
            entry = fresh or entry
        async with lock:
            data = ctx.load_settings()
            dirty = data.pop("cache", None) is not None  # eski kykyemek.org önbelleği
            if fresh:
                store = data.get("cityCache")
                if not isinstance(store, dict):
                    store = data["cityCache"] = {}
                store[key] = fresh
                if len(store) > MAX_CACHE:
                    for old in sorted(store, key=lambda k: (store[k] or {}).get("time", 0)
                                      if isinstance(store[k], dict) else 0)[:len(store) - MAX_CACHE]:
                        store.pop(old, None)
                dirty = True
            # Seçili il yalnızca /select ile değişir; geç gelen eski /menu yanıtı seçimi bozmaz.
            if dirty:
                ctx.save_settings(data)
        entry = entry or dict(time=None, meals={}, notes={m: "İl menüsü alınamadı." for m in MEALS})
        return dict(city=city, date=date, warning=warning,
                    sources={m: source(city, date, m) for m in MEALS}, **entry)

    async def select(body):
        city = body.get("city")
        check_city(city)
        async with lock:
            data = ctx.load_settings()
            dorm = check_dorm(data, city, body.get("dorm")) if body.get("dorm") else ""
            if data.get("city") != city or (data.get("dorm") or "") != dorm:
                data["city"], data["dorm"] = city, dorm
                ctx.save_settings(data)
            return dict(city=city, dorm=dorm, days=book(data, city, dorm) if dorm else {})

    async def dorm_add(body):
        city = body.get("city")
        check_city(city)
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
        check_city(city)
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
