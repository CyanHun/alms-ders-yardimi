"""Demo modu: gercek ALMS ve tarayici olmadan arayuzu calistirir (gelistirme ve tanitim icin).

Ders adlari geneldir; gercek bir ogrenciye ait veri yoktur. Durumlar gercekte gorulenleri yansitir:
kriteri gecmis, basarisiz (canli %66 < %70), katilim dersi, yarinki canli ders...
"""
import time
from typing import Any, Dict, List, Optional, Tuple

from almscore.client import AlmsError
from almscore.engine import Player
from almscore.timeutil import now_tr

from .playwright_player import unsaved_of


def _ts(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t))


def _demo_data() -> Tuple[List[Dict[str, str]], Dict[str, List[Dict[str, Any]]], Dict[str, Dict[str, Any]]]:
    courses = [
        {"title": "Fizik - I", "classId": "DC1", "courseId": "DK1"},
        {"title": "İngilizce - I", "classId": "DC2", "courseId": "DK2"},
        {"title": "Matematik - I", "classId": "DC3", "courseId": "DK3"},
        {"title": "Tarih - I", "classId": "DC4", "courseId": "DK4"},
    ]
    t = now_tr()
    past = lambda d: (_ts(t - d * 86400), _ts(t - d * 86400 + 9300))  # noqa: E731
    acts: Dict[str, List[Dict[str, Any]]] = {c["classId"]: [] for c in courses}
    enr: Dict[str, Dict[str, Any]] = {}

    def add(cls, aid, name, ctype=10, crit=70.0, live=0, replay=0, status=0, when=None, dur=155):
        s, e = when or past(7)
        acts[cls].append({"activityId": aid, "name": name, "activityType": "VirtualClass", "completionType": ctype,
                          "completionCriteria": crit, "virtualClassRemoteId": "R-" + aid,
                          "virtualClassEnableReplayAfterFinish": True, "totalVirtualClassDuration": dur,
                          "actualStartTime": s, "actualEndTime": e})
        enr[aid] = {"activityId": aid, "virtualClassLiveProgress": live, "virtualClassReplayProgress": replay,
                    "status": status, "replaySeconds": int(replay * 70)}

    add("DC1", "F1", "1. Hafta - Fizik", live=95, status=2, when=past(70))
    add("DC1", "F2", "2. Hafta - Fizik", live=66, replay=20, status=2, when=past(63))
    add("DC1", "F3", "3. Hafta - Fizik", replay=35, when=past(56))
    add("DC1", "F4", "4. Hafta - Fizik", when=past(49))
    add("DC1", "F5", "5. Hafta - Fizik", when=(_ts(t + 18 * 3600), _ts(t + 18 * 3600 + 9300)))
    add("DC2", "I1", "1. Hafta: Açılış", ctype=8, crit=0, live=73, status=2, when=past(70))
    add("DC2", "I2", "2. Hafta: Present Simple", ctype=8, crit=0, when=past(63))
    add("DC2", "I3", "3. Hafta: Past Simple", crit=75, replay=48, when=past(56))
    add("DC2", "I4", "4. Hafta: Future", crit=75, live=94, status=2, when=past(49))
    add("DC3", "M1", "1. Hafta - Matematik", live=99, status=2, when=past(70))
    add("DC3", "M2", "2. Hafta - Matematik", replay=12, when=past(63))
    add("DC3", "M3", "3. Hafta - Matematik", when=past(56))
    add("DC4", "T1", "1. Hafta - Tarih", ctype=8, crit=0, live=42, status=2, when=past(70), dur=60)
    add("DC4", "T2", "2. Hafta - Tarih", live=76, status=2, when=past(63))

    # Materyaller (Document) ve haftalar
    def doc(cls, week, name, files):
        acts[cls].append({"activityId": "D-" + name, "activityType": "Document", "name": name,
                          "termWeekIds": [f"{cls}-W{week}"],
                          "file": [{"fileId": f"{cls}-{name}-{fn}", "fileName": fn, "extension": "." + fn.rsplit(".", 1)[-1],
                                    "size": str(sz), "filePath": f"https://demo.local/api/file/{cls}/{fn}/download"}
                                   for fn, sz in files]})
    doc("DC1", 1, "1. Hafta Ders Notu", [("Fizik_1_Hafta.pdf", 2_400_000), ("Kuvvet_Ornekleri.docx", 180_000)])
    doc("DC1", 2, "2. Hafta Sunum", [("Hareket.pptx", 5_100_000)])
    doc("DC1", 3, "3. Hafta Ders Notu", [("Enerji.pdf", 1_900_000)])
    doc("DC2", 1, "Week 1 Materials", [("Unit1_Vocabulary.pdf", 650_000), ("Unit1_Audio.mp3", 3_200_000)])
    doc("DC2", 2, "Week 2 Worksheet", [("Present_Simple.docx", 95_000)])
    doc("DC3", 1, "Ders Kitabı Bölüm 1", [("Kumeler.pdf", 3_800_000)])
    doc("DC3", 2, "Alıştırmalar", [("Fonksiyonlar_Soru.pdf", 720_000), ("Cozumler.pdf", 910_000)])
    doc("DC4", 1, "Okuma Listesi", [("Kaynakca.docx", 60_000)])
    return courses, acts, enr


