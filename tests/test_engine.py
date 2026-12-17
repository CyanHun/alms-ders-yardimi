"""Bolme motoru: sahte ALMS istemcisi ve sahte oynaticiyla (ag ve tarayici yok)."""
import asyncio
import time

import pytest

from almscore.client import AlmsError
from almscore.engine import Engine, Player
from almscore.storage import Storage
from almscore.timeutil import now_tr


def run(coro):
    return asyncio.run(coro)


class FakePlayer(Player):
    max_slots = 8

    def __init__(self, n=4):
        self.slot_count = n
        self.open_calls = []
        self.alive = {}

    async def open(self, slot, url, live):
        self.open_calls.append((slot, url, live))
        self.alive[slot] = True

    def is_alive(self, slot):
        return (self.alive.get(slot, False), None if self.alive.get(slot) else 1)

    async def close(self, slot):
        self.alive[slot] = False


class FakeClient:
    def __init__(self, lessons_vc, enr=None, courses=None):
        self.username, self.password = "26900000", "x"
        self.vcs = lessons_vc
        self.enr = enr or {}
        self.courses = courses or [{"title": "Ders", "classId": "C", "courseId": "K"}]
        self.join_fail = set()       # bu aid'ler icin join hata verir
        self.join_fail_times = {}    # aid -> kac kez hata versin
        self.live = []
        self.calc_calls = []
        self.calc_fail = False

    async def start(self): pass
    async def close(self): pass

    async def enrolled_courses(self):
        return self.courses

    async def activities(self, course):
        return self.vcs

    async def enrollments(self):
        return self.enr

    async def join_url(self, lesson):
        aid = lesson["activityId"]
        if aid in self.join_fail:
            raise AlmsError("link yok")
        if self.join_fail_times.get(aid, 0) > 0:
            self.join_fail_times[aid] -= 1
            raise AlmsError("ders baslamadi")
        return f"https://x.perculus.com/app/?t={aid}"

    async def calculate_progress(self, lesson):
        self.calc_calls.append(lesson["activityId"])
        if self.calc_fail:
            raise AlmsError("400")

    async def live_classes(self):
        return self.live

    async def set_credentials(self, u, p):
        changed = u != self.username
        self.username, self.password = u, p
        return changed

    def account_public(self):
        return {"username": self.username}


def vc(aid, ctype=10, start="2026-10-09T09:00:00", end="2026-10-09T11:35:00", **kw):
    d = {"activityId": aid, "name": f"{aid} Hafta", "activityType": "VirtualClass", "completionType": ctype,
         "completionCriteria": 70.0 if ctype == 10 else 0.0, "virtualClassRemoteId": "R-" + aid,
         "virtualClassEnableReplayAfterFinish": True, "totalVirtualClassDuration": 155,
         "actualStartTime": start, "actualEndTime": end}
    d.update(kw)
    return d


def make(tmp_path, vcs, enr=None, n=4):
    client = FakeClient(vcs, enr)
    player = FakePlayer(n)
    eng = Engine(client, player, Storage(str(tmp_path)))
    return eng, client, player


# ---------------------------------------------------------------- doldurma
def test_bos_bolmeler_sirayla_dolar(tmp_path):
    eng, client, player = make(tmp_path, [vc("A"), vc("B"), vc("C")])
    run(eng.scan())
    res = run(eng.fill())
    assert [(o["slot"], o["name"]) for o in res["opened"]] == [(1, "A Hafta"), (2, "B Hafta"), (3, "C Hafta")]
    assert not eng.slots[4]["active"]


def test_bolme_sayisi_oynaticidan_gelir(tmp_path):
    eng, client, player = make(tmp_path, [vc(str(i)) for i in range(10)], n=8)
    run(eng.scan())
    assert len(run(eng.fill())["opened"]) == 8


def test_acilamayan_dersin_yerine_siradaki(tmp_path):
    eng, client, player = make(tmp_path, [vc("A"), vc("B")])
    client.join_fail = {"A"}
    run(eng.scan())
    res = run(eng.fill())
    assert [(o["slot"], o["name"]) for o in res["opened"]] == [(1, "B Hafta")]


def test_gelecek_ders_acilmaz(tmp_path):
    eng, client, player = make(tmp_path, [vc("YARIN", start="2099-01-01T09:00:00", end="2099-01-01T11:00:00")])
    run(eng.scan())
    assert run(eng.fill())["opened"] == []


