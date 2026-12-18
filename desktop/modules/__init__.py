"""Modul altyapisi: uygulamaya yeni bolumler (or. GSB Pulse) eklemek icin.

Bir modul = klasor:
    module.json   (harici paketlerde zorunlu) id, title, version, author, description, icon, permissions
    __init__.py   MODULE = {"id": "gsb", "title": "GSB Pulse", "version": "1.0.0", ...}   (dahili moduller)
                  def setup(ctx): ...   (istege bagli: API uclari, arka plan isleri)
    ui/index.html modulun sayfasi (uygulama icinde acilir)

Iki kaynak vardir:
- Dahili: desktop/modules/<ad>/ (uygulamayla gelir, silinemez, kapatilabilir)
- Harici: %APPDATA%\\...\\extensions/<id>/ ('Moduller' sayfasindan .zip ile eklenir, silinebilir)

- API uclari ctx.add_route("GET", "/durum", handler) ile eklenir -> /api/m/<id>/durum
  (uygulamanin anahtariyla korunur; anahtar sayfaya ust pencereden verilir: parent.TOKEN).
- Ayarlar icin ctx.load_settings() / ctx.save_settings(dict) (modulun kendi dosyasi).
- Adi '_' ile baslayan dahili klasorler yuklenmez (or. _ornek: sablon).
- Harici moduller uygulamayla AYNI yetkiyle calisir: sadece guvenilen kaynaklardan eklenmeli.
Ayrintilar: docs/moduller/README.md
"""
import asyncio
import importlib
import importlib.util
import json
import logging
import os
import pkgutil
import shutil
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from . import paket

log = logging.getLogger("almscore.modules")
_LOADED: List["Module"] = []

# Yakinda eklenecek moduller (Moduller sayfasinda 'Kesfet' sekmesi)
CATALOG = [
    {"id": "gsb-pulse", "title": "GSB Pulse", "icon": "", "status": "Hazır",
     "description": "KYK/GSB yurt Wi-Fi'ı: tek tıkla bağlantı, canlı kota takibi, otomatik pilot. Paket: depodaki moduller/gsb-pulse "
                    "klasörü (gsb-pulse-1.0.0.zip). İndirip Modül ekle ile ekle."},
]


@dataclass
class Module:
    id: str
    title: str
    icon: str
    package: str
    ui_dir: Optional[str]
    routes: List[str] = field(default_factory=list)
    version: str = "0.1.0"
    author: str = ""
    description: str = ""
    permissions: List[str] = field(default_factory=list)
    homepage: str = ""
    builtin: bool = True
    loaded: bool = True       # setup() calistirildi, API/arayuz yollari kayitli
    path: str = ""
    error: str = ""
    pending: bool = False     # paket kuruldu/guncellendi ama calisan surum henuz eski: yeniden baslatma gerekir
    license: str = ""
    credits: str = ""
    accent: str = ""
    settings: List[Dict[str, Any]] = field(default_factory=list)  # ayar semasi (Ayarlar sekmesini olusturur)
    ctx: Any = None
    sidebar: bool = True


