"""Masaustu depolamasi: sifre Windows'un sifre kasasinda, digerleri uygulama klasorunde.

- ALMS sifresi: Windows Kimlik Bilgisi Yoneticisi (keyring -> WinVault). Kasa Windows hesabina bagli,
  DPAPI ile sifrelidir; baska bir Windows kullanicisi ya da baska bir bilgisayar okuyamaz. Dosyaya ASLA yazilmaz.
- Kullanici adi, ayarlar, ders onbellegi: %APPDATA%\\ALMS Ders Izleme (gizli bilgi icermez).
"""
import json
import os
from typing import Any, Optional, Tuple

from almscore.storage import Storage

APP_NAME = "ALMS Ders İzleme"
KEYRING_SERVICE = "ALMS Ders Izleme"


def default_folder() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_NAME)


class SecureStorage(Storage):
    ACCOUNT = "account.json"  # sadece kullanici adi

    def __init__(self, folder: Optional[str] = None, keyring_backend: Any = None):
        super().__init__(folder or default_folder())
        if keyring_backend is None:
            import keyring as keyring_backend  # noqa: N813
        self.kr = keyring_backend

    def load_credentials(self) -> Tuple[str, str]:
        js = self._read(self.ACCOUNT)
        username = js.get("username", "") if isinstance(js, dict) else ""
        if not username:
            return "", ""
        try:
            password = self.kr.get_password(KEYRING_SERVICE, username) or ""
        except Exception:
            password = ""
        return username, password

    def save_credentials(self, username: str, password: str) -> None:
        old = self.load_credentials()[0]
        self.kr.set_password(KEYRING_SERVICE, username, password)
        self._write(self.ACCOUNT, {"username": username})
        if old and old != username:
            self._delete_password(old)

    def forget_credentials(self) -> None:
        """Hesabi tamamen unutur: kasadaki sifre ve kullanici adi silinir."""
        username = self.load_credentials()[0]
        if username:
            self._delete_password(username)
        try:
            os.remove(self._path(self.ACCOUNT))
        except FileNotFoundError:
            pass

    def _delete_password(self, username: str) -> None:
        try:
            self.kr.delete_password(KEYRING_SERVICE, username)
        except Exception:
            pass

    def log_dir(self) -> str:
        d = os.path.join(self.folder, "logs")
        os.makedirs(d, exist_ok=True)
        return d


def read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
