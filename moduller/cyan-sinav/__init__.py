"""Cyan Sınav: sınav takvimi, geri sayım ve çalışma planı."""
import re
import uuid
from datetime import datetime

from aiohttp import web

MAX_EXAMS = 200
MAX_TASKS = 100
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^\d{2}:\d{2}$")


class Invalid(ValueError):
    pass


def _new_id():
    return uuid.uuid4().hex[:12]


def _clean_text(value, field, max_len, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise Invalid(f"{field} metin olmalı.")
    value = re.sub(r"[\x00-\x1f\x7f]", " ", value).strip()
    if required and not value:
        raise Invalid(f"{field} boş olamaz.")
    if len(value) > max_len:
        raise Invalid(f"{field} en fazla {max_len} karakter olabilir.")
    return value


def _clean_id(value):
    if value is None or value == "":
        return _new_id()
    if not isinstance(value, str) or not ID_RE.match(value):
        raise Invalid("Geçersiz kayıt kimliği.")
    return value


def _clean_exam(raw):
    if not isinstance(raw, dict):
        raise Invalid("Sınav verisi geçersiz.")
    name = _clean_text(raw.get("name"), "Sınav adı", 120, required=True)
    date = raw.get("date")
    if not isinstance(date, str) or not DATE_RE.match(date):
        raise Invalid("Tarih YYYY-AA-GG biçiminde olmalı.")
    time = raw.get("time") or ""
    if not isinstance(time, str) or (time and not TIME_RE.match(time)):
        raise Invalid("Saat SS:DD biçiminde olmalı.")
    try:
        datetime.strptime(f"{date} {time or '00:00'}", "%Y-%m-%d %H:%M")
    except ValueError:
        raise Invalid("Tarih veya saat geçersiz.")
    hall = _clean_text(raw.get("hall"), "Salon", 80)
    notes = _clean_text(raw.get("notes"), "Not", 500)

    tasks_raw = raw.get("tasks") or []
    if not isinstance(tasks_raw, list):
        raise Invalid("Görev listesi geçersiz.")
    if len(tasks_raw) > MAX_TASKS:
        raise Invalid(f"Bir sınav için en fazla {MAX_TASKS} görev eklenebilir.")
    tasks, seen = [], set()
    for t in tasks_raw:
        if not isinstance(t, dict):
            raise Invalid("Görev verisi geçersiz.")
        tid = _clean_id(t.get("id"))
        if tid in seen:
            tid = _new_id()
        seen.add(tid)
        tasks.append({
            "id": tid,
            "text": _clean_text(t.get("text"), "Görev", 200, required=True),
            "done": t.get("done") is True,
        })

    return {
        "id": _clean_id(raw.get("id")),
        "name": name,
        "date": date,
        "time": time,
        "hall": hall,
        "notes": notes,
        "tasks": tasks,
    }


def _sort_key(e):
    return (e.get("date", ""), e.get("time") or "99:99", e.get("name", ""))


def setup(ctx):
    def load_rows():
        data = ctx.load_settings()
        if not isinstance(data, dict):
            return []
        rows = data.get("exams")
        if not isinstance(rows, list):
            return []
        clean = []
        for r in rows:
            try:
                clean.append(_clean_exam(r))
            except Invalid:
                continue
        return clean

    def store(rows):
        rows.sort(key=_sort_key)
        data = ctx.load_settings()
        if not isinstance(data, dict):
            data = {}
        data["exams"] = rows
        ctx.save_settings(data)
        return rows

    async def list_handler(request):
        rows = load_rows()
        rows.sort(key=_sort_key)
        return web.json_response(dict(rows=rows))

    async def save_handler(request):
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "Geçersiz JSON."}, status=400)
        if not isinstance(body, dict):
            return web.json_response({"error": "Geçersiz istek."}, status=400)

        action = body.get("action", "upsert")
        rows = load_rows()
        try:
            if action == "delete":
                eid = body.get("id")
                if not isinstance(eid, str) or not ID_RE.match(eid):
                    raise Invalid("Geçersiz kayıt kimliği.")
                new_rows = [r for r in rows if r["id"] != eid]
                if len(new_rows) == len(rows):
                    return web.json_response({"error": "Kayıt bulunamadı."}, status=404)
                rows = new_rows
            elif action == "upsert":
                exam = _clean_exam(body.get("exam"))
                for i, r in enumerate(rows):
                    if r["id"] == exam["id"]:
                        rows[i] = exam
                        break
                else:
                    if len(rows) >= MAX_EXAMS:
                        raise Invalid(f"En fazla {MAX_EXAMS} sınav kaydedilebilir.")
                    rows.append(exam)
            else:
                raise Invalid("Bilinmeyen işlem.")
        except Invalid as exc:
            return web.json_response({"error": str(exc)}, status=400)

        rows = store(rows)
        return web.json_response(dict(rows=rows))

    ctx.add_route("GET", "/list", list_handler)
    ctx.add_route("POST", "/save", save_handler)
