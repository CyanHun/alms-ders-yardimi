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


def known_folder(name: str) -> str:
    """Masaustu / Baslat menusu klasoru (OneDrive'a tasinmis olabilir)."""
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", f"[Environment]::GetFolderPath('{name}')"],
                             capture_output=True, text=True, timeout=20, creationflags=0x08000000)
        p = out.stdout.strip()
        if p:
            return p
    except Exception:
        pass
    home = os.path.expanduser("~")
    return os.path.join(home, "Desktop") if name == "Desktop" else os.path.join(
        os.environ.get("APPDATA", home), r"Microsoft\Windows\Start Menu\Programs")


def make_shortcut(lnk: str, target: str, workdir: str, args: str = "") -> None:
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);$s.TargetPath=$env:TGT;"
          "$s.WorkingDirectory=$env:WD;$s.Arguments=$env:ARGS;$s.IconLocation=$env:TGT+',0';$s.Save()")
    env = {**os.environ, "LNK": lnk, "TGT": target, "WD": workdir, "ARGS": args}
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, check=True, timeout=30,
                   creationflags=0x08000000)


def shortcut_paths():
    return (os.path.join(known_folder("Programs"), APP_TITLE + ".lnk"),
            os.path.join(known_folder("Desktop"), APP_TITLE + ".lnk"))


def legacy_shortcuts():
    return (os.path.join(known_folder("Programs"), LEGACY_TITLE + ".lnk"),
            os.path.join(known_folder("Desktop"), LEGACY_TITLE + ".lnk"))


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

    if "kisayolsuz" not in a:
        start_lnk, desk_lnk = shortcut_paths()
        old_start, old_desk = legacy_shortcuts()
        had_desktop = os.path.exists(desk_lnk) or os.path.exists(old_desk)  # kullanici sildiyse yeniden olusturma
        for old in (old_start, old_desk):
            try:
                os.remove(old)
            except OSError:
                pass
        try:
            make_shortcut(start_lnk, exe, target)
            if "guncelle" not in a or had_desktop:
                make_shortcut(desk_lnk, exe, target)
            write_registry(target, version, size // 1024)
            if not old and "guncelle" not in a and not (Path(data_folder()) / "panel_settings.json").exists():
                from desktop.background import startup
                startup(True, executable=exe)
            log.info("Kisayollar ve 'Yuklu uygulamalar' kaydi olusturuldu")
        except Exception as e:
            log.warning(f"Kisayol/kayit olusturulamadi: {e}")

    if "baslat" in a or not silent:
        flags = 0x00000008 | 0x00000200
        subprocess.Popen([exe], cwd=target, creationflags=flags, close_fds=True)
    if not silent:
        msg(f"{APP_TITLE} {version} kuruldu.\n\nBaşlat menüsünden ve masaüstündeki kısayoldan açabilirsin.")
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
    for lnk in shortcut_paths() + legacy_shortcuts():
        try:
            os.remove(lnk)
        except OSError:
            pass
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
