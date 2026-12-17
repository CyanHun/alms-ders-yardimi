"""Masaustu uygulamasini paketler: simge + surum bilgisi + PyInstaller + zip.

Kullanim:  python packaging/build.py [--cikti C:\\yol]
Not: Windows'un 260 karakter yol siniri yuzunden cikti klasoru kisa bir yolda olmali (varsayilan: C:\\alms-build).
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NAME = "ALMS-Ders-Izleme"


def app_version() -> str:
    src = open(os.path.join(ROOT, "desktop", "app_server.py"), encoding="utf-8").read()
    return re.search(r'APP_VERSION = "([\d.]+)"', src).group(1)


def write_version_info(ver: str) -> None:
    parts = (ver.split(".") + ["0", "0", "0"])[:4]
    t = ", ".join(parts)
    open(os.path.join(HERE, "version_info.txt"), "w", encoding="utf-8").write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({t}), prodvers=({t}), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041F04B0', [
      StringStruct('CompanyName', 'Cyan Ders Yardimcisi'),
      StringStruct('FileDescription', 'Cyan Ders Yardimcisi'),
      StringStruct('FileVersion', '{ver}'),
      StringStruct('InternalName', '{NAME}'),
      StringStruct('OriginalFilename', '{NAME}.exe'),
      StringStruct('ProductName', 'Cyan Ders Yardimcisi'),
      StringStruct('ProductVersion', '{ver}')])]),
    VarFileInfo([VarStruct('Translation', [0x041F, 1200])])
  ]
)
""")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cikti", default=r"C:\alms-build", help="cikti klasoru (kisa bir yol)")
    args = ap.parse_args()
    out = os.path.abspath(args.cikti)
    ver = app_version()
    print(f"Surum {ver} -> {out}")

    sys.path.insert(0, HERE)
    import make_icon
    make_icon.main()
    write_version_info(ver)

    dist, work = os.path.join(out, "dist"), os.path.join(out, "work")
    subprocess.check_call([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                           "--distpath", dist, "--workpath", work, os.path.join(HERE, "alms.spec")])

    # Tek dosyalik .exe (sadece exe'yi indirip cift tiklamak isteyenler icin)
    one_dist, one_work = os.path.join(out, "dist1"), os.path.join(out, "work1")
    subprocess.check_call([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                           "--distpath", one_dist, "--workpath", one_work, os.path.join(HERE, "alms.spec")],
                          env={**os.environ, "ALMS_ONEFILE": "1"})
    one_exe = os.path.join(out, f"{NAME}-{ver}.exe")
    shutil.copy(os.path.join(one_dist, f"{NAME}.exe"), one_exe)
    print(f"Hazir (tek dosya): {one_exe} ({os.path.getsize(one_exe) / 1e6:.1f} MB)")

    app_dir = os.path.join(dist, NAME)
    readme = os.path.join(HERE, "KULLANIM.txt")
    if os.path.exists(readme):
        shutil.copy(readme, os.path.join(app_dir, "KULLANIM.txt"))
    zip_path = os.path.join(out, f"{NAME}-{ver}-windows.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for base, _, files in os.walk(app_dir):
            for f in files:
                full = os.path.join(base, f)
                z.write(full, os.path.join(NAME, os.path.relpath(full, app_dir)))
    print(f"Hazir: {zip_path} ({os.path.getsize(zip_path) / 1e6:.1f} MB)")

    # Kurulum programi: zip'i icine gomer
    payload_dir = os.path.join(out, "payload")
    os.makedirs(payload_dir, exist_ok=True)
    shutil.copy(zip_path, os.path.join(payload_dir, "payload.zip"))
    json.dump({"version": ver}, open(os.path.join(payload_dir, "payload.json"), "w", encoding="utf-8"))
    subprocess.check_call([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                           "--distpath", os.path.join(out, "dist2"), "--workpath", os.path.join(out, "work2"),
                           os.path.join(HERE, "setup.spec")], env={**os.environ, "ALMS_PAYLOAD": payload_dir})
    setup_exe = os.path.join(out, f"{NAME}-Kurulum-{ver}.exe")
    shutil.copy(os.path.join(out, "dist2", f"{NAME}-Kurulum.exe"), setup_exe)
    print(f"Hazir (kurulum): {setup_exe} ({os.path.getsize(setup_exe) / 1e6:.1f} MB)")
    for f in (one_exe, zip_path, setup_exe):
        print(f"SHA256 {os.path.basename(f)} {sha256(f)}")


if __name__ == "__main__":
    main()