class DemoClient:
    """AlmsClient'in demo karsiligi: her sifreyi kabul eder."""

    def __init__(self, storage):
        self.storage = storage
        self.username, self.password = storage.load_credentials()
        self.profile: Dict[str, str] = {"fullName": "DEMO ÖĞRENCİ", "studentNo": self.username or "26900000"}
        self.login_error: Optional[str] = None
        self.access_token: Optional[str] = None
        self._courses, self._acts, self._enr = _demo_data()
        self._open_since: Dict[str, float] = {}

    async def start(self): pass
    async def close(self): pass

    async def check_login(self, username: str, password: str) -> Dict[str, str]:
        if password == "yanlis":
            raise AlmsError("ALMS kullanıcı adı veya şifresi kabul edilmedi (demo: 'yanlis' şifresi reddedilir).")
        return {"fullName": "DEMO ÖĞRENCİ", "studentNo": username}

    async def set_credentials(self, username: str, password: str) -> bool:
        if password == "yanlis":
            raise AlmsError("ALMS kullanıcı adı veya şifresi kabul edilmedi (demo: 'yanlis' şifresi reddedilir).")
        self.storage.save_credentials(username, password)
        changed = username != self.username
        self.username, self.password = username, password
        self.profile = {"fullName": "DEMO ÖĞRENCİ", "studentNo": username}
        return changed

    def account_public(self) -> Dict[str, Any]:
        return {"username": self.username, "fullName": self.profile.get("fullName", "") if self.username else "",
                "studentNo": self.profile.get("studentNo", "") if self.username else "",
                "hasPassword": bool(self.password), "error": self.login_error}

    async def enrolled_courses(self):
        return self._courses

    async def activities(self, course):
        return self._acts.get(course["classId"], [])

    async def enrollments(self):
        return self._enr

    async def join_url(self, lesson):
        self._open_since.setdefault(lesson["activityId"], time.time())
        return f"https://demo.perculus.local/app/?d={lesson['activityId']}"

    async def calculate_progress(self, lesson):
        """Demo: acik derslerin tekrar orani dakikada ~%1 artar (310 sn'lik bloklarla)."""
        aid = lesson["activityId"]
        if aid in self._open_since:
            played = time.time() - self._open_since[aid]
            blocks = int(played // 310)
            e = self._enr[aid]
            base = e.setdefault("_base", e["virtualClassReplayProgress"])
            e["virtualClassReplayProgress"] = min(100, base + blocks * 4)

    async def live_classes(self):
        return []

    async def content_menu(self, course):
        cls = course["classId"]
        return {"termWeeks": [{"termWeekId": f"{cls}-W{n}", "week": n, "termType": "Hafta", "notWeekly": False}
                              for n in range(1, 15)]}

    async def download_file(self, file_path, dest, on_progress=None):
        """Demo: gercek dosya yerine kucuk bir yer tutucu yazar (ilerleme cubugu gorunsun diye yavas)."""
        import asyncio
        data = ("DEMO dosyası: " + file_path.rsplit("/", 2)[-2] + "\n").encode("utf-8")
        total = len(data) * 40
        part = dest + ".part"
        with open(part, "wb") as f:
            for i in range(40):
                f.write(data)
                if on_progress:
                    on_progress((i + 1) * len(data), total)
                await asyncio.sleep(0.03)
            # gercek boyuta tamamla (seyrek dosya, diskte yer kaplamaz) ki "zaten indirildi" kontrolu calissin
            size = self._file_sizes().get(file_path)
            if size and size > total:
                f.truncate(size)
                total = size
        import os
        os.replace(part, dest)
        return total

    def _file_sizes(self):
        return {f["filePath"]: int(f["size"]) for acts in self._acts.values() for a in acts for f in a.get("file") or []}


class DemoPlayer(Player):
    """Tarayicisiz oynatici: sayac gercek zamanla ilerler."""
    max_slots = 8

    def __init__(self, slot_count: int = 4):
        self.slot_count = slot_count
        self.headless = True
        self.browser = None
        self._open: Dict[int, Dict[str, Any]] = {}

    async def open(self, slot, url, live):
        self._open[slot] = {"t0": time.time(), "live": live, "start": (hash(url) % 1800)}

    def is_alive(self, slot):
        return (slot in self._open, None if slot in self._open else 0)

    async def close(self, slot):
        self._open.pop(slot, None)

    async def shutdown(self):
        self._open.clear()

    async def state(self, slot):
        o = self._open.get(slot)
        if not o:
            return {}
        played = int(time.time() - o["t0"])
        return {"sessionSeconds": played, "unsavedSeconds": unsaved_of(played),
                "position": o["start"] + played, "duration": 7200, "playing": True, "button": "Duraklat"}
