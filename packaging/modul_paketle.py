"""Bir modul klasorunu (module.json + __init__.py + ui/) 'Moduller > Modul ekle' ile eklenebilen .zip'e paketler.

Kullanim: python packaging/modul_paketle.py docs/ornek-modul [cikti.zip]
"""
import json
import os
import sys
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from desktop.modules import paket  # noqa: E402


def main() -> str:
    src = os.path.abspath(sys.argv[1])
    ver = json.load(open(os.path.join(src, "module.json"), encoding="utf-8-sig")).get("version", "0.1.0")
    out = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else f"{src.rstrip(chr(92) + '/')}-{ver}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for base, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in files:
                full = os.path.join(base, f)
                z.write(full, os.path.relpath(full, src).replace("\\", "/"))
    meta, _, warnings = paket.inspect_zip(open(out, "rb").read(), set())  # kurmadan once dogrula
    print(f"Paket hazir: {out}\n  {meta['title']} {meta['version']} ({meta['id']})" + "".join(f"\n  UYARI: {w}" for w in warnings))
    return out


if __name__ == "__main__":
    main()
