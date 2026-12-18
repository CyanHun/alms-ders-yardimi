"""Cyan Ders Yardimcisi kurulum ve kaldirma islemleri (yonetici izni gerekmez, sadece bu Windows kullanicisi).

Kurulum (Kurulum-X.Y.Z.exe icinde, payload.zip ile):
  /sessiz      soru sorma (guncelleyici kullanir)
  /guncelle    guncelleme: masaustu kisayolunu yeniden olusturma
  /baslat      kurulumdan sonra uygulamayi ac
  /bekle=PID   once bu surecin (eski uygulama) kapanmasini bekle
  /hedef=KLAS  kurulum klasoru (varsayilan %LOCALAPPDATA%\\Programs\\ALMS Ders İzleme)
  /kisayolsuz  kisayol ve 'Yuklu uygulamalar' kaydi olusturma (test)

Kaldirma: uygulama 'ALMS-Ders-Izleme.exe --kaldir' ile uninstall() cagirir.
Kullanicinin dosyalarina (Indirilenler, ayarlar) kurulumda dokunulmaz; kaldirmada ayarlar sorularak silinir.
"""
import ctypes
from pathlib import Path
import json
import logging
import os
import shutil
import subprocess
import time
import uuid
import zipfile
from typing import Dict, Optional

APP_TITLE = "Cyan Ders Yardımcısı"        # kisayol, 'Yuklu uygulamalar' ve mesaj kutularinda gorunen ad
LEGACY_TITLE = "ALMS Ders İzleme"         # eski surumlerin adi (eski kisayollar silinir)
FOLDER_NAME = "ALMS Ders İzleme"          # kurulum ve veri klasorunun adi (degismez: guncelleme ve veriler korunur)
EXE_NAME = "ALMS-Ders-Izleme.exe"
REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ALMSDersIzleme"
PUBLISHER = "ALMS Ders Izleme"
MB_OK, MB_YESNO, MB_RETRYCANCEL, MB_ICONINFO, MB_ICONQ, MB_ICONERR = 0x0, 0x4, 0x5, 0x40, 0x20, 0x10
IDYES, IDRETRY = 6, 4

log = logging.getLogger("kurulum")


def default_target() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local")
    return os.path.join(base, "Programs", FOLDER_NAME)


def data_folder() -> str:
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), FOLDER_NAME)


def msg(text: str, flags: int = MB_OK | MB_ICONINFO) -> int:
    try:
        return ctypes.windll.user32.MessageBoxW(None, text, APP_TITLE, flags)
    except Exception:
        print(text)
        return IDYES


def parse_args(argv) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for a in argv:
        if a.startswith("/"):
            k, _, v = a[1:].partition("=")
            out[k.lower()] = v or "1"
    return out


def setup_log() -> None:
    d = os.path.join(data_folder(), "logs")
    os.makedirs(d, exist_ok=True)
    logging.basicConfig(filename=os.path.join(d, "kurulum.log"), level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")


def wait_pid(pid: int, timeout_s: float) -> bool:
    """Surec kapanana kadar bekler (Windows API)."""
    SYNCHRONIZE = 0x00100000
    h = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not h:
        return True  # zaten yok
    try:
        return ctypes.windll.kernel32.WaitForSingleObject(h, int(timeout_s * 1000)) == 0
    finally:
        ctypes.windll.kernel32.CloseHandle(h)


def app_running() -> bool:
    """Uygulamanin tek-kopya kilidi tutuluyor mu?"""
    import msvcrt
    path = os.path.join(data_folder(), "app.lock")
    if not os.path.exists(path):
        return False
    try:
        fh = open(path, "a+b")
    except OSError:
        return True
    try:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        return False
    except OSError:
        return True
    finally:
        fh.close()


class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8)]


def _guid(text: str) -> GUID:
    return GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


# Bilinen klasor GUID'i ve eski CSIDL karsiligi (Masaustu OneDrive'a / baska diske tasinmis olabilir)
FOLDERS = {"Desktop": ("B4BFCC3A-DB2C-424C-B029-7FE99A87C641", 0x0010),   # CSIDL_DESKTOPDIRECTORY
           "Programs": ("A77F5D77-2E2B-44C3-A6A2-ABA601054A51", 0x0002)}  # CSIDL_PROGRAMS
PLACES = ("Programs", "Desktop")


