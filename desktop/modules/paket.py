"""Modul paketi (.zip) dogrulama ve kurma. Kod CALISTIRMAZ: sadece zip icerigini ve module.json'u inceler.

Paket bicimi (zip kokunde ya da tek bir ust klasorun icinde):
    module.json    {"id": "gsb-pulse", "title": "GSB Pulse", "version": "1.0.0", "author": "...",
                    "description": "...", "icon": "📡", "permissions": ["ALMS hesabi", "Internet"], "homepage": "..."}
    __init__.py    setup(ctx) (istege bagli)
    ui/index.html  modulun sayfasi (istege bagli)
"""
import base64
import io
import json
import os
import re
import shutil
import tempfile
import zipfile
from typing import Any, Dict, List, Set, Tuple

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")
VER_RE = re.compile(r"^\d+(\.\d+){0,3}$")
MAX_ZIP = 20 * 1024 * 1024
MAX_UNPACKED = 60 * 1024 * 1024
MAX_FILES = 400
NATIVE_EXT = (".exe", ".dll", ".pyd", ".so", ".bat", ".cmd", ".ps1", ".vbs", ".msi", ".scr")
FIELDS = ("id", "title", "version", "author", "description", "icon", "homepage", "permissions", "license", "credits",
          "accent", "settings")
IMAGE_EXT = (".svg", ".png", ".webp", ".jpg", ".jpeg")
SETTING_TYPES = ("toggle", "number", "text", "select", "secret")
KEY_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]{0,39}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class PackageError(ValueError):
    pass


def clean_icon(raw: Any) -> str:
    """Simge: kisa bir emoji/karakter ya da modulun ui/ klasorundeki bir resim dosyasi (ornek: icon.svg)."""
    s = str(raw or "").strip()
    if s.lower().endswith(IMAGE_EXT):
        return s if re.match(r"^[A-Za-z0-9_./-]{1,60}$", s) and ".." not in s and not s.startswith("/") else ""
    return s[:4]


def preview_names(raw):
    if not isinstance(raw, list):
        return []
    return [n for n in raw if isinstance(n, str) and re.fullmatch(
        r"[a-zA-Z0-9_-]{1,60}\.(png|jpg|jpeg|webp)", n)][:4]


def preview_data(names, read):
    images = []
    for name in preview_names(names):
        try:
            data = read(name)
        except (OSError, KeyError):
            continue
        if 0 < len(data) <= 600000:
            ext = name.split(".")[-1].replace("jpg", "jpeg")
            images.append(f"data:image/{ext};base64," + base64.b64encode(data).decode("ascii"))
    return images


def _numeric(value, key, integer=False):
    import math
    try:
        result = int(value) if integer else float(value)
        if math.isfinite(result):
            return result
    except (ValueError, TypeError, OverflowError):
        pass
    raise PackageError(f"Ge\u00e7ersiz say\u0131sal ayar: {key}")


