"""Ders kurallari. Ornekler 15-17.12.2026'da ALMS sayfasiyla karsilastirilan gercek verilerden."""
from almscore.lessons import build_lesson, lesson_phase, replay_candidates, summary, week_num
from almscore.timeutil import parse_tr

COURSE = {"title": "Temel Bilgi Teknolojileri", "classId": "C1", "courseId": "K1"}
NOW = parse_tr("2026-12-17T16:00:00")


def vc(**kw):
    d = {"activityId": "A1", "name": "2. Hafta - Temel Bilgi Teknolojileri", "activityType": "VirtualClass",
         "completionType": 10, "completionCriteria": 70.0, "virtualClassRemoteId": "R1",
         "virtualClassEnableReplayAfterFinish": True, "totalVirtualClassDuration": 155,
         "actualStartTime": "2026-10-09T09:00:00", "actualEndTime": "2026-10-09T11:35:00"}
    d.update(kw)
    return d


def enr(live=0, replay=0, status=0, progress=0):
    return {"virtualClassLiveProgress": live, "virtualClassReplayProgress": replay, "status": status,
            "progress": progress}


def test_canli_ve_tekrar_toplanmaz_yuksek_olan_sayilir():
    # TBT 2. Hafta: canli %66, tekrar %15, kriter %70 -> ALMS "Basarisiz Oldu"
    l = build_lesson(vc(), enr(live=66, replay=15, status=2, progress=71), COURSE, 0, NOW)
    assert l["progress"] == 66
    assert l["almsResult"] == "Başarısız"
    assert not l["almsCompleted"] and not l["isCompleted"]
    assert l["replayNeeded"] == 55  # tekrar orani tek basina %70'e cikmali


def test_enrollment_progress_kullanilmaz():
    l = build_lesson(vc(), enr(live=66, replay=5, status=2, progress=71), COURSE, 0, NOW)
    assert l["progress"] == 66 and not l["isCompleted"]


def test_kriteri_gecen_ders_tamamlandi():
    # TBT 9. Hafta: canli %76, kriter %70
    l = build_lesson(vc(), enr(live=76, status=2, progress=77), COURSE, 0, NOW)
    assert l["almsResult"] == "Tamamladı" and l["isCompleted"] and l["replayNeeded"] == 0


def test_guvenlik_payi_hedefi_yukseltir_ama_alms_sonucunu_degistirmez():
    l = build_lesson(vc(), enr(live=76, status=2), COURSE, 10, NOW)
    assert l["target"] == 80
    assert l["almsCompleted"] and not l["isCompleted"]
    assert l["replayNeeded"] == 80


def test_hedef_100u_gecmez():
    l = build_lesson(vc(completionCriteria=95.0), enr(), COURSE, 30, NOW)
    assert l["target"] == 100


def test_katilim_dersi_yuzde_aramaz():
    # Yapay Zeka "Ders": "Canli veya Arsiv Katilim", canli %42 -> ALMS "Tamamladi"
    l = build_lesson(vc(completionType=8, completionCriteria=0.0), enr(live=42, status=2), COURSE, 0, NOW)
    assert l["almsResult"] == "Tamamladı" and l["isCompleted"] and not l["isPctType"]
    assert l["completionTypeLabel"] == "Canlı veya Arşiv Katılım"


def test_katilim_dersi_katilmadiysa_tekrar_izlenir():
    l = build_lesson(vc(completionType=8, completionCriteria=0.0), enr(), COURSE, 0, NOW)
    assert not l["isCompleted"] and l["canReplayBoost"]


def test_sadece_canli_turunde_tekrar_ise_yaramaz():
    l = build_lesson(vc(completionType=9), enr(live=10), COURSE, 0, NOW)
    assert not l["isCompleted"] and not l["canReplayBoost"]


def test_tekrar_izleme_kapaliysa_aday_degil():
    l = build_lesson(vc(virtualClassEnableReplayAfterFinish=False), enr(), COURSE, 0, NOW)
    assert not l["canReplayBoost"]


def test_gelecek_ders_tekrar_izlenmez():
    # TBT 12. Hafta: 18.12 09:00-11:35, oturum kimligi onceden olusmus
    l = build_lesson(vc(actualStartTime="2026-12-18T09:00:00", actualEndTime="2026-12-18T11:35:00"), enr(),
                     COURSE, 0, NOW)
    assert l["phase"] == "upcoming" and not l["canReplayBoost"]
    assert l["scheduleText"] == "18.12 09:00–11:35"


def test_ders_evresi():
    s, e = parse_tr("2026-12-18T09:00:00"), parse_tr("2026-12-18T11:35:00")
    assert lesson_phase(s, e, parse_tr("2026-12-18T08:57:00")) == "upcoming"
    assert lesson_phase(s, e, parse_tr("2026-12-18T08:58:30")) == "live"  # 2 dk erken
    assert lesson_phase(s, e, parse_tr("2026-12-18T11:35:00")) == "live"
    assert lesson_phase(s, e, parse_tr("2026-12-18T11:36:00")) == "ended"
    assert lesson_phase(None, None, NOW) == "ended"


def test_hafta_numarasi():
    assert week_num("12. Hafta - Temel Bilgi Teknolojileri") == 12
    assert week_num("4.Hafta Çalışma Notları") == 4
    assert week_num("Ders") == 999


def _cand(aid, alms_completed=False, pct=True, done=False, boost=True):
    return {"activityId": aid, "isCompleted": done, "canReplayBoost": boost, "almsCompleted": alms_completed,
            "isPctType": pct}


def test_izleme_sirasi():
    lessons = [_cand("gecmis_ama_pay_alti", alms_completed=True), _cand("basarisiz_yuzde"),
               _cand("katilim", pct=False), _cand("tamam", done=True), _cand("kayit_yok", boost=False),
               _cand("acik"), _cand("beklemede")]
    out = [l["activityId"] for l in replay_candidates(lessons, {"acik"}, {"beklemede": 2000.0}, 1000.0)]
    assert out == ["katilim", "basarisiz_yuzde", "gecmis_ama_pay_alti"]


def test_bekleme_suresi_dolunca_aday_olur():
    out = replay_candidates([_cand("x")], set(), {"x": 999.0}, 1000.0)
    assert [l["activityId"] for l in out] == ["x"]


def test_ozet():
    s = summary([_cand("a", done=True), _cand("b"), _cand("c", boost=False)])
    assert s == {"total": 3, "completed": 1, "incomplete": 2, "incompleteReplayable": 1}
