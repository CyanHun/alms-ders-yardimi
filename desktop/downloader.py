"""Materyal indirme yoneticisi: sadece kullanicinin sectigi dosyalari indirir.

Klasor duzeni:  <ana klasor>/<Ders adi>/[<Hafta>/]<dosya>
- Ana klasor: varsayilan uygulamanin klasorundeki 'Indirilenler' (ya da kullanicinin sectigi yer).
- Haftalara ayir acik degilse dosya dogrudan ders klasorune iner.
- Ayni boyutta dosya zaten varsa atlanir; ayni adda farkli dosya varsa 'ad (2).uzanti' olarak kaydedilir.
"""
import asyncio
import logging
import os
import re
import sys
import time
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger("almscore.download")

INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
MAX_PART = 120
CONCURRENCY = 3


def safe_name(name: str, fallback: str = "adsiz") -> str:
    """Windows'ta gecerli dosya/klasor adi."""
    n = INVALID.sub("_", (name or "").strip())
    n = re.sub(r"\s+", " ", n).rstrip(" .")
    if not n:
        n = fallback
    stem, dot, ext = n.rpartition(".") if "." in n[1:] else (n, "", "")
    if (stem or n).split(".")[0].upper() in RESERVED:
        n = "_" + n
    if len(n) > MAX_PART:
        if dot and len(ext) <= 10:
            n = stem[:MAX_PART - len(ext) - 1].rstrip(" .") + "." + ext
        else:
            n = n[:MAX_PART].rstrip(" .")
    return n


def target_path(base: str, item: Dict[str, Any], split_weeks: bool) -> str:
    parts = [base, safe_name(item["courseTitle"], "Ders")]
    if split_weeks:
        parts.append(safe_name(item.get("weekName") or "Genel", "Genel"))
    parts.append(safe_name(item["fileName"], item.get("key", "dosya")))
    return os.path.join(*parts)


def unique_path(path: str) -> str:
    if not os.path.exists(path):
        return path
    root, ext = os.path.splitext(path)
    i = 2
    while os.path.exists(f"{root} ({i}){ext}"):
        i += 1
    return f"{root} ({i}){ext}"


def app_folder() -> str:
    """Uygulamanin klasoru: paketlenmis surumde .exe'nin yani, gelistirmede deponun koku."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def is_installed() -> bool:
    """Kurulum programiyla kurulmus mu (kurulum.json uygulama klasorunde)?"""
    return os.path.exists(os.path.join(app_folder(), "kurulum.json"))


def default_download_dir() -> str:
    """Tasinabilir surumde uygulamanin yaninda; kurulu surumde (gizli klasorde oldugu icin) Belgeler'de."""
    if is_installed():
        return os.path.join(os.path.expanduser("~"), "Documents", "ALMS Ders İzleme", "İndirilenler")
    return os.path.join(app_folder(), "İndirilenler")


def windows_downloads_dir() -> str:
    return os.path.join(os.path.expanduser("~"), "Downloads")


class DownloadManager:
    def __init__(self, client: Any, settings: Callable[[], Dict[str, Any]]):
        self.client = client
        self.settings = settings  # {"downloadDir": ..., "splitWeeks": bool}
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self.order: List[str] = []
        self._queue: "asyncio.Queue[str]" = asyncio.Queue()
        self._workers: List[asyncio.Task] = []

    def _ensure_workers(self) -> None:
        self._workers = [w for w in self._workers if not w.done()]
        while len(self._workers) < CONCURRENCY:
            self._workers.append(asyncio.create_task(self._worker()))

    def enqueue(self, items: List[Dict[str, Any]]) -> int:
        """Secilen dosyalari kuyruga ekler (zaten kuyrukta/indiriliyorsa tekrar eklenmez)."""
        st = self.settings()
        base, split = st["downloadDir"], bool(st.get("splitWeeks", True))
        added = 0
        for it in items:
            job = self.jobs.get(it["key"])
            if job and job["status"] in ("queued", "downloading"):
                continue
            self.jobs[it["key"]] = {"key": it["key"], "item": it, "status": "queued", "bytes": 0,
                                    "total": it.get("size") or 0, "path": target_path(base, it, split),
                                    "error": None, "ts": time.time()}
            if it["key"] in self.order:
                self.order.remove(it["key"])
            self.order.append(it["key"])
            self._queue.put_nowait(it["key"])
            added += 1
        if added:
            self._ensure_workers()
            log.info(f"Indirme kuyruguna {added} dosya eklendi ({'haftalara ayrilarak' if split else 'ders klasorune'}): {base}")
        return added

    async def _worker(self) -> None:
        while True:
            key = await self._queue.get()
            job = self.jobs.get(key)
            if not job or job["status"] != "queued":
                continue
            await self._download(job)

    async def _download(self, job: Dict[str, Any]) -> None:
        it, path = job["item"], job["path"]
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if os.path.exists(path) and it.get("size") and os.path.getsize(path) == it["size"]:
                job.update(status="skipped", bytes=it["size"])
                log.info(f"Zaten var, atlandi: {path}")
                return
            path = job["path"] = unique_path(path)
            job["status"] = "downloading"

            def progress(done: int, total: int) -> None:
                job["bytes"] = done
                if total:
                    job["total"] = total
            n = await self.client.download_file(it["filePath"], path, progress)
            job.update(status="done", bytes=n)
            log.info(f"Indirildi: {it['courseTitle']} / {it['fileName']} ({n} bayt)")
        except asyncio.CancelledError:
            job.update(status="error", error="iptal edildi")
            raise
        except Exception as e:
            job.update(status="error", error=str(e)[:200])
            log.warning(f"Indirilemedi: {it['fileName']}: {e}")

    def public(self) -> Dict[str, Any]:
        jobs = [self.jobs[k] for k in self.order[-300:]]
        counts: Dict[str, int] = {}
        for j in self.jobs.values():
            counts[j["status"]] = counts.get(j["status"], 0) + 1
        return {
            "counts": counts,
            "jobs": [{"key": j["key"], "fileName": j["item"]["fileName"], "courseTitle": j["item"]["courseTitle"],
                      "weekName": j["item"].get("weekName"), "status": j["status"], "bytes": j["bytes"],
                      "total": j["total"], "path": j["path"], "error": j["error"]} for j in reversed(jobs)],
        }

    def clear_finished(self) -> None:
        for k in [k for k, j in self.jobs.items() if j["status"] in ("done", "skipped", "error")]:
            self.jobs.pop(k, None)
            if k in self.order:
                self.order.remove(k)

    async def cancel_all(self) -> int:
        """Siradaki ve suren tum indirmeleri hemen iptal eder (yarim dosyalar silinir). Iptal edilen sayiyi dondurur."""
        n = sum(1 for j in self.jobs.values() if j["status"] in ("queued", "downloading"))
        for w in self._workers:
            w.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers = []
        while not self._queue.empty():
            self._queue.get_nowait()
        for j in self.jobs.values():
            if j["status"] in ("queued", "downloading"):
                j.update(status="error", error="hesap değişti, iptal edildi")
        return n

    async def stop(self) -> None:
        for w in self._workers:
            w.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)


def open_in_explorer(path: str) -> None:
    """Klasoru (ya da dosyanin klasorunu) Windows Gezgini'nde acar."""
    target = path if os.path.isdir(path) else os.path.dirname(path)
    os.makedirs(target, exist_ok=True)
    if hasattr(os, "startfile"):
        os.startfile(target)  # noqa: S606 - kullanicinin kendi klasoru
    else:  # pragma: no cover
        import subprocess
        subprocess.Popen(["xdg-open", target])
