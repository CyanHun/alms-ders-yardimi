"""Masaustu uygulamasini paketler: simge + surum bilgisi + PyInstaller + zip.

Kullanim:  python packaging/build.py [--cikti C:\\yol]
Not: Windows'un 260 karakter yol siniri yuzunden cikti klasoru kisa bir yolda olmali (varsayilan: C:\\alms-build).
"""
import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from typing import Mapping, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NAME = "ALMS-Ders-Izleme"
TIMESTAMP_URL = "http://timestamp.digicert.com"
THUMBPRINT_RE = re.compile(r"^[0-9A-Fa-f]{40}$")


def sign_thumbprint(env: Optional[Mapping[str, str]] = None) -> str:
    raw = (os.environ if env is None else env).get("CYAN_SIGN_THUMBPRINT", "").strip()
    if not raw:
        return ""
    clean = re.sub(r"\s+", "", raw)
    if not THUMBPRINT_RE.fullmatch(clean):
        raise ValueError("Gecersiz CYAN_SIGN_THUMBPRINT: 40 karakterlik SHA1 parmak izi beklenir.")
    return clean.upper()


def find_signtool() -> str:
    found = shutil.which("signtool.exe") or shutil.which("signtool")
    if found:
        return found
    roots = [os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
             os.environ.get("ProgramFiles", r"C:\Program Files")]
    candidates = []
    for base in roots:
        if not base:
            continue
        pattern = os.path.join(base, "Windows Kits", "10", "bin", "*", "x64", "signtool.exe")
        candidates.extend(glob.glob(pattern))
    if candidates:
        return sorted(candidates, reverse=True)[0]
    raise RuntimeError("signtool.exe bulunamadi; Windows SDK kurulu olmali.")


def sign_binary(path: str, thumbprint: str, signtool: Optional[str] = None) -> None:
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Imzalanacak dosya bulunamadi: {path}")
    tool = signtool or find_signtool()
    # Windows kullanici sertifika deposundan (CurrentUser\My; /sm kullanilmaz) SHA256 + RFC3161 imzalama
    subprocess.check_call([
        tool, "sign",
        "/s", "My",
        "/sha1", thumbprint,
        "/fd", "SHA256",
        "/tr", TIMESTAMP_URL,
        "/td", "SHA256",
        path,
    ])
    subprocess.check_call([tool, "verify", "/pa", path])
    print(f"Imzalandi ve dogrulandi: {os.path.basename(path)}")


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

    thumbprint = sign_thumbprint()
    signtool = None
    if thumbprint:
        signtool = find_signtool()
        print("Kod imzalama etkin: Windows kullanici sertifika deposu (SHA256 + RFC3161).")
    else:
        print("UYARI: CYAN_SIGN_THUMBPRINT tanimli degil; derleme IMZASIZ olarak devam ediyor.")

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
    installed_exe = os.path.join(app_dir, f"{NAME}.exe")
    if thumbprint:
        sign_binary(installed_exe, thumbprint, signtool)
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
    if thumbprint:
        sign_binary(one_exe, thumbprint, signtool)
        sign_binary(setup_exe, thumbprint, signtool)
    for f in (one_exe, zip_path, setup_exe):
        print(f"SHA256 {os.path.basename(f)} {sha256(f)}")


if __name__ == "__main__":
    main()