def test_coken_oynatici_bos_bolme_olur_ve_yeniden_dolar(tmp_path):
    eng, client, player = make(tmp_path, [vc("A")], n=1)
    run(eng.scan())
    run(eng.fill())
    player.alive[1] = False
    assert eng.slots_public()[1]["active"] is False
    run(eng.auto_fill())
    assert eng.slots[1]["active"] and len(player.open_calls) == 2


def test_auto_next_kapaliysa_doldurmaz(tmp_path):
    eng, client, player = make(tmp_path, [vc("A")])
    eng.auto_next = False
    run(eng.scan())
    run(eng.auto_fill())
    assert player.open_calls == []


# ---------------------------------------------------------------- takilma ve kapatma
def _open(eng, slot, aid, opened_min, gain_min, live=False, pct_open=10, last=20, **lesson_kw):
    now = time.time()
    lesson = {"activityId": aid, "name": aid, "durationMin": 155, "isCompleted": False, "almsCompleted": False,
              "replayNeeded": 40}
    lesson.update(lesson_kw)
    eng.slots[slot] = {"active": True, "lesson": lesson, "openedAt": now - opened_min * 60, "isLive": live,
                       "pctAtOpen": pct_open, "lastPct": last, "lastGainTs": now - gain_min * 60}
    eng.player.alive[slot] = True
    return now


def test_artan_ders_acik_kalir(tmp_path):
    eng, _, _ = make(tmp_path, [])
    eng.last_sync_ok = True
    _open(eng, 1, "A", 30, 1)
    assert run(eng.check_slots_to_close()) == []


def test_12_dk_artmayan_ders_kapanir(tmp_path):
    eng, _, _ = make(tmp_path, [])
    eng.last_sync_ok = True
    _open(eng, 1, "A", 60, 13, pct_open=10, last=40)
    r = run(eng.check_slots_to_close())
    assert r and r[0][0] == 1 and "A" not in eng.cooldown


def test_hic_artmayan_derse_6_saat_bekleme(tmp_path):
    eng, _, _ = make(tmp_path, [])
    eng.last_sync_ok = True
    now = _open(eng, 1, "A", 15, 13, pct_open=10, last=10)
    run(eng.check_slots_to_close(now=now))
    assert eng.cooldown["A"] >= now + 6 * 3600 - 1


def test_senkron_basarisizken_takilma_sayilmaz(tmp_path):
    eng, _, _ = make(tmp_path, [])
    eng.last_sync_ok = False
    _open(eng, 1, "A", 60, 30)
    assert run(eng.check_slots_to_close()) == []


def test_hedefe_ulasan_ders_kapanir(tmp_path):
    eng, _, _ = make(tmp_path, [])
    _open(eng, 1, "A", 5, 1, isCompleted=True)
    assert run(eng.check_slots_to_close())[0][1] == "hedefe ulasti"


# ---------------------------------------------------------------- canli ders
def test_canli_ders_saati_bitmeden_kapanmaz(tmp_path):
    eng, _, _ = make(tmp_path, [])
    eng.live_check_ok, eng.live_now, eng.last_sync_ok = True, set(), True
    _open(eng, 1, "L", 30, 30, live=True, isCompleted=True, endTs=now_tr() + 3600)
    assert run(eng.check_slots_to_close()) == []


def test_canli_ders_listeden_dustukten_10_dk_sonra_kapanir(tmp_path):
    eng, _, _ = make(tmp_path, [])
    eng.live_check_ok, eng.live_now = True, set()
    now = _open(eng, 1, "L", 160, 30, live=True, endTs=now_tr() - 60)
    assert run(eng.check_slots_to_close(now=now)) == []
    assert run(eng.check_slots_to_close(now=now + 5 * 60)) == []
    r = run(eng.check_slots_to_close(now=now + 10 * 60 + 1))
    assert r and r[0] == (1, "canli ders bitti")


def test_canli_ders_listede_oldukca_kapanmaz(tmp_path):
    eng, _, _ = make(tmp_path, [])
    eng.live_check_ok, eng.live_now = True, {"L"}
    now = _open(eng, 1, "L", 200, 100, live=True, endTs=now_tr() - 3600)
    assert run(eng.check_slots_to_close(now=now + 3600)) == []


