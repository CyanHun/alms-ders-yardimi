"""GSB Pulse modulu: KYK / GSB yurt Wi-Fi'i icin baglanti, canli kota takibi ve otomatik pilot.

API (hepsi /api/m/gsb-pulse/ altinda): GET durum, POST yenile, POST baglan, POST onayla, POST vazgec, POST cikis, GET gecmis.
Ayarlar (T.C. no, sifre, otomatik pilot...) module.json'daki sema ile uygulamanin Ayarlar sekmesinden girilir.
"""
import asyncio
import json
import os
import time
from typing import Any, Dict, List, Optional

from aiohttp import web

from .portal import GsbClient, LoginResult, Status

HISTORY_KEEP = 3000


def mask_tc(tc: str) -> str:
    tc = (tc or "").strip()
    return tc[:3] + "•" * (len(tc) - 5) + tc[-2:] if len(tc) >= 6 else "•" * len(tc)


class History:
    """Kota gecmisi: [zaman, kalan MB, toplam MB, sosyal kalan MB]. Ayni deger 10 dakikadan sik yazilmaz."""

    def __init__(self, path: str):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f:
                js = json.load(f)
            self.rows: List[List[Any]] = js if isinstance(js, list) else []
        except Exception:
            self.rows = []

    def add(self, s: Status, now: Optional[float] = None) -> None:
        p = s.primary()
        if not p:
            return
        now = now or time.time()
        so = s.social()
        row = [int(now), round(p.remaining_mb, 1), round(p.total_mb, 1), round(so.remaining_mb, 1) if so else None]
        if self.rows and self.rows[-1][1:] == row[1:] and now - self.rows[-1][0] < 600:
            return
        self.rows.append(row)
        self.rows = self.rows[-HISTORY_KEEP:]
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.rows, f)
        os.replace(tmp, self.path)

    def daily(self, days=7, now=None):
        """Only count observed consumption within a calendar day and quota period."""
        from datetime import date, timedelta
        cutoff = date.fromtimestamp(now or time.time()) - timedelta(days=days - 1)
        result = {}
        previous = None
        for row in self.rows:
            day = date.fromtimestamp(row[0])
            if day < cutoff:
                continue
            item = result.setdefault(day, dict(date=day.isoformat(), used=None, social=None, reset=False))
            if previous and date.fromtimestamp(previous[0]) == day:
                if row[2] != previous[2] or row[1] > previous[1]:
                    item["reset"] = True
                else:
                    for key, i in (("used", 1), ("social", 3)):
                        if row[i] is not None and previous[i] is not None and row[i] <= previous[i]:
                            item[key] = round((item[key] or 0) + previous[i] - row[i], 1)
            previous = row
        return list(reversed(result.values()))

    def today_used_mb(self, now: Optional[float] = None) -> Optional[float]:
        """Bugun (yerel gece yarisindan beri) harcanan MB; kota yenilendiyse (artis varsa) None."""
        rows = self.daily(1, now)
        return rows[0]["used"] if rows and not rows[0]["reset"] else None

    def series(self, days: int = 7, points: int = 120) -> List[List[Any]]:
        cut = time.time() - days * 86400
        rows = [[r[0], r[1]] for r in self.rows if r[0] >= cut]
        if len(rows) > points:
            step = len(rows) / points
            rows = [rows[int(i * step)] for i in range(points)] + [rows[-1]]
        return rows


