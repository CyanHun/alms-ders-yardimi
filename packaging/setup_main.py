"""Kurulum programinin giris noktasi (ALMS-Ders-Izleme-Kurulum-X.Y.Z.exe). payload.zip paketin icindedir."""
import json
import os
import sys

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from desktop import installer  # noqa: E402

if __name__ == "__main__":
    installer.setup_log()
    meta = json.load(open(os.path.join(HERE, "payload.json"), encoding="utf-8"))
    try:
        code = installer.install(os.path.join(HERE, "payload.zip"), meta["version"], sys.argv[1:])
    except Exception as e:  # pragma: no cover
        installer.log.exception("Kurulum hatasi")
        if "/sessiz" not in sys.argv:
            installer.msg(f"Kurulum yapılamadı:\n\n{e}", installer.MB_OK | installer.MB_ICONERR)
        code = 3
    sys.exit(code)
