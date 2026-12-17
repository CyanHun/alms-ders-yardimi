"""Ornek modul: sayac. Paketlemek icin: python packaging/modul_paketle.py docs/ornek-modul"""
from aiohttp import web


def setup(ctx):
    sayac = {"n": ctx.load_settings().get("n", 0)}

    async def durum(request):
        return web.json_response({"ok": True, "hesap": ctx.client.username, "sayac": sayac["n"]})

    async def arttir(request):
        sayac["n"] += 1
        ctx.save_settings({"n": sayac["n"]})
        ctx.log.info(f"sayac {sayac['n']}")
        return web.json_response({"ok": True, "sayac": sayac["n"]})

    ctx.add_route("GET", "/durum", durum)       # -> /api/m/ornek-sayac/durum
    ctx.add_route("POST", "/arttir", arttir)    # -> /api/m/ornek-sayac/arttir
