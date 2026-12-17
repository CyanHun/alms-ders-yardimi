"""Bilgisayarin gucune gore ayni anda kac ders izlenebilecegini onerir.

Olcumler: bir ders ~0.65 cekirdek ve ~800 MB RAM harciyor (VDS'te Chromium, Windows'ta Edge ayni).
Sinir cogu bilgisayarda islemci degil RAM: oneri o an BOS olan RAM'e bakar (kullanicinin acik programlari dusulmus olur).
"""
from typing import Any, Dict, Optional

PER_LESSON_MB = 850       # bir dersin RAM'i (pay dahil)
PER_LESSON_CORE = 0.7     # bir dersin islemcisi
HEADROOM_MB = 400         # sistem rahat kalsin diye bos birakilan RAM
RESERVED_CORES = 1        # sisteme birakilan cekirdek
MAX_SLOTS = 8


def suggest_slots(available_mb: float, cores: int, max_slots: int = MAX_SLOTS) -> Dict[str, Any]:
    """Saf hesap: bos RAM (MB) ve fiziksel cekirdek sayisina gore oneri."""
    by_ram = int(max(0.0, available_mb - HEADROOM_MB) // PER_LESSON_MB)
    by_cpu = int(max(0, cores - RESERVED_CORES) // PER_LESSON_CORE)
    n = max(1, min(by_ram, by_cpu, max_slots))
    if by_ram <= by_cpu:
        reason = (f"Boş RAM {available_mb / 1024:.1f} GB; her ders yaklaşık {PER_LESSON_MB} MB kullanıyor."
                  + (" Açık programları kapatırsanız daha fazla ders izlenebilir." if by_ram < max_slots else ""))
    else:
        reason = f"{cores} çekirdek; her ders yaklaşık {PER_LESSON_CORE} çekirdek kullanıyor, 1 çekirdek sisteme bırakıldı."
    tight = by_ram < 1  # 1 ders bile rahat sigmiyor
    if tight:
        reason += " Uyarı: boş RAM 1 ders için bile az, bilgisayar yavaşlayabilir."
    return {"suggested": n, "byRam": by_ram, "byCpu": by_cpu, "tight": tight, "reason": reason}


def measure() -> Dict[str, Any]:
    """Bu bilgisayarin olculeri (psutil)."""
    import psutil
    vm = psutil.virtual_memory()
    return {
        "cpu": round(psutil.cpu_percent()),
        "ram": round(vm.percent),
        "appMb": round(psutil.Process().memory_info().rss / 1048576),
        "totalMb": round(vm.total / 1024 / 1024),
        "availableMb": round(vm.available / 1024 / 1024),
        "cores": psutil.cpu_count(logical=False) or psutil.cpu_count() or 1,
        "threads": psutil.cpu_count() or 1,
    }


def suggest_for_this_pc(max_slots: int = MAX_SLOTS, m: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    m = m or measure()
    return {**m, **suggest_slots(m["availableMb"], m["cores"], max_slots)}
