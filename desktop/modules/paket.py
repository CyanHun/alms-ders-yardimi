"""Modul paketi (.zip) dogrulama ve kurma. Kod CALISTIRMAZ: sadece zip icerigini ve module.json'u inceler.

Paket bicimi (zip kokunde ya da tek bir ust klasorun icinde):
    module.json    {"id": "gsb-pulse", "title": "GSB Pulse", "version": "1.0.0", "author": "...",
                    "description": "...", "icon": "📡", "permissions": ["ALMS hesabi", "Internet"], "homepage": "..."}
    __init__.py    setup(ctx) (istege bagli)
    ui/index.html  modulun sayfasi (istege bagli)
"""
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
FIELDS = ("id", "title", "version", "author", "description", "icon", "homepage", "permissions")


class PackageError(ValueError):
    pass


def clean_meta(meta: Dict[str, Any], default_id: str = "") -> Dict[str, Any]:
    """Modul bilgisini (module.json ya da MODULE sozlugu) temiz ve guvenli bir bicime getirir."""
    mid = str(meta.get("id") or default_id).strip()
    perms = meta.get("permissions") or []
    return {
        "id": mid,
        "title": str(meta.get("title") or mid)[:60],
        "version": str(meta.get("version") or "0.1.0")[:20],
        "author": str(meta.get("author") or "")[:60],
        "description": str(meta.get("description") or "")[:600],
        "icon": str(meta.get("icon") or "")[:4],
        "homepage": str(meta.get("homepage") or "")[:200] if str(meta.get("homepage") or "").startswith("https://") else "",
        "permissions": [str(p)[:60] for p in perms][:12] if isinstance(perms, list) else [],
    }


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
    if native:
        warnings.append(f"Paket çalıştırılabilir dosya içeriyor: {', '.join(native[:3])}")
    return meta, prefix, warnings


def extract(data: bytes, prefix: str, dest: str) -> None:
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
        if os.path.exists(dest):
            shutil.rmtree(dest)
        os.replace(tmp, dest)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
