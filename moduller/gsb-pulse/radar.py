"""Cyan integration for UruxUs GSB Pulse v2.1.3."""
import asyncio
import hashlib
import os
import subprocess
from pathlib import Path

import aiohttp
from aiohttp import web

from .wifi_bssid import scan_access_points, connect_to_bssid, get_wifi_info

URL = "https://github.com/UruxUs/gsb-pulse/releases/download/v2.1.3/GSB-Pulse-Portable.exe"
SHA = "0129e8de2072d9be6b5f7f69cf24f702516c96494b04a660e84c58700f6522f4"
SIZE = 26545922


def valid(file):
    return file.is_file() and file.stat().st_size == SIZE and hashlib.sha256(file.read_bytes()).hexdigest() == SHA


async def portable(folder):
    target = Path(folder) / "GSB-Pulse-2.1.3.exe"
    if not valid(target):
        tmp = target.with_suffix(".part")
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=150)) as client:
                async with client.get(URL) as response:
                    response.raise_for_status()
                    with tmp.open("wb") as output:
                        async for chunk in response.content.iter_chunked(65536):
                            if output.tell()+len(chunk) > SIZE:
                                raise ValueError("Dosya boyutu geçersiz.")
                            output.write(chunk)
            if not valid(tmp):
                raise ValueError("Paket doğrulanamadı. Çalıştırılmadı.")
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
    return target


def candidates(data):
    return sorted((a for a in data.get("aps", []) if a["ssid"].upper() == "GSBWIFI"),
                  key=lambda a: (a["score"], a["signal"]), reverse=True)


def automatic(data):
    aps = candidates(data)
    current = next((a for a in aps if a["bssid"].lower() == data["current_bssid"].lower()), None)
    if current and current["signal"] < 55 and aps[0]["score"] >= current["score"] + 15:
        return aps[0]


def register(ctx, state, portal_lock):
    gate = asyncio.Lock()
    child = None

    def running():
        return child is not None and child.poll() is None

    async def radar(request):
        nonlocal child
        action = (await request.json()).get("action")
        if os.name != "nt" or gate.locked():
            return web.json_response(dict(ok=False, error="Windows gerekli veya işlem sürüyor."))
        async with gate:
            try:
                if action == "original":
                    if running():
                        return web.json_response(dict(message="Orijinal GSB Pulse zaten açık."))
                    path = await portable(ctx.folder)
                    async with portal_lock:
                        child = subprocess.Popen([str(path)], cwd=str(path.parent))
                    return web.json_response(dict(message="Orijinal GSB Pulse açıldı. Hesap bilgilerin aktarılmadı."))
                data = await asyncio.to_thread(scan_access_points)
                aps = candidates(data)
                if action == "scan":
                    return web.json_response(dict(aps=aps, current=data.get("current_bssid",""),
                                                  error=data.get("error",""), auto=ctx.settings().get("otoModem",False)))
                wanted = (await request.json()).get("bssid")
                ap = next((a for a in aps if a["bssid"] == wanted), None)
                if action != "connect" or not ap:
                    raise ValueError("Modem bulunamadı. Yeniden tara.")
                async with portal_lock:
                    ok, message, exact = await asyncio.to_thread(connect_to_bssid, ap["ssid"], ap["bssid"])
                return web.json_response(dict(ok=ok, message=message, error=message, exact=exact))
            except ValueError as exc:
                return web.json_response(dict(ok=False,error=str(exc)))
            except Exception as exc:
                return web.json_response(dict(ok=False,error="İşlem tamamlanamadı. "+type(exc).__name__))

    async def auto():
        while True:
            await asyncio.sleep(180)
            if not ctx.settings().get("otoModem") or state["paused"] or running() or gate.locked() or portal_lock.locked():
                continue
            try:
                async with gate:
                    wifi = await asyncio.to_thread(get_wifi_info)
                    if wifi.get("ssid","").upper() != "GSBWIFI" or wifi.get("signal",100) >= 55:
                        continue
                    ap = automatic(await asyncio.to_thread(scan_access_points))
                    if ap and ctx.settings().get("otoModem") and not state["paused"]:
                        async with portal_lock:
                            _, _, exact = await asyncio.to_thread(connect_to_bssid, ap["ssid"], ap["bssid"])
                        ctx.log.info("GSB otomatik modem seçimi, hedef doğrulandı: %s",exact)
            except Exception as exc:
                ctx.log.warning("Modem kontrolü: %s",type(exc).__name__)

    ctx.add_route("POST", "/radar", radar)
    ctx.add_background(auto)
    return running
