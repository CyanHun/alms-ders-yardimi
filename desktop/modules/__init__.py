"""Modul altyapisi: uygulamaya yeni bolumler (or. GSB Pulse) eklemek icin.

Bir modul = desktop/modules/<ad>/ klasoru:
    __init__.py   MODULE = {"id": "gsb", "title": "GSB Pulse", "icon": "📡"}
                  def setup(ctx): ...   (istege bagli: API uclari, arka plan isleri)
    ui/index.html modulun sayfasi (uygulama icinde acilir)

- API uclari ctx.add_route("GET", "/durum", handler) ile eklenir -> /api/m/<id>/durum
  (uygulamanin anahtariyla korunur; anahtar sayfaya ust pencereden verilir: parent.TOKEN).
- Ayarlar icin ctx.load_settings() / ctx.save_settings(dict) (modulun kendi dosyasi).
- Adi '_' ile baslayan klasorler yuklenmez (or. _ornek: sablon).
Ayrintilar: docs/moduller.md
"""
import importlib
import json
import logging
import os
import pkgutil
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger("almscore.modules")
_LOADED: List["Module"] = []


@dataclass
class Module:
    id: str
    title: str
    icon: str
    package: str
    ui_dir: Optional[str]
    routes: List[str] = field(default_factory=list)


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


def load_all(app, server) -> List[Module]:
    """desktop/modules altindaki modulleri bulur, setup() cagirir, arayuz klasorlerini sunar."""
    _LOADED.clear()
    for info in pkgutil.iter_modules(__path__, __name__ + "."):
        short = info.name.rsplit(".", 1)[-1]
        if short.startswith("_") or not info.ispkg:
            continue
        try:
            pkg = importlib.import_module(info.name)
            meta = getattr(pkg, "MODULE", None)
            if not meta or not meta.get("id"):
                continue
            ctx = ModuleContext(meta["id"], app, server)
            if hasattr(pkg, "setup"):
                pkg.setup(ctx)
            ui = os.path.join(os.path.dirname(pkg.__file__), "ui")
            if os.path.isdir(ui):
                app.router.add_static(f"/modules/{meta['id']}/", ui)
            _LOADED.append(Module(meta["id"], meta.get("title", meta["id"]), meta.get("icon", "🧩"), info.name,
                                  ui if os.path.isdir(ui) else None, ctx.routes))
            log.info(f"Modul yuklendi: {meta['id']} ({len(ctx.routes)} API ucu)")
        except Exception as e:
            log.error(f"Modul yuklenemedi: {short}: {e}")
    return list(_LOADED)


def loaded() -> List[Module]:
    return list(_LOADED)
