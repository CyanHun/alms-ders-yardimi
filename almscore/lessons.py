"""Ders kurallari: ALMS verisinden 'ders' kaydi uretir. Saf fonksiyonlar: ag yok, zaman disaridan verilir.

Tamamlanma ALMS'nin kendi kurallariyla hesaplanir (ALMS sayfasiyla karsilastirilarak dogrulandi):
- 10 "Canli veya Tekrar Izleme Orani": canli ve tekrar TOPLANMAZ, yuksek olan dersin kriteriyle karsilastirilir.
- 9  "Sadece Canli Izleme Orani": sadece canli oran; tekrar izleme ise yaramaz.
- Digerleri (or. 8 "Canli veya Arsiv Katilim"): yuzde aranmaz, ALMS status==2 ise tamamlanmistir.
enrollment.progress alani ALMS'nin kararinda kullanilmadigi icin hesaba katilmaz.
"""
import re
import time
from typing import Any, Dict, Iterable, List, Optional, Set

from .timeutil import fmt_tr, parse_tr

COMPLETION_LABELS = {
    0: "Kriter Yok",
    1: "Görüntüleme",
    2: "İlerleme",
    3: "Tamamlama",
    7: "Sadece Canlı Katılım",
    8: "Canlı veya Arşiv Katılım",
    9: "Sadece Canlı İzleme Oranı",
    10: "Canlı veya Tekrar İzleme Oranı",
}

# Yuzdeyle karar verilen turler ve bakilan oranlar
PCT_TYPES = {10: ("live", "replay"), 9: ("live",)}
# Yuzde aranmayan ama tekrar izlemenin ise yaradigi turler
REPLAY_HELPS_NON_PCT = (0, 1, 2, 3, 8)

# Ders saatinden bu kadar dakika once 'canli' sayilir (otomatik giris o an baslar)
LIVE_EARLY_MIN = 2


def week_num(name: str) -> int:
    m = re.search(r"(\d+)\s*\.\s*Hafta", name or "", re.IGNORECASE)
    return int(m.group(1)) if m else 999


def lesson_phase(t_start: Optional[float], t_end: Optional[float], t_now: float) -> str:
    """'upcoming' (henuz yapilmadi), 'live' (su an), 'ended' (bitti)."""
    if t_start and t_now < t_start - LIVE_EARLY_MIN * 60:
        return "upcoming"
    if t_start and t_end and t_now <= t_end:
        return "live"
    return "ended"


def build_lesson(vc: Dict[str, Any], enr: Dict[str, Any], course: Dict[str, str],
                 margin_pct: float, t_now: float) -> Dict[str, Any]:
    """Bir sanal sinif etkinligi (vc) + ilerleme kaydi (enr) -> panel/uygulama icin ders kaydi."""
    ctype = vc.get("completionType") or 0
    criteria = float(vc.get("completionCriteria") or 0.0)
    live_pct = float(enr.get("virtualClassLiveProgress") or 0.0)
    replay_pct = float(enr.get("virtualClassReplayProgress") or 0.0)
    status_code = enr.get("status") or 0
    replay_allowed = bool(vc.get("virtualClassEnableReplayAfterFinish"))
    remote_id = vc.get("virtualClassRemoteId")

    if ctype in PCT_TYPES:
        parts = {"live": live_pct, "replay": replay_pct}
        effective_pct = max(parts[k] for k in PCT_TYPES[ctype])
        alms_completed = criteria > 0 and effective_pct >= criteria
        target = min(100.0, criteria + margin_pct)
        is_completed = effective_pct >= target
        alms_result = "Tamamladı" if alms_completed else ("Başarısız" if status_code == 2 else "Devam ediyor")
        # Tekrar izleme sadece tekrar oranini artirir: hedefe ulasmak icin tekrar oraninin yetismesi gerekir
        replay_helps = "replay" in PCT_TYPES[ctype]
        replay_needed = max(0.0, target - replay_pct) if (replay_helps and not is_completed) else 0.0
    else:
        effective_pct = max(live_pct, replay_pct)
        alms_completed = status_code == 2
        target = 0.0
        is_completed = alms_completed
        alms_result = "Tamamladı" if alms_completed else "Devam ediyor"
        replay_helps = ctype in REPLAY_HELPS_NON_PCT
        replay_needed = 0.0

    t_start = parse_tr(vc.get("actualStartTime"))
    t_end = parse_tr(vc.get("actualEndTime"))
    phase = lesson_phase(t_start, t_end, t_now)
    # Tekrar izleme sadece bitmis derslerde
    can_replay_boost = replay_allowed and bool(remote_id) and replay_helps and phase == "ended"
    name = vc.get("name") or "İsimsiz Ders"

    return {
        "activityId": vc.get("activityId"),
        "name": name,
        "courseTitle": course["title"],
        "classId": course["classId"],
        "courseId": course["courseId"],
        "weekNum": week_num(name),
        "virtualClassRemoteId": remote_id,
        "replayAllowed": replay_allowed,
        "canReplayBoost": can_replay_boost,
        "durationMin": vc.get("totalVirtualClassDuration") or 0,
        "actualStartTime": vc.get("actualStartTime"),
        "actualEndTime": vc.get("actualEndTime"),
        "phase": phase,
        "startTs": t_start,
        "endTs": t_end,
        "scheduleText": f"{fmt_tr(t_start)}–{time.strftime('%H:%M', time.gmtime(t_end)) if t_end else '?'}",
        "completionType": ctype,
        "completionTypeLabel": COMPLETION_LABELS.get(ctype, f"Tip {ctype}"),
        "completionCriteria": criteria,
        "target": target,
        "isPctType": ctype in PCT_TYPES,
        "almsCompleted": alms_completed,
        "almsResult": alms_result,
        "replayNeeded": round(replay_needed, 1),
        "status": status_code,
        "isCompleted": is_completed,
        "progress": round(effective_pct, 1),
        "liveProgress": round(live_pct, 1),
        "replayProgress": round(replay_pct, 1),
        "replaySeconds": enr.get("replaySeconds") or 0,
    }


def sort_lessons(lessons: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(lessons, key=lambda x: (x["courseTitle"], x["weekNum"], x["name"]))


def replay_candidates(lessons: Iterable[Dict[str, Any]], open_ids: Set[str],
                      cooldown: Dict[str, float], now: float) -> List[Dict[str, Any]]:
    """Tekrar izlenecek dersler, izleme sirasiyla.

    Sira: 1) ALMS'de henuz gecmeyenler, bunlarin icinde once yuzde aranmayanlar (katilim yeterli, hizli biter)
          2) ALMS'yi gecmis ama guvenlik payinin altindakiler.
    Ayni grupta ders/hafta sirasi korunur.
    """
    cands = [l for l in lessons
             if not l["isCompleted"] and l["canReplayBoost"] and l["activityId"] not in open_ids
             and cooldown.get(l["activityId"], 0) < now]
    cands.sort(key=lambda l: (bool(l.get("almsCompleted")), bool(l.get("isPctType"))))
    return cands


def summary(lessons: List[Dict[str, Any]]) -> Dict[str, int]:
    total = len(lessons)
    completed = sum(1 for x in lessons if x["isCompleted"])
    return {
        "total": total,
        "completed": completed,
        "incomplete": total - completed,
        "incompleteReplayable": sum(1 for x in lessons if not x["isCompleted"] and x["canReplayBoost"]),
    }
