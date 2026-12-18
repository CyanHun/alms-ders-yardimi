"""Only versioned module assets from the application's public repository."""
import hashlib
import json
from pathlib import Path
import re
import aiohttp
from .updater import GITHUB_REPO, newer
from .modules.paket import MAX_ZIP
from .modules import trust

APPROVED = json.loads((Path(__file__).parent / "ui/catalog/approved.json").read_text(encoding="utf8"))


def profile(mid, version, folder=None):
    entry = APPROVED.get(mid)
    if not entry or version != entry["version"]:
        return {}
    if folder:
        try:
            if trust.fingerprint(folder) != entry["fingerprint"]:
                return {}
        except (ValueError, OSError):
            return {}
    return {**entry, "official": True, "iconUrl": f"/ui/catalog/{mid}.svg",
            "screens": ["/ui/catalog/" + name for name in entry["previews"]]}

LISTINGS = {
    "gsb-pulse": ("GSB Pulse", "KYK yurt Wi-Fi bağlantısı, kota geçmişi ve günlük kullanım raporu."),
    "cyan-takvim": ("Cyan Takvim", "ALMS dersleri, sınavlar, ödevler ve 15 dakika önce hatırlatma."),
    "notmatik": ("Notmatik", "Vize ve finalden geçme notunu, gereken puanı ve kredi ağırlıklı ortalamayı hesapla."),
    "kyk-yemek": ("KYK Yemek", "İl seçerek kahvaltı ve akşam menülerini gör. Kayıtlı günlere çevrimdışı eriş."),
}

API = f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=50"
PREFIX = f"https://github.com/{GITHUB_REPO}/releases/download/"
TIMEOUT = aiohttp.ClientTimeout(total=35)


async def releases():
    async with aiohttp.ClientSession(timeout=TIMEOUT) as http:
        async with http.get(API) as response:
            response.raise_for_status()
            return [r for r in await response.json() if not r.get("draft") and not r.get("prerelease")]


def catalog(rows):
    result = {}
    for row in rows:
        for a in row.get("assets", []):
            name = a.get("name", "")
            match = re.fullmatch(r"modul-([a-z0-9][a-z0-9-]{1,39})-(\d+\.\d+\.\d+)\.zip", name)
            digest = a.get("digest") or ""
            url = a.get("browser_download_url")
            if not match or not re.fullmatch("sha256:[0-9a-f]{64}", digest):
                continue
            if url != PREFIX + row["tag_name"] + "/" + name or not 0 < a["size"] <= MAX_ZIP:
                continue
            mid, version = match.groups()
            if mid not in result or newer(version, result[mid]["version"]):
                title, summary = LISTINGS.get(mid, (mid, ""))
                result[mid] = dict(id=mid, title=title, summary=summary,
                                   version=version, url=url, sha=digest[7:], size=a["size"])
    return result


async def download(item):
    async with aiohttp.ClientSession(timeout=TIMEOUT) as http:
        async with http.get(item["url"]) as response:
            response.raise_for_status()
            data = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                data.extend(chunk)
                if len(data) > item["size"]:
                    raise ValueError("Paket çok büyük.")
    if len(data) != item["size"] or hashlib.sha256(data).hexdigest() != item["sha"]:
        raise ValueError("Paket doğrulanamadı.")
    return bytes(data)
