"""Gelistirici denemesi: PlaywrightPlayer'i motor olmadan, hazir Perculus linkleriyle calistirir.

Kullanim:  python -m desktop.try_player <linkler.txt> <dakika> [--goster]
linkler.txt: her satirda bir Perculus giris linki (bolme 1, 2, ...). Linkler ekrana yazilmaz.
Her 30 sn'de bolmelerin sayacini, oynayip oynamadigini, tarayicinin RAM/islemcisini yazar.
"""
import asyncio
import json
import logging
import os
import sys
import time

import psutil

from desktop.playwright_player import PlaywrightPlayer


_PROCS = {}  # pid -> psutil.Process (cpu_percent onceki olcume gore hesaplandigi icin saklanir)


def edge_usage():
    """Playwright'in actigi Edge sureclerinin toplam RAM (MB) ve islemcisi (% , 100 = 1 cekirdek)."""
    me = psutil.Process(os.getpid())
    procs = []
    for p in me.children(recursive=True):
        try:
            if any(x in (p.name() or "").lower() for x in ("msedge", "chrome")):
                procs.append(_PROCS.setdefault(p.pid, p))
        except psutil.Error:
            pass
    rss = cpu = 0.0
    for p in procs:
        try:
            rss += p.memory_info().rss
            cpu += p.cpu_percent(interval=None)
        except psutil.Error:
            pass
    return len(procs), round(rss / 1024 / 1024), round(cpu, 1)


async def main(path: str, minutes: float, headless: bool):
    urls = [u.strip() for u in open(path, encoding="utf-8") if u.strip()]
    player = PlaywrightPlayer(slot_count=len(urls), headless=headless)
    t0 = time.time()
    for i, u in enumerate(urls, start=1):
        await player.open(i, u, live=False)
    edge_usage()  # islemci olcumunu baslat
    end = t0 + minutes * 60
    while time.time() < end:
        await asyncio.sleep(30)
        n, ram, cpu = edge_usage()
        states = {s: await player.state(s) for s in range(1, len(urls) + 1)}
        alive = {s: player.is_alive(s)[0] for s in states}
        print(json.dumps({"sn": round(time.time() - t0), "bolmeler": {s: {**states[s], "canli": alive[s]}
                                                                     for s in states},
                          "edge_surec": n, "edge_ram_mb": ram, "edge_cpu": cpu,
                          "bos_ram_mb": round(psutil.virtual_memory().available / 1024 / 1024)},
                         ensure_ascii=False), flush=True)
    t1 = time.time()
    await player.shutdown()
    print(json.dumps({"kapatma_sn": round(time.time() - t1, 1)}), flush=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(main(sys.argv[1], float(sys.argv[2]), "--goster" not in sys.argv))