def test_canli_bolme_secimi(tmp_path):
    eng, _, _ = make(tmp_path, [])
    _open(eng, 1, "a", 5, 1, almsCompleted=False, replayNeeded=10)
    assert eng.pick_slot_for_live() == 2  # bos bolme
    _open(eng, 2, "b", 5, 1, almsCompleted=True, replayNeeded=5)
    _open(eng, 3, "c", 5, 1, almsCompleted=False, replayNeeded=50)
    _open(eng, 4, "d", 5, 1, live=True)
    assert eng.pick_slot_for_live() == 2  # ALMS'yi gecmis olan feda edilir
    eng.slots[2]["lesson"]["almsCompleted"] = False
    assert eng.pick_slot_for_live() == 3  # kalani en cok olan
    assert eng.pick_slot_for_live() != 4  # baska canli derse dokunulmaz


def test_ders_saatinde_giris_ve_yeniden_deneme(tmp_path):
    t = now_tr()
    start = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t - 60))
    end = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t + 3600))
    eng, client, player = make(tmp_path, [vc("CANLI", start=start, end=end)])
    client.join_fail_times["CANLI"] = 2
    run(eng.scan())
    for _ in range(4):
        run(eng.join_scheduled_live())
    assert [c for c in player.open_calls if c[2]] == [(1, "https://x.perculus.com/app/?t=CANLI", True)]
    assert "CANLI" in eng.joined_live_ids and eng.slots[1]["isLive"]


def test_ders_saati_gelmeden_girilmez(tmp_path):
    t = now_tr()
    start = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t + 3600))
    end = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t + 7200))
    eng, client, player = make(tmp_path, [vc("SONRA", start=start, end=end)])
    run(eng.scan())
    run(eng.join_scheduled_live())
    assert player.open_calls == []


def test_canli_listeden_giris_ham_veri_ve_yeniden_deneme(tmp_path, caplog):
    t = now_tr()
    start = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t - 60))
    end = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t + 3600))
    eng, client, player = make(tmp_path, [vc("CL", start=start, end=end)])
    client.live = [{"activityId": "CL", "name": "Canli", "actualStartTime": start, "actualEndTime": end}]
    client.join_fail_times["CL"] = 2
    caplog.set_level("INFO", logger="almscore")
    for _ in range(4):
        run(eng.check_live_list())
    assert len([c for c in player.open_calls if c[2]]) == 1
    assert eng.live_now == {"CL"} and eng.live_check_ok
    assert "Canli ders HAM VERI" in caplog.text
    assert "deneme 1/15" in caplog.text


def test_canli_sorgu_hatasi(tmp_path):
    eng, client, _ = make(tmp_path, [])

    async def boom():
        raise AlmsError("500")
    client.live_classes = boom
    run(eng.check_live_list())
    assert eng.live_check_ok is False


# ---------------------------------------------------------------- senkron, ayar, hesap
def test_senkron_artisi_kaydeder(tmp_path):
    enr = {"A": {"virtualClassReplayProgress": 30}}
    eng, client, player = make(tmp_path, [vc("A")], enr={})
    run(eng.scan())
    run(eng.fill())
    eng.slots[1]["lastGainTs"] = 0
    client.enr = enr
    run(eng.sync_progress(only_active=True))
    assert eng.slots[1]["lastPct"] == 30 and eng.slots[1]["lastGainTs"] > 0
    assert eng.last_sync_ok and client.calc_calls == ["A"]


def test_senkron_hatasi_isaretlenir(tmp_path):
    eng, client, _ = make(tmp_path, [vc("A")])
    run(eng.scan())
    run(eng.fill())
    client.calc_fail = True
    run(eng.sync_progress(only_active=True))
    assert eng.last_sync_ok is False


def test_ayarlar_dogrulanir_ve_kalici(tmp_path):
    eng, _, _ = make(tmp_path, [])
    with pytest.raises(ValueError):
        run(eng.update_settings({"marginPct": 50}))
    with pytest.raises(ValueError):
        run(eng.update_settings({"marginPct": "abc"}))
    run(eng.update_settings({"marginPct": 5, "autoLive": True, "autoNext": False}))
    eng2, _, _ = make(tmp_path, [])
    assert eng2.settings_public() == {"autoNext": False, "autoLive": True, "marginPct": 5.0, "slotCount": 4,
                                      "maxSlots": 8}