def known_folder(name: str) -> str:
    """Kullanicinin gercek klasoru: SHGetKnownFolderPath, olmazsa SHGetFolderPathW. Bulunamazsa OSError."""
    guid, csidl = FOLDERS[name]
    shell32, ole32 = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
    get_known = shell32.SHGetKnownFolderPath
    get_known.argtypes = [ctypes.POINTER(GUID), ctypes.c_ulong, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    get_known.restype = ctypes.c_long
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    raw = ctypes.c_void_p()
    try:
        if get_known(ctypes.byref(_guid(guid)), 0, None, ctypes.byref(raw)) == 0 and raw.value:
            path = ctypes.wstring_at(raw.value)
            if path:
                return path
    finally:
        if raw.value:
            ole32.CoTaskMemFree(raw)
    get_old = shell32.SHGetFolderPathW
    get_old.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p]
    get_old.restype = ctypes.c_long
    buf = ctypes.create_unicode_buffer(32768)
    if get_old(None, csidl, None, 0, buf) == 0 and buf.value:
        return buf.value
    raise OSError(f"Windows '{name}' klasoru bulunamadi")


CLSID_SHELLLINK = "00021401-0000-0000-C000-000000000046"
IID_ISHELLLINKW = "000214F9-0000-0000-C000-000000000046"
IID_IPERSISTFILE = "0000010B-0000-0000-C000-000000000046"


def _com(obj: ctypes.c_void_p, index: int, argtypes, *args, restype=None):
    """COM nesnesinin vtable'indaki index. metodu cagirir (HRESULT basarisizsa OSError)."""
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype or ctypes.HRESULT, ctypes.c_void_p, *argtypes)
    return proto(vtbl[index])(obj, *args)


def make_shortcut(lnk: str, target: str, workdir: str, args: str = "") -> None:
    """Windows'un kendi IShellLinkW + IPersistFile COM nesneleriyle .lnk yazar (PowerShell/ek paket yok)."""
    W = ctypes.c_wchar_p
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoCreateInstance.argtypes = [ctypes.POINTER(GUID), ctypes.c_void_p, ctypes.c_ulong,
                                       ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
    ole32.CoCreateInstance.restype = ctypes.HRESULT
    hr = ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED; baska kipte acildiysa da calisir
    link, persist = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ole32.CoCreateInstance(ctypes.byref(_guid(CLSID_SHELLLINK)), None, 0x1,  # CLSCTX_INPROC_SERVER
                               ctypes.byref(_guid(IID_ISHELLLINKW)), ctypes.byref(link))
        _com(link, 20, [W], target)                    # SetPath
        _com(link, 9, [W], workdir)                    # SetWorkingDirectory
        _com(link, 11, [W], args)                      # SetArguments
        _com(link, 7, [W], APP_TITLE)                  # SetDescription
        _com(link, 17, [W, ctypes.c_int], target, 0)   # SetIconLocation
        _com(link, 0, [ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)],
             ctypes.byref(_guid(IID_IPERSISTFILE)), ctypes.byref(persist))  # QueryInterface
        _com(persist, 6, [W, ctypes.c_int], lnk, 1)    # IPersistFile::Save
    finally:
        for obj in (persist, link):
            if obj.value:
                _com(obj, 2, [], restype=ctypes.c_ulong)  # Release
        if hr in (0, 1):
            ole32.CoUninitialize()


def write_shortcut(lnk: str, target: str, workdir: str, maker=make_shortcut) -> None:
    """Once yan dosyaya yazar, saglamsa eskisinin yerine koyar. Hata olursa mevcut kisayola dokunulmaz."""
    tmp = f"{lnk[:-4]}.{uuid.uuid4().hex}.lnk"
    os.makedirs(os.path.dirname(lnk), exist_ok=True)
    try:
        maker(tmp, target, workdir)
        if not os.path.isfile(tmp) or os.path.getsize(tmp) == 0:
            raise OSError(f"Kisayol yazilamadi: {tmp}")
        os.replace(tmp, lnk)
    finally:
        try:
            os.remove(tmp)
        except FileNotFoundError:
            pass
        except OSError as e:
            log.warning(f"Gecici kisayol silinemedi: {e}")


def install_shortcuts(exe: str, workdir: str, folder=known_folder, maker=make_shortcut) -> Dict[str, bool]:
    """Baslat menusu ve masaustu kisayollarini ayri ayri olusturur/gunceller; biri digerini engellemez.
    Eski adli kisayol yalniz yenisi o klasore basariyla yazildiysa silinir."""
    results: Dict[str, bool] = {}
    for place in PLACES:
        try:
            base = folder(place)
            lnk = os.path.join(base, APP_TITLE + ".lnk")
            write_shortcut(lnk, exe, workdir, maker)
        except Exception:
            log.exception(f"{place} kisayolu olusturulamadi")
            results[place] = False
            continue
        results[place] = True
        log.info(f"{place} kisayolu hazir: {lnk}")
        try:
            os.remove(os.path.join(base, LEGACY_TITLE + ".lnk"))
        except FileNotFoundError:
            pass
        except OSError as e:
            log.warning(f"Eski {place} kisayolu silinemedi: {e}")
    return results


