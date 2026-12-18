"""Cyan Burs modülü — yerel burs başvuru ve belge takip arka ucu."""

from datetime import datetime, timezone
import uuid
import asyncio
from aiohttp import web

ALLOWED_STATUSES = (
    "Planlanıyor",
    "Hazırlanıyor",
    "Başvuruldu",
    "Mülakat",
    "Kabul Edildi",
    "Reddedildi",
)
ALLOWED_CURRENCIES = ("TRY", "USD", "EUR")
MAX_ROWS = 200
MAX_DOCS = 30


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_text(value, max_len: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return value.strip()[:max_len]


def _validate_date(value) -> str:
    text = _clean_text(value, 10)
    if not text:
        return ""
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("Son tarih YYYY-AA-GG biçiminde olmalıdır.") from exc
    return text


def _validate_amount(value) -> float:
    if value is None or value == "":
        return 0.0
    try:
        amount = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Aylık tutar geçerli bir sayı olmalıdır.") from exc
    if not 0 <= amount <= 10_000_000:
        raise ValueError("Aylık tutar 0 ile 10.000.000 arasında olmalıdır.")
    return round(amount, 2)


def _validate_docs(raw_docs) -> list:
    if raw_docs is None:
        return []
    if not isinstance(raw_docs, list):
        raise ValueError("Belge listesi geçersiz.")
    cleaned = []
    for item in raw_docs[:MAX_DOCS]:
        if not isinstance(item, dict):
            continue
        title = _clean_text(item.get("name"), 120)
        if not title:
            continue
        doc_id = _clean_text(item.get("id"), 32) or uuid.uuid4().hex[:10]
        cleaned.append(
            {
                "id": doc_id,
                "name": title,
                "done": bool(item.get("done", False)),
            }
        )
    return cleaned


def _load_rows(ctx) -> list:
    data = ctx.load_settings()
    if not isinstance(data, dict):
        return []
    rows = data.get("rows")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict) and row.get("id")]


def _persist_rows(ctx, rows: list) -> None:
    data = ctx.load_settings()
    if not isinstance(data, dict):
        data = {}
    data["rows"] = rows
    ctx.save_settings(data)


def setup(ctx):
    """Modül HTTP uç noktalarını kaydeder."""

    async def handle_list(_request):
        rows = _load_rows(ctx)
        return web.json_response(dict(rows=rows))

    async def handle_save(request):
        try:
            payload = await request.json()
        except Exception:
            return web.json_response(
                dict(error="Geçersiz JSON isteği."), status=400
            )

        if not isinstance(payload, dict):
            return web.json_response(
                dict(error="İstek gövdesi nesne olmalıdır."), status=400
            )

        action = _clean_text(payload.get("action") or "upsert", 20)
        rows = _load_rows(ctx)

        if action == "delete":
            row_id = _clean_text(payload.get("id"), 40)
            if not row_id:
                return web.json_response(
                    dict(error="Silinecek kayıt kimliği eksik."), status=400
                )
            new_rows = [r for r in rows if r.get("id") != row_id]
            if len(new_rows) == len(rows):
                return web.json_response(
                    dict(error="Kayıt bulunamadı."), status=404
                )
            _persist_rows(ctx, new_rows)
            return web.json_response(dict(rows=new_rows))

        if action == "toggle_doc":
            row_id = _clean_text(payload.get("id"), 40)
            doc_id = _clean_text(payload.get("doc_id"), 40)
            if not row_id or not doc_id:
                return web.json_response(
                    dict(error="Kayıt veya belge kimliği eksik."), status=400
                )
            updated = False
            for row in rows:
                if row.get("id") == row_id:
                    for doc in row.get("documents", []):
                        if doc.get("id") == doc_id:
                            doc["done"] = not bool(doc.get("done", False))
                            row["updated_at"] = _now_iso()
                            updated = True
                            break
                    break
            if not updated:
                return web.json_response(
                    dict(error="Belge bulunamadı."), status=404
                )
            _persist_rows(ctx, rows)
            return web.json_response(dict(rows=rows))

        if action != "upsert":
            return web.json_response(
                dict(error="Desteklenmeyen işlem türü."), status=400
            )

        try:
            name = _clean_text(payload.get("name"), 140)
            if not name:
                raise ValueError("Burs adı zorunludur.")

            status = _clean_text(payload.get("status") or "Planlanıyor", 30)
            if status not in ALLOWED_STATUSES:
                raise ValueError("Geçersiz başvuru durumu.")

            deadline = _validate_date(payload.get("deadline"))
            amount = _validate_amount(payload.get("monthly_amount"))

            currency = _clean_text(payload.get("currency") or "TRY", 6).upper()
            if currency not in ALLOWED_CURRENCIES:
                currency = "TRY"

            documents = _validate_docs(payload.get("documents"))
            notes = _clean_text(payload.get("notes"), 2000)
        except ValueError as err:
            return web.json_response(dict(error=str(err)), status=400)

        row_id = _clean_text(payload.get("id"), 40)
        now = _now_iso()
        existing_idx = next(
            (i for i, r in enumerate(rows) if r.get("id") == row_id), None
        )

        if existing_idx is not None:
            created_at = rows[existing_idx].get("created_at") or now
            record = {
                "id": row_id,
                "name": name,
                "status": status,
                "deadline": deadline,
                "monthly_amount": amount,
                "currency": currency,
                "documents": documents,
                "notes": notes,
                "created_at": created_at,
                "updated_at": now,
            }
            rows[existing_idx] = record
        else:
            if len(rows) >= MAX_ROWS:
                return web.json_response(
                    dict(error="En fazla 200 burs kaydı eklenebilir."),
                    status=400,
                )
            record = {
                "id": uuid.uuid4().hex[:12],
                "name": name,
                "status": status,
                "deadline": deadline,
                "monthly_amount": amount,
                "currency": currency,
                "documents": documents,
                "notes": notes,
                "created_at": now,
                "updated_at": now,
            }
            rows.insert(0, record)

        _persist_rows(ctx, rows)
        return web.json_response(dict(rows=rows))

    async def reminders():
        while True:
            if (ctx.server.notifications and ctx.id not in ctx.server.disabled_modules
                    and ctx.id not in ctx.server.removed_modules):
                data = ctx.load_settings()
                today = datetime.now().date()
                seen = data.get("notified", {})
                due = {}
                for row in _load_rows(ctx):
                    if not row.get("deadline") or row.get("status") not in ALLOWED_STATUSES[:2]:
                        continue
                    days = (datetime.strptime(row["deadline"], "%Y-%m-%d").date()-today).days
                    if days in (0, 1, 7):
                        key = row["id"]
                        due[key] = row["deadline"] + "/" + str(days)
                        if seen.get(key) != due[key]:
                            left = "Bugün son gün" if not days else f"Son {days} gün"
                            ctx.server.monitor.messages.put(f'Cyan Burs · {row["name"]} · {left}')
                if seen != due:
                    data["notified"] = due
                    ctx.save_settings(data)
            await asyncio.sleep(300)

    ctx.add_background(reminders)
    ctx.add_route("GET", "/list", handle_list)
    ctx.add_route("POST", "/save", handle_save)