def setup(ctx):
    client = GsbClient(ctx.log)
    hist = History(os.path.join(ctx.folder, "gecmis.json"))
    lock = asyncio.Lock()
    st: Dict[str, Any] = {"status": None, "result": None, "last_check": 0.0, "paused": False, "blocked": "",
                          "fail": 0, "progress": ""}

    def creds():
        return ctx.secret("tc"), ctx.secret("sifre")

    def progress(msg: str) -> None:
        st["progress"] = msg

    def remember(res: LoginResult) -> Dict[str, Any]:
        if res.status_info:
            st["status"] = res.status_info
            hist.add(res.status_info)
        if res.status == "needs_confirmation":
            client.pending = res.pending
        if res.status in ("connected", "already_connected"):
            st["paused"], st["blocked"], st["fail"] = False, "", 0
        elif res.status in ("invalid_credentials", "captcha_required", "ssl_error"):
            st["blocked"] = res.message  # ayarlar degisene ya da elle bagla denene kadar otomatik pilot durur
        st["result"] = {"status": res.status, "message": res.message, "summary": res.summary,
                        "attempts": res.attempts, "kicked": res.kicked, "at": time.time()}
        st["progress"] = ""
        ctx.log.info(f"GSB giris sonucu: {res.status} ({res.attempts} deneme)")
        return st["result"]

    async def refresh() -> Status:
        s = await client.fetch_status()
        st["status"], st["last_check"] = s, time.time()
        if s.authenticated:
            hist.add(s)
        return s

    def view() -> Dict[str, Any]:
        cfg = ctx.settings()
        tc, pw = creds()
        s: Optional[Status] = st["status"]
        pend = client.pending
        return {"hasCreds": bool(tc and pw), "tcMasked": mask_tc(tc), "status": s.to_dict() if s else None,
                "result": st["result"], "busy": lock.locked(), "progress": st["progress"], "lastCheck": st["last_check"],
                "pending": {"summary": pend.summary, "age": int(time.time() - pend.created_at)} if pend else None,
                "autopilot": {"on": bool(cfg.get("otoPilot")), "paused": st["paused"], "blocked": st["blocked"],
                              "everyMin": int(cfg.get("kontrolDakika", 3))},
                "todayUsedMb": hist.today_used_mb(), "warnPercent": int(cfg.get("kotaUyari", 15))}

    def require_creds():
        tc, pw = creds()
        if not (tc and pw):
            raise ValueError("T.C. kimlik no ve şifre girilmemiş. Modülün Ayarlar sekmesinden gir.")
        return tc, pw

    async def durum(request):
        if client.pending and time.time() - client.pending.created_at > 120:
            await client.discard_pending()  # onay beklerken oturum eskidi
        return web.json_response({"ok": True, **view()})

    async def yenile(request):
        if not lock.locked():
            async with lock:
                await refresh()
        return web.json_response({"ok": True, **view()})

    async def baglan(request):
        tc, pw = require_creds()
        if lock.locked():
            raise ValueError("Bir işlem sürüyor, birazdan tekrar dene.")
        async with lock:
            await client.discard_pending()
            cfg = ctx.settings()
            res = await client.login(tc, pw, cfg.get("digerCihaz", "ask"), 8 if cfg.get("yogunSaat", True) else 4, progress)
            remember(res)
        return web.json_response({"ok": True, **view()})

    async def onayla(request):
        tc, pw = require_creds()
        pend = client.pending
        if pend is None:
            raise ValueError("Onay bekleyen bir işlem yok (süresi dolmuş olabilir). Yeniden bağlan.")
        if lock.locked():
            raise ValueError("Bir işlem sürüyor, birazdan tekrar dene.")
        async with lock:
            client.pending = None
            remember(await client.confirm_kick(tc, pw, pend, progress))
        return web.json_response({"ok": True, **view()})

    async def vazgec(request):
        await client.discard_pending()
        return web.json_response({"ok": True, **view()})

    async def cikis(request):
        if lock.locked():
            raise ValueError("Bir işlem sürüyor, birazdan tekrar dene.")
        async with lock:
            await client.discard_pending()
            ok, msg = await client.end_session()
            st["paused"] = True  # elle kapatinca otomatik pilot geri baglanmasin
            st["result"] = {"status": "logged_out" if ok else "error", "message": msg, "summary": "", "attempts": 0,
                            "kicked": False, "at": time.time()}
            await refresh()
        return web.json_response({"ok": True, **view()})

    async def gecmis(request):
        days = min(max(int(request.query.get("gun", 7)), 1), 60)
        return web.json_response({"ok": True, "series": hist.series(days), "days": hist.daily(days)})

    ctx.add_route("GET", "/durum", durum)
    ctx.add_route("POST", "/yenile", yenile)
    ctx.add_route("POST", "/baglan", baglan)
    ctx.add_route("POST", "/onayla", onayla)
    ctx.add_route("POST", "/vazgec", vazgec)
    ctx.add_route("POST", "/cikis", cikis)
    ctx.add_route("GET", "/gecmis", gecmis)

    def settings_changed():
        st["blocked"], st["paused"], st["fail"], st["last_check"] = "", False, 0, 0.0

    ctx.on_settings_changed(settings_changed)

    async def autopilot():
        """Otomatik pilot: oturum dusmusse kayitli bilgilerle girer. Baska cihazi ASLA cikarmaz."""
        await asyncio.sleep(20)
        while True:
            try:
                cfg = ctx.settings()
                tc, pw = creds()
                every = max(1, int(cfg.get("kontrolDakika", 3))) * 60 * (2 ** min(st["fail"], 3))
                if (not original_running() and cfg.get("otoPilot") and tc and pw and not st["paused"] and not st["blocked"]
                        and not lock.locked() and time.time() - st["last_check"] >= every):
                    async with lock:
                        s = await refresh()
                        if not s.reachable:
                            st["fail"] += 1
                        elif not s.authenticated:
                            ctx.log.info("Otomatik pilot: oturum yok, giriş deneniyor")
                            res = await client.login(tc, pw, "never", 4, progress)
                            remember(res)
                            st["fail"] = 0 if res.status in ("connected", "already_connected") else st["fail"] + 1
                        else:
                            st["fail"] = 0
            except asyncio.CancelledError:
                await client.discard_pending()
                raise
            except Exception as e:
                ctx.log.warning(f"Otomatik pilot hatası: {e.__class__.__name__}")
            await asyncio.sleep(20)

    from .radar import register
    original_running = register(ctx, st, lock)
    ctx.add_background(autopilot)
