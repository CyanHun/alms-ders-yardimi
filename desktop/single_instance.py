"""Uygulamanin tek kopya calismasi: ayni hesapla iki kopya birbirinin bolmelerini/indirmelerini bozmasin.

Uygulama klasorundeki bir kilit dosyasi isletim sistemi kilidiyle tutulur; uygulama kapaninca (cokse bile)
kilit kendiliginden birakilir.
"""
import os
from typing import Optional


class InstanceLock:
    def __init__(self, folder: str, name: str = "app.lock"):
        self.path = os.path.join(folder, name)
        self._fh = None

    def acquire(self) -> bool:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fh = open(self.path, "a+b")
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:  # pragma: no cover
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._fh = fh
        return True

    def release(self) -> None:
        if self._fh:
            try:
                if os.name == "nt":
                    import msvcrt
                    self._fh.seek(0)
                    msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            self._fh.close()
            self._fh = None


def message_box(text: str, title: str = "Cyan Ders Yardımcısı") -> None:
    """Konsol olmayan pakette kullaniciya mesaj gostermek icin Windows mesaj kutusu."""
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)
            return
        except Exception:
            pass
    print(text)


def already_running(folder: str) -> Optional[InstanceLock]:
    """Kilidi alabilirse kilidi dondurur; uygulama zaten aciksa None."""
    lock = InstanceLock(folder)
    return lock if lock.acquire() else None
