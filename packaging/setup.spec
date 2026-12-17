# -*- mode: python ; coding: utf-8 -*-
# Kurulum programi tarifi: tek dosyalik ALMS-Ders-Izleme-Kurulum.exe; icinde uygulamanin zip'i (payload.zip) var.
# build.py ALMS_PAYLOAD ortam degiskeniyle payload.zip/payload.json'in bulundugu klasoru verir.
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
PAYLOAD = os.environ["ALMS_PAYLOAD"]

a = Analysis(
    [os.path.join(ROOT, "packaging", "setup_main.py")],
    pathex=[ROOT],
    datas=[(os.path.join(PAYLOAD, "payload.zip"), "."), (os.path.join(PAYLOAD, "payload.json"), ".")],
    hiddenimports=["desktop.installer"],
    excludes=["tkinter", "aiohttp", "playwright", "webview", "PIL", "pytest", "numpy", "almscore.engine",
              "almscore.client"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="ALMS-Ders-Izleme-Kurulum", console=False, upx=False,
          icon=os.path.join(ROOT, "packaging", "app.ico"),
          version=os.path.join(ROOT, "packaging", "version_info.txt"))
