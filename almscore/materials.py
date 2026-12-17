"""Ders materyalleri: ALMS etkinliklerinden indirilebilir dosya listesi. Saf fonksiyonlar.

ALMS verisi (17.12.2026 dogrulandi):
- Document etkinliklerinde 'file' listesi: fileId, fileName, extension, size, filePath.
- filePath'e giris anahtariyla istek -> 15 dk gecerli imzali depolama linki (s3.cloud2biz.com) -> dosya.
- Hafta: etkinligin termWeekIds'i, api/activity/contentpagemenu 'termWeeks' ile eslesir (week, weekLabel).
- Assignment etkinliklerindeki dosyalar ogrencinin kendi yukledigi dosyalar olabilir (ayri secenek).
"""
from typing import Any, Dict, List

GENERAL_WEEK = "Genel"


def week_map(menu: Any) -> Dict[str, Dict[str, Any]]:
    """contentpagemenu yaniti -> termWeekId: {'num': 7, 'name': '7. Hafta'}."""
    out: Dict[str, Dict[str, Any]] = {}
    for w in (menu or {}).get("termWeeks") or []:
        wid = w.get("termWeekId")
        if not wid:
            continue
        num = w.get("week")
        if w.get("notWeekly"):
            out[wid] = {"num": 900, "name": (w.get("notWeeklyName") or GENERAL_WEEK).strip()}
        elif isinstance(num, int) and num > 0:
            label = "Hafta" if (w.get("termType") or "Hafta") in ("Hafta", "0") else w.get("termType")
            out[wid] = {"num": num, "name": f"{num}. {label}"}
        else:
            out[wid] = {"num": 0, "name": GENERAL_WEEK}
    return out


def build_materials(course: Dict[str, str], activities: List[Dict[str, Any]], weeks: Dict[str, Dict[str, Any]],
                    include_assignments: bool = False) -> List[Dict[str, Any]]:
    """Dersin indirilebilir dosyalari (hafta ve etkinlik adiyla), hafta sirasinda."""
    types = ("Document", "Assignment") if include_assignments else ("Document",)
    items: List[Dict[str, Any]] = []
    for a in activities:
        if a.get("activityType") not in types:
            continue
        wk = next((weeks[t] for t in (a.get("termWeekIds") or []) if t in weeks), {"num": 0, "name": GENERAL_WEEK})
        for f in a.get("file") or []:
            if not f.get("fileId") or not f.get("filePath"):
                continue
            try:
                size = int(f.get("size") or 0)
            except (TypeError, ValueError):
                size = 0
            items.append({
                "key": f["fileId"],
                "courseTitle": course["title"],
                "classId": course["classId"],
                "activityName": a.get("name") or "",
                "activityType": a.get("activityType"),
                "weekNum": wk["num"],
                "weekName": wk["name"],
                "fileName": f.get("fileName") or (f["fileId"] + (f.get("extension") or "")),
                "ext": (f.get("extension") or "").lower(),
                "size": size,
                "filePath": f["filePath"],
            })
    items.sort(key=lambda x: (x["weekNum"], x["activityName"], x["fileName"]))
    return items
