"""Zaman yardimcilari.

ALMS saatleri Turkiye yerel saatinde ve saat dilimsiz gelir ("2026-12-18T09:00:00").
Karsilastirma icin hepsini "Turkiye saatine gore naif epoch" olarak tutuyoruz:
now_tr() ve parse_tr() ayni olcekte sayilar dondurur. Turkiye UTC+3, yaz saati yok.
"""
import calendar
import time
from typing import Optional
from urllib.parse import urlsplit

TR_OFFSET = 3 * 3600


def now_tr() -> float:
    """Simdiki zaman, Turkiye yerel saatine gore naif epoch."""
    return time.time() + TR_OFFSET


def parse_tr(ts: Optional[str]) -> Optional[float]:
    """ALMS'nin '2026-12-18T09:00:00' bicimindeki yerel saatini now_tr() ile karsilastirilabilir sayiya cevirir."""
    if not ts:
        return None
    try:
        return float(calendar.timegm(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")))
    except Exception:
        return None


def fmt_tr(t: Optional[float]) -> str:
    """'18.12 09:00' bicimi (t: parse_tr/now_tr olceginde)."""
    return time.strftime("%d.%m %H:%M", time.gmtime(t)) if t else "?"


def stamp_tr() -> str:
    """Dosya adi icin '20261217_154327' bicimi."""
    return time.strftime("%Y%m%d_%H%M%S", time.gmtime(now_tr()))


def safe_url(u: str) -> str:
    """Giris linkindeki anahtar/parametreleri loga yazmamak icin sadece sema+host+yol."""
    try:
        p = urlsplit(u)
        return f"{p.scheme}://{p.netloc}{p.path}"
    except Exception:
        return "?"