def test_hesap_degisince_eski_dersler_unutulur(tmp_path):
    eng, client, _ = make(tmp_path, [vc("A")])
    run(eng.scan())
    client.vcs = []
    run(eng.set_account("26999999", "y"))
    assert eng.cached_lessons == []


def test_tick_her_3_turda_senkron_ve_kapatma(tmp_path):
    eng, client, _ = make(tmp_path, [vc("A")])
    eng.auto_live = False
    run(eng.scan())
    run(eng.fill())
    run(eng.tick(1))
    assert client.calc_calls == []
    run(eng.tick(3))
    assert client.calc_calls == ["A"]


def test_state_yapisi(tmp_path):
    eng, _, _ = make(tmp_path, [vc("A")])
    run(eng.scan())
    st = eng.state()
    assert set(st) == {"summary", "settings", "slots", "lessons", "account", "scanError"}
    assert set(st["summary"]) >= {"total", "completed", "incomplete", "incompleteReplayable", "lastScanTs",
                                  "lastSyncTs", "courseCount"}
    assert set(st["slots"][1]) == {"slot", "position", "active", "elapsedMin", "noGainMin", "lesson"}


# ---------------------------------------------------------------- bolme sayisi
def test_bolme_sayisi_artar_ve_yeni_bolmeler_dolar(tmp_path):
    eng, client, player = make(tmp_path, [vc(str(i)) for i in range(6)], n=2)
    run(eng.scan())
    run(eng.fill())
    run(eng.update_settings({"slotCount": 5}))
    assert eng.slot_ids == [1, 2, 3, 4, 5] and player.slot_count == 5
    assert len(run(eng.fill())["opened"]) == 3


def test_bolme_sayisi_azalinca_fazlalar_kapanir(tmp_path):
    eng, client, player = make(tmp_path, [vc(str(i)) for i in range(6)], n=4)
    run(eng.scan())
    run(eng.fill())
    run(eng.update_settings({"slotCount": 2}))
    assert eng.slot_ids == [1, 2] and set(eng.slots) == {1, 2}
    assert player.alive[3] is False and player.alive[4] is False
    assert eng.slots[1]["active"] and eng.slots[2]["active"]


def test_bolme_sayisi_siniri_ve_kalicilik(tmp_path):
    eng, _, _ = make(tmp_path, [])
    with pytest.raises(ValueError):
        run(eng.update_settings({"slotCount": 9}))
    with pytest.raises(ValueError):
        run(eng.update_settings({"slotCount": 0}))
    run(eng.update_settings({"slotCount": 6}))
    eng2, _, p2 = make(tmp_path, [])
    assert eng2.slot_ids == list(range(1, 7)) and p2.slot_count == 6


def test_kayitli_sayi_oynaticinin_sinirini_asamaz(tmp_path):
    eng, _, _ = make(tmp_path, [])
    run(eng.update_settings({"slotCount": 8}))
    client = FakeClient([])
    vds = FakePlayer(4)
    vds.max_slots = 4  # VDS: 2x2
    eng2 = Engine(client, vds, Storage(str(tmp_path)))
    assert eng2.slot_ids == [1, 2, 3, 4]
def test_canli_listedeki_yaklasan_derse_erken_girilmez(tmp_path, caplog):
    # 17.12.2026: ALMS 'virtualclass/my' yarinki dersi de dondurdu, panel aksamdan girmisti
    t = now_tr()
    start = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t + 15 * 3600))
    end = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t + 17 * 3600))
    eng, client, player = make(tmp_path, [vc("YARIN", start=start, end=end)])
    client.live = [{"activityId": "YARIN", "actualStartTime": start, "actualEndTime": end,
                    "userAvatarPath": "https://s3.example/a.png?X-Amz-Signature=gizli"}]
    caplog.set_level("INFO", logger="almscore")
    run(eng.check_live_list())
    assert player.open_calls == [] and "YARIN" not in eng.joined_live_ids
    assert eng.live_now == {"YARIN"}
    assert "HAM VERI (upcoming)" in caplog.text and "X-Amz-Signature" not in caplog.text
