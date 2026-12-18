from decimal import Decimal, ROUND_CEILING, InvalidOperation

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

    async def listing(request):
        rows = records()
        scored = [r for r in rows if r["score"] is not None]
        credits = sum(r["credit"] for r in scored)
        avg = sum(r["score"] * r["credit"] for r in scored) / credits if credits else None
        return web.json_response(dict(rows=rows, average=round(avg, 2) if credits else None))

    ctx.add_route("GET", "/list", listing)


def validate(body):
    def value(key, low=0, high=100):
        try:
            n = Decimal(str(body.get(key)))
            if n.is_finite() and low <= n <= high:
                return n
        except InvalidOperation:
            pass
        raise ValueError(f"Değer {low} ile {high} arasında olmalı.")

    mid, weight = value("mid"), value("weight", 0, 99)
    target, minimum, credit = value("target"), value("minimum"), value("credit", 1)
    final = None if body.get("final") in (None, "") else value("final")
    needed = max(minimum, (100 * target - mid * weight) / (100 - weight))
    score = None if final is None else (mid * weight + final * (100 - weight)) / 100
    return dict(mid=float(mid), weight=float(weight), target=float(target), minimum=float(minimum),
                credit=float(credit), final=None if final is None else float(final),
                score=None if score is None else float(score),
                passed=score is not None and score >= target and final >= minimum,
                needed=int(needed.to_integral_value(rounding=ROUND_CEILING)))
