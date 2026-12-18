import asyncio
import time
from datetime import datetime

import hashlib
import uuid

from aiohttp import web


def owner(ctx):
    name = ctx.client.username
    if not name:
        raise ValueError("Önce hesabınıza giriş yapın.")
    return hashlib.sha256(name.encode()).hexdigest()


def setup(ctx):
    def records():
        return ctx.load_settings().get(owner(ctx), [])

    async def save(request):
        body = await request.json()
        data = ctx.load_settings()
        rows = data.setdefault(owner(ctx), [])
        key = body.get("id")
        if key:
            if not any(r["id"] == key for r in rows):
                raise ValueError("Kayıt bulunamadı.")
            rows[:] = [r for r in rows if r["id"] != key]
        if not body.get("delete"):
            name = str(body.get("title", "")).strip()
            if not 1 <= len(name) <= 120:
                raise ValueError("1–120 karakterlik bir ad girin.")
            rows.append(dict(id=key or uuid.uuid4().hex, title=name, **validate(body)))
        ctx.save_settings(data)
        return web.json_response({"ok": True})

    ctx.add_route("POST", "/save", save)

    def events():
        rows = records()
        for lesson in ctx.engine.cached_lessons:
            if lesson.get("startTs"):
                rows.append(dict(id="alms-" + str(lesson["activityId"]), kind="ALMS",
                                 title=lesson["courseTitle"] + " · " + lesson["name"],
                                 at=int(lesson["startTs"] - 10800)))
        return sorted(rows, key=lambda r: r["at"])

    async def listing(request):
        return web.json_response(dict(events=events(), notify=ctx.server.notifications))

    async def reminders():
        sent = set()
        while True:
            if ctx.client.username and ctx.server.notifications and ctx.id not in ctx.server.disabled_modules:
                now = time.time()
                due = set()
                for event in events():
                    if now < event["at"] <= now + 900:
                        key = (owner(ctx), event["id"], event["at"])
                        due.add(key)
                        if key not in sent:
                            when = time.strftime("%H:%M", time.gmtime(event["at"] + 10800))
                            ctx.server.monitor.messages.put(f'{when} · {event["kind"]} · {event["title"]}'[:180])
                sent = due
            await asyncio.sleep(30)

    ctx.add_route("GET", "/list", listing)
    ctx.add_background(reminders)


def validate(body):
    if body.get("kind") not in ("Sınav", "Ödev", "Ders", "Diğer"):
        raise ValueError("Etkinlik türünü seçin.")
    dt = datetime.strptime(body.get("date", ""), "%Y-%m-%dT%H:%M")
    if not 2000 <= dt.year <= 2100:
        raise ValueError("Yıl 2000 ile 2100 arasında olmalı.")
    at = int((dt - datetime(1970, 1, 1)).total_seconds()) - 10800
    return dict(at=at, kind=body["kind"])
