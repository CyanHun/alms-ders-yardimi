"""Kalici dosyalar: ALMS hesabi, ayarlar, ders listesi onbellegi.

Hepsi tek bir klasorde (VDS'te /config). Dosyalar atomik yazilir (once .tmp, sonra yer degistirme).
Hesap dosyasi sadece sahibinin okuyabilecegi izinle (0600) olusturulur.

Not: Masaustu uygulamasinda sifre bu dosyada DEGIL, isletim sisteminin sifre kasasinda tutulacak;
bunun icin Storage alt sinifi load_credentials/save_credentials'i degistirebilir.
"""
import json
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

log = logging.getLogger("almscore.storage")


class Storage:
    CRED = "almsp_credentials.json"
    SETTINGS = "panel_settings.json"
    COURSES = "courses_cache.json"

    def __init__(self, folder: str, env_username: str = "", env_password: str = ""):
        self.folder = folder
        self.env_username = env_username
        self.env_password = env_password

    def _path(self, name: str) -> str:
        return os.path.join(self.folder, name)

    def _read(self, name: str) -> Optional[Any]:
        try:
            with open(self._path(name), "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None

    def _write(self, name: str, data: Any, private: bool = False) -> None:
        os.makedirs(self.folder, exist_ok=True)
        tmp = self._path(name) + ".tmp"
        if private:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            f = os.fdopen(fd, "w", encoding="utf-8")
        else:
            f = open(tmp, "w", encoding="utf-8")
        with f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, self._path(name))

    # --- hesap
    def load_credentials(self) -> Tuple[str, str]:
        """Kaydedilmis hesap varsa onu, yoksa ortam degiskenlerindekini (ilk kurulum) dondurur."""
        js = self._read(self.CRED)
        if isinstance(js, dict) and js.get("username") and js.get("password"):
            return js["username"], js["password"]
        return self.env_username, self.env_password

    def save_credentials(self, username: str, password: str) -> None:
        self._write(self.CRED, {"username": username, "password": password}, private=True)

    # --- ayarlar
    def load_settings(self) -> Dict[str, Any]:
        js = self._read(self.SETTINGS)
        return js if isinstance(js, dict) else {}

    def save_settings(self, settings: Dict[str, Any]) -> None:
        try:
            self._write(self.SETTINGS, settings)
        except Exception as e:
            log.warning(f"Ayarlar kaydedilemedi: {e}")

    # --- ders listesi onbellegi (ALMS ders listesi alinamazsa son liste kullanilir)
    def load_courses(self, username: str) -> List[Dict[str, str]]:
        js = self._read(self.COURSES)
        if isinstance(js, dict) and js.get("username") == username and isinstance(js.get("courses"), list):
            return js["courses"]
        return []

    def save_courses(self, username: str, courses: List[Dict[str, str]]) -> None:
        try:
            self._write(self.COURSES, {"username": username, "courses": courses})
        except Exception:
            pass