def clean_settings(raw: Any) -> List[Dict[str, Any]]:
    """Modulun ayar semasi: [{"key","label","type","default",...}]. Gecersiz alanlar PackageError verir."""
    if raw in (None, []):
        return []
    if not isinstance(raw, list) or len(raw) > 40:
        raise PackageError("settings bir liste olmalı (en fazla 40 alan).")
    out, seen = [], set()
    for f in raw:
        if not isinstance(f, dict) or not KEY_RE.match(str(f.get("key") or "")):
            raise PackageError("Her ayar alanının geçerli bir 'key' değeri olmalı (harf ile başlar, harf/rakam/_).")
        key, typ = str(f["key"]), str(f.get("type") or "text")
        if key in seen or typ not in SETTING_TYPES:
            raise PackageError(f"Ayar alanı '{key}': tekrar eden anahtar ya da bilinmeyen tür ({', '.join(SETTING_TYPES)}).")
        seen.add(key)
        item: Dict[str, Any] = {"key": key, "type": typ, "label": str(f.get("label") or key)[:80],
                                "help": str(f.get("help") or "")[:300], "group": str(f.get("group") or "")[:40]}
        if typ == "toggle":
            item["default"] = bool(f.get("default", False))
        elif typ == "number":
            lo, hi = _numeric(f.get("min", 0), key), _numeric(f.get("max", 1_000_000), key)
            if lo > hi:
                raise PackageError(f"Ayar alanı '{key}': min, max'tan büyük olamaz.")
            item.update(min=lo, max=hi, step=_numeric(f.get("step", 1), key), unit=str(f.get("unit") or "")[:10],
                        default=min(max(_numeric(f.get("default", lo), key), lo), hi))
        elif typ == "select":
            opts = [{"value": str(o.get("value")), "label": str(o.get("label") or o.get("value"))[:60]}
                    for o in (f.get("options") or []) if isinstance(o, dict) and o.get("value") is not None][:20]
            if not opts:
                raise PackageError(f"Ayar alanı '{key}': select için options gerekli.")
            item["options"] = opts
            item["default"] = str(f.get("default", opts[0]["value"]))
            if item["default"] not in {o["value"] for o in opts}:
                item["default"] = opts[0]["value"]
        elif typ == "text":
            item.update(default=str(f.get("default") or "")[:200], maxLength=min(_numeric(f.get("maxLength", 200), key, integer=True), 500),
                        placeholder=str(f.get("placeholder") or "")[:80])
        else:  # secret: Windows kasasinda saklanir, ayar dosyasina yazilmaz
            item.update(maxLength=min(_numeric(f.get("maxLength", 200), key, integer=True), 500), placeholder=str(f.get("placeholder") or "")[:80])
        out.append(item)
    return out


def clean_meta(meta: Dict[str, Any], default_id: str = "") -> Dict[str, Any]:
    """Modul bilgisini (module.json ya da MODULE sozlugu) temiz ve guvenli bir bicime getirir."""
    mid = str(meta.get("id") or default_id).strip()
    perms = meta.get("permissions") or []
    accent = str(meta.get("accent") or "")
    return {
        "id": mid,
        "title": str(meta.get("title") or mid)[:60],
        "version": str(meta.get("version") or "0.1.0")[:20],
        "author": str(meta.get("author") or "")[:60],
        "description": str(meta.get("description") or "")[:600],
        "screenshots": preview_names(meta.get("screenshots")),
        "sidebar": meta.get("sidebar", True) is not False,
        "icon": clean_icon(meta.get("icon")),
        "license": str(meta.get("license") or "")[:40],
        "credits": str(meta.get("credits") or "")[:300],
        "accent": accent if COLOR_RE.match(accent) else "",
        "settings": clean_settings(meta.get("settings")),
        "homepage": str(meta.get("homepage") or "")[:200] if str(meta.get("homepage") or "").startswith("https://") else "",
        "permissions": [str(p)[:60] for p in perms][:12] if isinstance(perms, list) else [],
    }


def validate_values(schema: List[Dict[str, Any]], values: Dict[str, Any]) -> Dict[str, Any]:
    """Ayarlar sekmesinden gelen degerleri sema ile dogrular. 'secret' alanlari bu sozlukte donmez."""
    out: Dict[str, Any] = {}
    by_key = {f["key"]: f for f in schema}
    for key, val in (values or {}).items():
        f = by_key.get(key)
        if not f or f["type"] == "secret":
            raise ValueError(f"Bilinmeyen ayar: {key}")
        t = f["type"]
        if t == "toggle":
            out[key] = bool(val)
        elif t == "number":
            try:
                n = float(val)
            except (TypeError, ValueError):
                raise ValueError(f"'{f['label']}' bir sayı olmalı.")
            if not (f["min"] <= n <= f["max"]):
                raise ValueError(f"'{f['label']}' {f['min']:g} ile {f['max']:g} arasında olmalı.")
            out[key] = int(n) if n == int(n) and float(f["step"]) == int(f["step"]) else n
        elif t == "select":
            if str(val) not in {o["value"] for o in f["options"]}:
                raise ValueError(f"'{f['label']}' için geçersiz seçim.")
            out[key] = str(val)
        else:
            out[key] = str(val or "")[:f["maxLength"]].strip()
    return out