class ModuleContext:
    """Modullere verilen erisim: motor, ALMS istemcisi, depolama klasoru, log, API ucu ekleme."""

    def __init__(self, module_id: str, app, server):
        self.id = module_id
        self._app = app
        self.server = server
        self.engine = server.engine
        self.client = server.engine.client
        self.log = logging.getLogger(f"almscore.m.{module_id}")
        self.folder = os.path.join(server.storage.folder, "modules", module_id)
        os.makedirs(self.folder, exist_ok=True)
        self.routes: List[str] = []
        self.schema: List[Dict[str, Any]] = []   # module.json "settings" (Module.settings ile ayni)
        self._listeners: List[Callable] = []

    def on_settings_changed(self, fn: Callable) -> None:
        """Kullanici Ayarlar sekmesinde kaydedince fn() cagrilir."""
        self._listeners.append(fn)

    def save_config(self, values: Dict[str, Any]) -> None:
        saved = _read_json(os.path.join(self.folder, "config.json"))
        saved.update(values)
        tmp = os.path.join(self.folder, "config.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(saved, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(self.folder, "config.json"))

    # --- kullanicinin Ayarlar sekmesinden girdigi degerler (sema alanlari)
    def settings(self) -> Dict[str, Any]:
        """Ayar degerleri (kayitli olmayanlar icin varsayilan). 'secret' alanlari burada yoktur: secret() kullan."""
        saved = _read_json(os.path.join(self.folder, "config.json"))
        return {f["key"]: saved.get(f["key"], f.get("default")) for f in self.schema if f["type"] != "secret"}

    def secret(self, key: str) -> str:
        """'secret' turundeki bir ayarin degeri (Windows Kimlik Bilgisi Yoneticisi'nden)."""
        return self.server.storage.get_module_secret(self.id, key)

    def add_background(self, coro_fn: Callable) -> None:
        """Uygulama acilinca calisan, kapanirken iptal edilen arka plan gorevi: coro_fn() bir coroutine dondurmeli."""
        task = None

        async def _start(app):
            nonlocal task
            task = asyncio.create_task(coro_fn())

        async def _stop(app):
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        self._app.on_startup.append(_start)
        self._app.on_cleanup.append(_stop)

    def add_route(self, method: str, path: str, handler: Callable) -> None:
        full = f"/api/m/{self.id}/{path.lstrip('/')}"
        self._app.router.add_route(method.upper(), full, handler)
        self.routes.append(f"{method.upper()} {full}")

    def load_settings(self) -> Dict[str, Any]:
        try:
            with open(os.path.join(self.folder, "settings.json"), encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def save_settings(self, data: Dict[str, Any]) -> None:
        with open(os.path.join(self.folder, "settings.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)


def _read_json(path: str) -> Dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            js = json.load(f)
            return js if isinstance(js, dict) else {}
    except Exception:
        return {}


def extensions_dir(server) -> str:
    d = os.path.join(server.storage.folder, "extensions")
    os.makedirs(d, exist_ok=True)
    return d


def _register(app, server, meta: Dict[str, Any], pkg, builtin: bool, path: str, enabled: bool) -> Module:
    ui = os.path.join(os.path.dirname(pkg.__file__), "ui") if pkg is not None else os.path.join(path, "ui")
    ui_dir = ui if os.path.isdir(ui) else None
    mod = Module(meta["id"], meta["title"], meta["icon"], getattr(pkg, "__name__", ""), ui_dir, [], meta["version"],
                 meta["author"], meta["description"], meta["permissions"], meta["homepage"], builtin, False, path,
                 license=meta["license"], credits=meta["credits"], accent=meta["accent"], settings=meta["settings"])
    mod.sidebar = meta.get("sidebar", True)
    if not enabled:
        return mod  # kapali modul calistirilmaz; acilinca yeniden baslatma gerekir
    ctx = ModuleContext(meta["id"], app, server)
    ctx.schema, mod.ctx = meta["settings"], ctx
    if hasattr(pkg, "setup"):
        pkg.setup(ctx)
    if ui_dir:
        app.router.add_static(f"/modules/{meta['id']}/", ui_dir)
    mod.routes, mod.loaded = ctx.routes, True
    return mod


def _load_external(folder: str, mid: str):
    spec = importlib.util.spec_from_file_location(f"cyan_ext_{mid.replace('-', '_')}", os.path.join(folder, "__init__.py"),
                                                  submodule_search_locations=[folder])
    pkg = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = pkg
    spec.loader.exec_module(pkg)
    return pkg


def load_all(app, server) -> List[Module]:
    """Dahili ve harici modulleri bulur, setup() cagirir, arayuz klasorlerini sunar."""
    _LOADED.clear()
    disabled = server.disabled_modules
    for info in pkgutil.iter_modules(__path__, __name__ + "."):
        short = info.name.rsplit(".", 1)[-1]
        if short.startswith("_") or not info.ispkg:
            continue
        try:
            pkg = importlib.import_module(info.name)
            raw = getattr(pkg, "MODULE", None)
            if not raw or not raw.get("id"):
                continue
            meta = paket.clean_meta(raw)
            _LOADED.append(_register(app, server, meta, pkg, True, os.path.dirname(pkg.__file__),
                                     meta["id"] not in disabled))
            log.info(f"Dahili modul: {meta['id']} ({len(_LOADED[-1].routes)} API ucu)")
        except Exception as e:
            log.error(f"Modul yuklenemedi: {short}: {e}")
    from .trust import trusted
    sys.dont_write_bytecode = True
    ext = extensions_dir(server)
    builtin_ids = {m.id for m in _LOADED}
    for name in sorted(os.listdir(ext)):
        folder = os.path.join(ext, name)
        try:
            with open(os.path.join(folder, "module.json"), encoding="utf-8-sig") as f:
                meta = paket.clean_meta(json.load(f), default_id=name)
            if not paket.ID_RE.match(meta["id"]) or meta["id"] in builtin_ids or meta["id"] != name:
                raise ValueError("gecersiz ya da cakisan modul kimligi")
        except FileNotFoundError:
            continue
        except Exception as e:
            log.error(f"Harici modul okunamadi: {name}: {e}")
            continue
        try:
            if not trusted(folder) or os.environ.get("CYAN_SAFE_MODE") == "1":
                disabled.add(name)
                mod = _register(app, server, meta, None, False, folder, False)
                mod.ui_dir = None
                mod.error = "Güvenli mod veya onaysız paket. Modülü mağazadan ya da ZIP ile yeniden kurun."
                _LOADED.append(mod)
                continue
            pkg = _load_external(folder, meta["id"]) if meta["id"] not in disabled else None
            _LOADED.append(_register(app, server, meta, pkg, False, folder, meta["id"] not in disabled))
            log.info(f"Harici modul: {meta['id']} {meta['version']} ({len(_LOADED[-1].routes)} API ucu)")
        except Exception as e:
            log.error(f"Harici modul yuklenemedi: {name}: {e}")
            m = Module(meta["id"], meta["title"], meta["icon"], "", None, [], meta["version"], meta["author"],
                       meta["description"], meta["permissions"], meta["homepage"], False, False, folder, str(e)[:300],
                       license=meta["license"], credits=meta["credits"], accent=meta["accent"], settings=meta["settings"])
            _LOADED.append(m)
    return list(_LOADED)


def loaded() -> List[Module]:
    return list(_LOADED)


def get(module_id: str) -> Optional[Module]:
    return next((m for m in _LOADED if m.id == module_id), None)


def remove_external(server, module_id: str, delete_data: bool) -> None:
    m = get(module_id)
    if not m:
        raise ValueError("Böyle bir modül yok.")
    if m.builtin:
        raise ValueError("Uygulamayla gelen modüller silinemez; istersen devre dışı bırakabilirsin.")
    ext_root = os.path.realpath(extensions_dir(server))
    folder = os.path.realpath(m.path)
    if os.path.dirname(folder) != ext_root:
        raise ValueError("Modül klasörü beklenen yerde değil.")
    shutil.rmtree(folder, ignore_errors=False)
    if delete_data:
        shutil.rmtree(os.path.join(server.storage.folder, "modules", module_id), ignore_errors=True)
    _LOADED.remove(m)
    server.removed_modules.add(module_id)


def mark_installed(server, meta: Dict[str, Any], folder: str) -> Module:
    """Yeni kurulan paketi listeye ekler (yeniden baslatilana kadar calismaz)."""
    m = get(meta["id"])
    if m:
        m.pending = True
        m.version, m.title, m.author, m.description = meta["version"], meta["title"], meta["author"], meta["description"]
        m.permissions, m.homepage = meta["permissions"], meta["homepage"]
        m.license, m.credits, m.accent = meta["license"], meta["credits"], meta["accent"]
        return m
    ui = os.path.join(folder, "ui")
    m = Module(meta["id"], meta["title"], meta["icon"], "", ui if os.path.isdir(ui) else None, [], meta["version"],
               meta["author"], meta["description"], meta["permissions"], meta["homepage"], False, False, folder, "", True,
               meta["license"], meta["credits"], meta["accent"], meta["settings"])
    _LOADED.append(m)
    return m
