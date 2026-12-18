"""Cyan Ders Yardimcisi (eski adi ALMS Ders Izleme) masaustu uygulamasi: baslatici.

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
import sys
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
            # Pencere hemen acilsin: ALMS girisi ve ilk tarama arka planda
            self.loop.run_until_complete(self.engine.start(scan_in_background=True))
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


def diagnose() -> bool:
    """Tanilama: tarayici (Edge/Chrome) acilabiliyor mu, sifre kasasi calisiyor mu? Sonuc log'a ve ekrana."""
    from .playwright_player import PlaywrightPlayer
    storage = SecureStorage()
    setup_logging(storage.log_dir())
    lines, ok = [], True
    try:
        import keyring
        lines.append(f"Şifre kasası: {type(keyring.get_keyring()).__name__}")
    except Exception as e:
        ok = False
        lines.append(f"Şifre kasası HATA: {e}")

    async def browser_check():
        p = PlaywrightPlayer(headless=True)
        await p.start()
        page = await (await p.browser.new_context()).new_page()
        await page.set_content("<p id=x>tamam</p>")
        txt = await page.inner_text("#x")
        ch = p.channel
        await p.shutdown()
        return ch, txt
    try:
        ch, txt = asyncio.run(browser_check())
        lines.append(f"Tarayıcı: {ch} açıldı ve sayfa çalıştı ({txt})")
    except Exception as e:
        ok = False
        lines.append(f"Tarayıcı HATA: {str(e).splitlines()[0]}")
    for ln in lines:
        log.info("TANI " + ln)
    from .single_instance import message_box
    message_box(("Her şey hazır.\n\n" if ok else "Sorun bulundu.\n\n") + "\n".join(lines), "Cyan Ders Yardımcısı — Tanılama")
    return ok


def main():
    ap = argparse.ArgumentParser(description="Cyan Ders Yardımcısı")
    ap.add_argument("--startup", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--health-check", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--demo", action="store_true", help="sahte verilerle çalış")
    ap.add_argument("--tarayici", action="store_true", help="pencere yerine varsayılan tarayıcıda aç")
    ap.add_argument("--port", type=int, default=0, help="yerel sunucu portu (0 = rastgele)")
    ap.add_argument("--sunucu", action="store_true", help="geliştirici: pencere/tarayıcı açma, sadece adresi yaz")
    ap.add_argument("--tani", action="store_true", help="tanılama: tarayıcı ve şifre kasası kontrolü")
    ap.add_argument("--sessiz", action="store_true", help=argparse.SUPPRESS)  # tanilamada mesaj kutusu gosterme
    ap.add_argument("--kaldir", action="store_true", help="uygulamayı bu bilgisayardan kaldır")
    args = ap.parse_args()
    if args.health_check:
        import webview
        from . import updater, modules
        from .playwright_player import PlaywrightPlayer
        if not os.path.isfile(os.path.join(os.path.dirname(__file__), "ui", "index.html")):
            raise SystemExit(2)
        return
    if args.kaldir:
        from . import installer
        from .downloader import app_folder
        from .single_instance import message_box
        if installer.app_running():
            message_box("Önce Cyan Ders Yardımcısı'nı kapatın, sonra yeniden deneyin.")
            raise SystemExit(1)
        raise SystemExit(installer.uninstall(app_folder(), silent=args.sessiz))
    if args.tani:
        if args.sessiz:
            import desktop.single_instance as si
            si.message_box = lambda *a, **k: None
        raise SystemExit(0 if diagnose() else 1)

    from .single_instance import already_running, message_box
    lock_dir = os.path.join(default_folder(), "demo") if args.demo else default_folder()
    lock = already_running(lock_dir)
    from .background import signal_path
    signal = signal_path(lock_dir)
    if lock is None:
        if not args.startup:
            signal.touch()
        return
    signal.unlink(missing_ok=True)

    # Onceden indirilip dogrulanmis bir guncelleme varsa once onu kur (kurulum uygulamayi yeniden acar)
    if not args.demo and getattr(sys, "frozen", False) and not os.getenv("CYAN_SAFE_MODE"):
        try:
            from .app_server import APP_VERSION
            from .updater import Updater
            st = SecureStorage().load_settings()
            if st.get("updateMode", "otomatik") == "otomatik":
                upd = Updater(APP_VERSION, default_folder(), lambda: st)
                pending = upd.pending_ready()
                if pending:
                    lock.release()
                    upd.launch_installer(pending)
                    return
        except Exception as e:  # guncelleme bozuksa uygulama yine acilsin
            print(f"Bekleyen guncelleme kurulamadi: {e}")

    backend = Backend(args.demo, args.port)
    try:
        url = backend.start()
    except Exception as e:
        message_box(f"Uygulama başlatılamadı:\n\n{e}")
        lock.release()
        raise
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
            window = webview.create_window("Cyan Ders Yardımcısı" + (" (DEMO)" if args.demo else ""), url,
                                           width=1280, height=820, min_size=(900, 600))

            def pick_folder(current):
                """Windows'un 'Klasor sec' penceresi (pywebview)."""
                res = window.create_file_dialog(getattr(webview, "FOLDER_DIALOG", 20), directory=current or "")
                return res[0] if res else None
            backend.server.folder_picker = pick_folder
            from .tray import Tray
            tray = Tray(window, backend.server)
            tray.signal = signal
            tray.start_hidden = args.startup and not os.getenv("CYAN_SAFE_MODE")
            window.events.shown += tray.attach
            backend.server.request_quit = tray.quit_for_update
            webview.start()
        else:
            quit_ev = threading.Event()
            backend.server.request_quit = quit_ev.set
            webbrowser.open(url)
            print(f"Uygulama açık: {url.split('#')[0]}  (kapatmak için Ctrl+C)")
            quit_ev.wait()
    except KeyboardInterrupt:
        pass
    finally:
        backend.stop()
        lock.release()
    if backend.server.restart_requested:
        raise SystemExit(75)


if __name__ == "__main__":
    main()