def _safe(name: str) -> bool:
    n = name.replace("\\", "/")
    return not (n.startswith("/") or re.match(r"^[A-Za-z]:", n) or ".." in n.split("/"))


def inspect_zip(data: bytes, reserved_ids: Set[str]) -> Tuple[Dict[str, Any], str, List[str]]:
    """Paketi inceler. (modul bilgisi, zip ici onek, uyarilar) dondurur; sorun varsa PackageError atar."""
    if len(data) > MAX_ZIP:
        raise PackageError("Paket çok büyük (en fazla 20 MB).")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise PackageError("Bu bir .zip dosyası değil.")
    infos = [i for i in z.infolist() if not i.is_dir()]
    if not infos or len(infos) > MAX_FILES:
        raise PackageError(f"Paket boş ya da çok fazla dosya içeriyor (en fazla {MAX_FILES}).")
    if sum(i.file_size for i in infos) > MAX_UNPACKED:
        raise PackageError("Paketin açılmış boyutu çok büyük (en fazla 60 MB).")
    for i in infos:
        if not _safe(i.filename):
            raise PackageError(f"Paket güvenli olmayan bir yol içeriyor: {i.filename[:60]}")
    names = [i.filename.replace("\\", "/") for i in infos]
    prefix = ""
    if "module.json" not in names:
        tops = {n.split("/", 1)[0] for n in names if "/" in n}
        if len(tops) == 1 and f"{next(iter(tops))}/module.json" in names:
            prefix = next(iter(tops)) + "/"
        else:
            raise PackageError("Pakette module.json bulunamadı.")
    if prefix + "__init__.py" not in names:
        raise PackageError("Pakette __init__.py bulunamadı.")
    try:
        raw = json.loads(z.read(prefix + "module.json").decode("utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError
    except Exception:
        raise PackageError("module.json okunamadı (geçerli bir JSON değil).")
    meta = clean_meta(raw)
    if not ID_RE.match(meta["id"]):
        raise PackageError("Modül kimliği (id) küçük harf, rakam ve tire içermeli, 2-40 karakter olmalı.")
    if meta["id"] in reserved_ids:
        raise PackageError(f"'{meta['id']}' kimliği uygulamayla gelen bir modüle ait, başka bir kimlik seçin.")
    if not VER_RE.match(meta["version"]):
        raise PackageError("Sürüm numarası 1.0.0 gibi olmalı.")
    warnings = []
    native = [n for n in names if n.lower().endswith(NATIVE_EXT)]
    if native or any(n.lower().endswith((".com", ".pyc", ".pyo")) for n in names):
        raise PackageError("Derlenmiş kod ve harici çalıştırılabilir dosyalar kabul edilmiyor.")
    return meta, prefix, warnings


def extract(data: bytes, prefix: str, dest: str, expected=None) -> None:
    """Paketi dest klasorune acar (varsa eski surumun yerine gecer)."""
    tmp = tempfile.mkdtemp(prefix="modul-", dir=os.path.dirname(dest))
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for i in z.infolist():
                n = i.filename.replace("\\", "/")
                if i.is_dir() or not n.startswith(prefix):
                    continue
                rel = n[len(prefix):]
                if not rel or not _safe(rel):
                    continue
                out = os.path.join(tmp, *rel.split("/"))
                if os.path.commonpath([tmp, os.path.abspath(out)]) != tmp:
                    raise PackageError("Güvenli olmayan dosya yolu.")
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with z.open(i) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        from .trust import fingerprint
        actual = fingerprint(tmp)
        if expected and actual != expected:
            raise PackageError("Paket incelenen sürümle eşleşmiyor.")
        old = tmp + "-old"
        if os.path.exists(dest):
            os.rename(dest, old)
        try:
            os.replace(tmp, dest)
        except Exception:
            if os.path.exists(old):
                os.rename(old, dest)
            raise
        shutil.rmtree(old, ignore_errors=True)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
