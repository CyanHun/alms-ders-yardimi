"""ALMS Ders Izleme masaustu uygulamasi: baslatici.

Kullanim:
  python -m desktop.app              # uygulama penceresi (pywebview / WebView2)
  python -m desktop.app --tarayici   # varsayilan tarayicida ac
  python -m desktop.app --demo       # sahte verilerle (ALMS'ye baglanmaz, gercek sifre kasasina dokunmaz)

Motor ve yerel sunucu ayri bir is parcaciginda (asyncio) calisir; pencere ana is parcaciginda.
Pencere kapaninca acik dersler duraklatilip duzgunce kapatilir.
"""
import argparse
import asyncio
import logging
import os
import threading
import webbrowser

from almscore import AlmsClient, Engine

from .app_server import AppServer, setup_logging
from .secure_storage import SecureStorage, default_folder

log = logging.getLogger("almscore.app")


class MemoryKeyring:
    """Demo icin bellekte sahte sifre kasasi (gercek Windows kasasina yazilmaz)."""

    def __init__(self):
        self.d = {}

    def get_password(self, s, u):
        return self.d.get((s, u))

    def set_password(self, s, u, p):
        self.d[(s, u)] = p

    def delete_password(self, s, u):
        self.d.pop((s, u), None)


def build(demo: bool):
    if demo:
        from .demo import DemoClient, DemoPlayer
        storage = SecureStorage(os.path.join(default_folder(), "demo"), MemoryKeyring())
        setup_logging(storage.log_dir())
        client, player = DemoClient(storage), DemoPlayer()
    else:
        from .playwright_player import PlaywrightPlayer
        storage = SecureStorage()
        setup_logging(storage.log_dir())
        client, player = AlmsClient(storage), PlaywrightPlayer()
    engine = Engine(client, player, storage)
    return engine, AppServer(engine, storage, demo=demo)


class Backend:
    """Motor + yerel sunucu icin arka plan is parcacigi."""

    def __init__(self, demo: bool, port: int):
        self.demo, self.port = demo, port
        self.loop = asyncio.new_event_loop()
        self.ready = threading.Event()
        self.url = None
        self.error = None
        self.engine = self.server = None
        self.thread = threading.Thread(target=self._run, name="backend", daemon=True)

    def _run(self):
        asyncio.set_event_loop(self.loop)
        try:
            self.engine, self.server = build(self.demo)
            self.loop.run_until_complete(self.engine.start())
            self.url = self.loop.run_until_complete(self.server.start(self.port))
        except Exception as e:  # pragma: no cover - baslangic hatasi kullaniciya gosterilir
            self.error = e
            self.ready.set()
            return
        self.ready.set()
        self.loop.run_forever()

    def start(self) -> str:
        self.thread.start()
        self.ready.wait(60)
        if self.error:
            raise self.error
        return self.url

    def stop(self, timeout: float = 30):
        async def _stop():
            log.info("Uygulama kapaniyor: acik dersler duraklatilip kapatiliyor")
            await self.engine.stop()
            await self.server.stop()
        if self.engine:
            fut = asyncio.run_coroutine_threadsafe(_stop(), self.loop)
            try:
                fut.result(timeout)
            except Exception as e:
                log.warning(f"Kapanis tamamlanamadi: {e}")
        self.loop.call_soon_threadsafe(self.loop.stop)


def main():
    ap = argparse.ArgumentParser(description="ALMS Ders İzleme")
    ap.add_argument("--demo", action="store_true", help="sahte verilerle çalış")
    ap.add_argument("--tarayici", action="store_true", help="pencere yerine varsayılan tarayıcıda aç")
    ap.add_argument("--port", type=int, default=0, help="yerel sunucu portu (0 = rastgele)")
    ap.add_argument("--sunucu", action="store_true", help="geliştirici: pencere/tarayıcı açma, sadece adresi yaz")
    args = ap.parse_args()

    backend = Backend(args.demo, args.port)
    url = backend.start()
    try:
        webview = None
        if args.sunucu:
            print(f"ADRES {url}", flush=True)
            threading.Event().wait()
        if not args.tarayici:
            try:
                import webview  # pywebview
            except ImportError:
                print("pywebview bulunamadı, tarayıcıda açılıyor.")
        if webview:
            window = webview.create_window("ALMS Ders İzleme" + (" (DEMO)" if args.demo else ""), url,
                                           width=1280, height=820, min_size=(900, 600))

            def pick_folder(current):
                """Windows'un 'Klasor sec' penceresi (pywebview)."""
                res = window.create_file_dialog(getattr(webview, "FOLDER_DIALOG", 20), directory=current or "")
                return res[0] if res else None
            backend.server.folder_picker = pick_folder
            webview.start()
        else:
            webbrowser.open(url)
            print(f"Uygulama açık: {url.split('#')[0]}  (kapatmak için Ctrl+C)")
            threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        backend.stop()


if __name__ == "__main__":
    main()
