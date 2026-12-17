"""Masaustu depolamasi: sifre Windows'un sifre kasasinda, digerleri uygulama klasorunde.

- ALMS sifresi: Windows Kimlik Bilgisi Yoneticisi (keyring -> WinVault). Kasa Windows hesabina bagli,
  DPAPI ile sifrelidir; baska bir Windows kullanicisi ya da baska bir bilgisayar okuyamaz. Dosyaya ASLA yazilmaz.
- Hesap listesi (sadece kullanici adlari), ayarlar, ders onbellegi: %APPDATA%\\ALMS Ders Izleme (gizli bilgi icermez).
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
    """Coklu hesap: hesap listesi accounts.json'da (sadece kullanici adi + gorunen ad), her hesabin sifresi
    kasada ayri kayit. 'Etkin' hesap motorun kullandigi hesaptir."""
    ACCOUNT = "account.json"    # eski surum: tek hesap (ilk acilista accounts.json'a tasinir)
    ACCOUNTS = "accounts.json"  # {"active": "...", "accounts": [{"username", "name"}]}

    def __init__(self, folder: Optional[str] = None, keyring_backend: Any = None):
        super().__init__(folder or default_folder())
        if keyring_backend is None:
            import keyring as keyring_backend  # noqa: N813
        self.kr = keyring_backend

    def _accounts_doc(self) -> dict:
        js = self._read(self.ACCOUNTS)
        if isinstance(js, dict) and isinstance(js.get("accounts"), list):
            return {"active": str(js.get("active") or ""),
                    "accounts": [a for a in js["accounts"] if isinstance(a, dict) and a.get("username")]}
        old = self._read(self.ACCOUNT)  # eski tek hesaplı surumden tasi
        if isinstance(old, dict) and old.get("username"):
            doc = {"active": old["username"], "accounts": [{"username": old["username"], "name": ""}]}
            self._write(self.ACCOUNTS, doc)
            try:
                os.remove(self._path(self.ACCOUNT))
            except OSError:
                pass
            return doc
        return {"active": "", "accounts": []}

    def list_accounts(self) -> list:
        doc = self._accounts_doc()
        return [{"username": a["username"], "name": a.get("name", ""), "active": a["username"] == doc["active"]}
                for a in doc["accounts"]]

    def get_password(self, username: str) -> str:
        try:
            return self.kr.get_password(KEYRING_SERVICE, username) or ""
        except Exception:
            return ""

    def has_account(self, username: str) -> bool:
        return any(a["username"] == username for a in self._accounts_doc()["accounts"])

    def set_account_name(self, username: str, name: str) -> None:
        doc = self._accounts_doc()
        for a in doc["accounts"]:
            if a["username"] == username and name and a.get("name") != name:
                a["name"] = name
                self._write(self.ACCOUNTS, doc)

    def set_active(self, username: str) -> None:
        doc = self._accounts_doc()
        if any(a["username"] == username for a in doc["accounts"]):
            doc["active"] = username
            self._write(self.ACCOUNTS, doc)

    def remove_account(self, username: str) -> None:
        """Hesabi listeden ve kasadan siler. Etkin hesapsa etkin hesap kalmaz."""
        doc = self._accounts_doc()
        doc["accounts"] = [a for a in doc["accounts"] if a["username"] != username]
        if doc["active"] == username:
            doc["active"] = ""
        self._write(self.ACCOUNTS, doc)
        self._delete_password(username)

    def load_credentials(self) -> Tuple[str, str]:
        username = self._accounts_doc()["active"]
        if not username:
            return "", ""
        return username, self.get_password(username)

    def save_credentials(self, username: str, password: str) -> None:
        """Hesabi ekler/gunceller ve etkin yapar. Diger hesaplarin sifresi silinmez."""
        self.kr.set_password(KEYRING_SERVICE, username, password)
        doc = self._accounts_doc()
        if not any(a["username"] == username for a in doc["accounts"]):
            doc["accounts"].append({"username": username, "name": ""})
        doc["active"] = username
        self._write(self.ACCOUNTS, doc)

    def forget_credentials(self) -> None:
        """Etkin hesabi unutur: kasadaki sifre ve listedeki kayit silinir."""
        username = self._accounts_doc()["active"]
        if username:
            self.remove_account(username)

    # --- modullerin 'secret' ayarlari (ayni kasa, ayri servis adi)
    def _module_service(self, module_id: str) -> str:
        return f"Cyan Ders Yardimcisi Modul {module_id}"

    def get_module_secret(self, module_id: str, key: str) -> str:
        try:
            return self.kr.get_password(self._module_service(module_id), key) or ""
        except Exception:
            return ""

    def set_module_secret(self, module_id: str, key: str, value: str) -> None:
        if value:
            self.kr.set_password(self._module_service(module_id), key, value)
        else:
            try:
                self.kr.delete_password(self._module_service(module_id), key)
            except Exception:
                pass

    def forget_all(self) -> None:
        """Kayitli tum hesaplari kasadan ve listeden siler (kaldirma sirasinda)."""
        for a in self._accounts_doc()["accounts"]:
            self._delete_password(a["username"])
        self._write(self.ACCOUNTS, {"active": "", "accounts": []})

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
