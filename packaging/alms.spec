# -*- mode: python ; coding: utf-8 -*-
# PyInstaller paket tarifi. Derleme: python packaging/build.py
# Sonuc: <cikti>/ALMS-Ders-Izleme/ALMS-Ders-Izleme.exe (+ _internal/). Python gerektirmez.
# Tarayici paketlenmez: bilgisayardaki Edge (yoksa Chrome) kullanilir.
import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
NAME = "ALMS-Ders-Izleme"
# ALMS_ONEFILE=1 -> tek dosyalik .exe (her acilista icerigi gecici klasore acar; acilis biraz daha uzun)
ONEFILE = os.environ.get("ALMS_ONEFILE") == "1"

datas = [(os.path.join(ROOT, "desktop", "ui"), os.path.join("desktop", "ui"))]
datas += collect_data_files("webview")      # pywebview'in arayuz betikleri
datas += collect_data_files("playwright")   # Playwright surucusu (node + paket); tarayici degil

hidden = ["pypdf", "PIL.Image", "PIL.ImageOps", "PIL.PdfImagePlugin", "PIL.JpegImagePlugin", "PIL.PngImagePlugin", "decimal", "html", "html.entities"]
hidden += collect_submodules("keyring.backends")   # Windows Kimlik Bilgisi Yoneticisi (WinVault)
hidden += collect_submodules("webview.platforms")  # WebView2 (edgechromium)
hidden += ["clr", "pythonnet"]
hidden += collect_submodules("desktop.modules")    # moduller
# Harici moduller (.zip) bunlari kullanabilsin diye paketlenen standart kutuphane modulleri (PyInstaller sadece uygulamanin
# kendi import ettiklerini otomatik ekler)
hidden += ["html.parser", "xml.etree.ElementTree", "xml.dom.minidom", "csv", "sqlite3", "zipfile", "tarfile", "base64",
           "hashlib", "hmac", "secrets", "uuid", "ipaddress", "calendar", "decimal", "fractions", "statistics", "difflib",
           "textwrap", "shlex", "fnmatch", "glob", "configparser", "http.cookies", "http.cookiejar", "email.utils",
           "urllib.request", "urllib.parse", "socket", "ssl", "winreg", "ctypes", "subprocess", "concurrent.futures"]
for _base, _dirs, _files in os.walk(os.path.join(ROOT, "desktop", "modules")):
    if os.path.basename(_base) == "ui":             # modul sayfalari
        datas.append((_base, os.path.relpath(_base, ROOT)))

a = Analysis(
    [os.path.join(ROOT, "packaging", "launcher.py")],
    pathex=[ROOT],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "numpy", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
common = dict(name=NAME, console=False, icon=os.path.join(ROOT, "packaging", "app.ico"),
              version=os.path.join(ROOT, "packaging", "version_info.txt"))
if ONEFILE:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], upx=False, runtime_tmpdir=None, **common)
else:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **common)
    coll = COLLECT(exe, a.binaries, a.datas, name=NAME)