def shortcut_summary(results: Dict[str, bool]) -> str:
    """Kurulum sonu mesaji: gercek kisayol sonucunu soyler."""
    if not results:
        return "Kısayol oluşturulmadı."
    names = {"Desktop": "Masaüstü", "Programs": "Başlat menüsü"}
    ok = [names[p] for p in PLACES if results.get(p)]
    bad = [names[p] for p in PLACES if p in results and not results[p]]
    text = (", ".join(ok) + " kısayolu hazır.") if ok else ""
    if bad:
        text += ("\n" if text else "") + ", ".join(bad) + " kısayolu oluşturulamadı (ayrıntı: kurulum.log)."
    return text


def remove_shortcuts(folder=known_folder) -> None:
    for place in PLACES:
        try:
            base = folder(place)
        except OSError as e:
            log.warning(f"{place} klasoru bulunamadi: {e}")
            continue
        for title in (APP_TITLE, LEGACY_TITLE):
            try:
                os.remove(os.path.join(base, title + ".lnk"))
            except FileNotFoundError:
                pass
            except OSError as e:
                log.warning(f"Kisayol silinemedi ({title}, {place}): {e}")


def write_registry(target: str, version: str, size_kb: int) -> None:
    import winreg
    exe = os.path.join(target, EXE_NAME)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_KEY) as k:
        for name, val in (("DisplayName", APP_TITLE), ("DisplayVersion", version), ("Publisher", PUBLISHER),
                          ("InstallLocation", target), ("DisplayIcon", exe),
                          ("UninstallString", f'"{exe}" --kaldir'), ("QuietUninstallString", f'"{exe}" --kaldir --sessiz')):
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, val)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, size_kb)


def installed_version(target: str) -> Optional[str]:
    try:
        return json.load(open(os.path.join(target, "kurulum.json"), encoding="utf-8")).get("version")
    except Exception:
        return None


MANAGED = ("_internal", "KULLANIM.txt", EXE_NAME, "kurulum.json")


def recover(target, txn):
    journal = txn / "journal.json"
    if not journal.exists():
        return
    original = json.loads(journal.read_text(encoding="utf8"))
    for name in reversed(MANAGED):
        saved = txn / "old" / name
        dest = target / name
        if saved.exists() or name not in original:
            if dest.exists():
                dest.rename(txn / ("failed-" + name))
            if saved.exists():
                saved.rename(dest)
    journal.unlink()


