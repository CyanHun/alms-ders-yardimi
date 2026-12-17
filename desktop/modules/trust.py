"""Explicit approval of each external package, tied to its installed bytes."""
import hashlib
import json
from pathlib import Path
from .paket import NATIVE_EXT


def fingerprint(folder):
    root = Path(folder)
    if root.is_symlink() or getattr(root, "is_junction", lambda: False)():
        raise ValueError("Bağlantılı modül klasörü reddedildi.")
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError("Bağlantılı dosya reddedildi.")
        if not path.is_file():
            continue
        if path.suffix.lower() in NATIVE_EXT + (".pyc", ".pyo", ".com", ".msi"):
            raise ValueError("Derlenmiş veya çalıştırılabilir dosya reddedildi.")
        files[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def grant(folder, allow=True):
    folder = Path(folder)
    record = folder.parent.parent / "module-grants" / (folder.name + ".sha256")
    if not allow:
        record.unlink(missing_ok=True)
        return
    record.parent.mkdir(exist_ok=True)
    record.write_text(fingerprint(folder), encoding="ascii")


def trusted(folder):
    folder = Path(folder)
    try:
        record = folder.parent.parent / "module-grants" / (folder.name + ".sha256")
        return record.read_text(encoding="ascii") == fingerprint(folder)
    except (OSError, ValueError):
        return False