def deploy(target, payload, version, verify):
    txn = target / ".cyan-update"
    if txn.exists():
        recover(target, txn)
        txn.rename(target / (".cyan-recovered-" + str(time.time_ns())))
    txn.mkdir()
    stage = txn / "new"
    backup = txn / "old"
    journal = txn / "journal.json"
    size = 0
    try:
        stage.mkdir()
        backup.mkdir()
        with zipfile.ZipFile(payload) as z:
            for item in z.infolist():
                rel = item.filename.replace(chr(92), "/").partition("/")[2]
                parts = rel.split("/")
                if item.is_dir() or not rel or any(x in ("", ".", "..") or ":" in x for x in parts):
                    continue
                if rel not in (EXE_NAME, "KULLANIM.txt") and parts[0] != "_internal":
                    continue
                dest = stage.joinpath(*parts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(item) as src, dest.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                size += item.file_size
        if not (stage / EXE_NAME).is_file() or (verify and not (stage / "_internal").is_dir()):
            raise ValueError("Eksik kurulum paketi")
        (stage / "kurulum.json").write_text(json.dumps(dict(version=version,
            installedAt=time.strftime("%Y-%m-%d %H:%M:%S"))), encoding="utf8")
        original = [n for n in MANAGED if (target / n).exists()]
        (txn / "pending").write_text(json.dumps(original), encoding="utf8")
        (txn / "pending").rename(journal)
        for name in MANAGED:
            if name in original:
                (target / name).rename(backup / name)
            if (stage / name).exists():
                (stage / name).rename(target / name)
        if verify:
            subprocess.run([str(target / EXE_NAME), "--health-check"], cwd=target,
                           timeout=45, check=True, creationflags=0x08000000)
        journal.unlink()
        return size
    except Exception:
        recover(target, txn)
        raise
    finally:
        if not journal.exists():
            shutil.rmtree(txn, ignore_errors=True)


def install(payload: str, version: str, argv) -> int:
    a = parse_args(argv)
    silent = "sessiz" in a
    target = os.path.abspath(a.get("hedef") or default_target())
    old = installed_version(target)
    log.info(f"Kurulum basliyor: surum {version}, hedef {target}, eski {old}, secenekler {a}")

    if not silent:
        what = f"{old} → {version} sürümüne güncellenecek" if old else f"{version} sürümü kurulacak"
        if msg(f"{APP_TITLE} {what}.\n\nKlasör: {target}\n\nDevam edilsin mi?", MB_YESNO | MB_ICONQ) != IDYES:
            return 1

    # Eski uygulama kapansin
    if a.get("bekle", "").isdigit():
        wait_pid(int(a["bekle"]), 60)
    deadline = time.time() + 90
    while app_running():
        if time.time() > deadline:
            if silent:
                log.error("Uygulama kapanmadi, kurulum iptal")
                return 2
            if msg(f"{APP_TITLE} açık. Lütfen kapatıp 'Yeniden Dene'ye basın.",
                   MB_RETRYCANCEL | MB_ICONINFO) != IDRETRY:
                return 1
            deadline = time.time() + 30
        time.sleep(1)

    target_dir = Path(target)
    target_dir.mkdir(parents=True, exist_ok=True)
    exe = str(target_dir / EXE_NAME)
    try:
        size = deploy(target_dir, payload, version, "kisayolsuz" not in a)
    except Exception:
        log.exception("Kurulum başarısız, geri dönüş denendi")
        if old and installed_version(target) == old:
            rejected = Path(data_folder()) / "updates" / "rejected.txt"
            rejected.parent.mkdir(parents=True, exist_ok=True)
            rejected.write_text(version, encoding="utf8")
            if "baslat" in a:
                subprocess.Popen([exe], cwd=target)
        raise

    shortcuts: Dict[str, bool] = {}
    if "kisayolsuz" not in a:
        shortcuts = install_shortcuts(exe, target)
        try:
            write_registry(target, version, size // 1024)
        except OSError:
            log.exception("'Yuklu uygulamalar' kaydi yazilamadi")
        # Baslangic yalniz ilk kurulumda ve kullanici henuz tercih yapmadiysa acilir; mevcut tercih korunur
        if not old and "guncelle" not in a and not (Path(data_folder()) / "panel_settings.json").exists():
            try:
                from desktop.background import startup
                startup(True, executable=exe)
            except Exception:
                log.exception("Windows baslangic ayari yapilamadi")

    if "baslat" in a or not silent:
        flags = 0x00000008 | 0x00000200
        subprocess.Popen([exe], cwd=target, creationflags=flags, close_fds=True)
    if not silent:
        msg(f"{APP_TITLE} {version} kuruldu.\n\n" + shortcut_summary(shortcuts),
            MB_OK | (MB_ICONINFO if all(shortcuts.values()) else MB_ICONERR))
    log.info("Kurulum tamam")
    return 0


def cleanup_command(cmds) -> str:
    """cmd'nin dogru anlayacagi tek satirlik komut: cmd /s /c "a & b & c"."""
    return 'cmd /s /c "' + " & ".join(cmds) + '"'

def uninstall(app_dir: str, silent: bool = False) -> int:
    setup_log()
    if not silent and msg(f"{APP_TITLE} bu bilgisayardan kaldırılsın mı?", MB_YESNO | MB_ICONQ) != IDYES:
        return 1
    remove_data = False
    if not silent:
        remove_data = msg("Ayarlar, kayıtlar ve Windows kasasındaki ALMS şifren de silinsin mi?\n\n"
                          "(İndirdiğin ders materyallerine dokunulmaz.)", MB_YESNO | MB_ICONQ) == IDYES
    try:
        from desktop.background import startup
        startup(False)
    except OSError:
        log.warning("Windows başlangıç ayarı temizlenemedi")
    remove_shortcuts()
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG_KEY)
    except OSError:
        pass
    if remove_data:
        try:
            from desktop.secure_storage import SecureStorage
            SecureStorage().forget_all()
        except Exception as e:
            log.warning(f"Sifre silinemedi: {e}")
    log.info(f"Kaldiriliyor: {app_dir} (ayarlar {'siliniyor' if remove_data else 'korunuyor'})")
    # Calisan .exe kendini silemez: kapandiktan sonra cmd ile sil. Sadece program dosyalari;
    # klasorde kullanici dosyasi kaldiysa (or. Indirilenler) klasor silinmez.
    cmds = ['ping -n 4 127.0.0.1 >nul',  # ~3 sn bekle (timeout komutu konsolsuz calismaz)
            f'rmdir /s /q "{os.path.join(app_dir, "_internal")}"',
            f'del /f /q "{os.path.join(app_dir, EXE_NAME)}" "{os.path.join(app_dir, "kurulum.json")}" '
            f'"{os.path.join(app_dir, "KULLANIM.txt")}"',
            f'rmdir "{app_dir}"']
    if remove_data:
        cmds.append(f'rmdir /s /q "{data_folder()}"')
    # Tek satir olarak ver: liste verilince Python ic tirnaklari \" diye kacar, cmd bunu anlamaz (yollar bozulur)
    subprocess.Popen(cleanup_command(cmds), creationflags=0x08000000 | 0x00000008, close_fds=True)
    if not silent:
        msg(f"{APP_TITLE} kaldırıldı.")
    return 0
