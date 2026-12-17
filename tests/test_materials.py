"""Materyal listesi, klasor duzeni ve indirme yoneticisi (ag yok)."""
import asyncio
import os

from almscore.materials import build_materials, week_map
from desktop.downloader import DownloadManager, safe_name, target_path

COURSE = {"title": "Temel Bilgi Teknolojileri", "classId": "C1", "courseId": "K1"}
MENU = {"termWeeks": [
    {"termWeekId": "0", "week": 0, "termType": "0", "notWeekly": False},
    {"termWeekId": "W1", "week": 1, "termType": "Hafta", "notWeekly": False, "weekLabel": "1 - 25.09.2026/04.10.2026"},
    {"termWeekId": "W7", "week": 7, "termType": "Hafta", "notWeekly": False},
    {"termWeekId": "GEN", "week": None, "notWeekly": True, "notWeeklyName": "Ders Kaynakları"},
]}


def act(name, week, files, atype="Document"):
    return {"activityType": atype, "name": name, "termWeekIds": [week],
            "file": [{"fileId": f"F-{n}", "fileName": n, "extension": "." + n.rsplit(".", 1)[-1], "size": str(s),
                      "filePath": f"https://api/x/{n}/download"} for n, s in files]}


def test_hafta_adlari():
    w = week_map(MENU)
    assert w["W1"]["name"] == "1. Hafta" and w["W7"]["name"] == "7. Hafta"
    assert w["GEN"]["name"] == "Ders Kaynakları" and w["0"]["name"] == "Genel"


def test_materyal_listesi_hafta_sirali_ve_odev_ayri():
    acts = [act("7. Hafta Ders Notu", "W7", [("Ders_Calismasi_1.docx", 20759)]),
            act("1. Hafta", "W1", [("giris.pdf", 1000)]),
            act("Video", "W1", [], atype="Video"),
            act("Ödev", "W7", [("odevim.pdf", 500)], atype="Assignment")]
    items = build_materials(COURSE, acts, week_map(MENU))
    assert [i["fileName"] for i in items] == ["giris.pdf", "Ders_Calismasi_1.docx"]
    assert items[1]["weekName"] == "7. Hafta" and items[1]["size"] == 20759
    assert len(build_materials(COURSE, acts, week_map(MENU), include_assignments=True)) == 3


def test_windows_dosya_adi():
    assert safe_name('Ders: "Notlar" <1>/2?.pdf') == "Ders_ _Notlar_ _1__2_.pdf"
    assert safe_name("CON.txt") == "_CON.txt"
    assert safe_name("  nokta.  ") == "nokta"
    assert safe_name("") == "adsiz"
    long = safe_name("a" * 300 + ".pdf")
    assert len(long) == 120 and long.endswith(".pdf")


def test_klasor_duzeni(tmp_path):
    it = {"courseTitle": "Türk Dili - Temel Mantık Bilgisi - I", "weekName": "3. Hafta", "fileName": "notlar.pdf", "key": "k"}
    assert target_path(str(tmp_path), it, True) == os.path.join(str(tmp_path), "Türk Dili - Temel Mantık Bilgisi - I", "3. Hafta", "notlar.pdf")
    assert target_path(str(tmp_path), it, False) == os.path.join(str(tmp_path), "Türk Dili - Temel Mantık Bilgisi - I", "notlar.pdf")


class FakeDl:
    def __init__(self, fail=()):
        self.calls, self.fail = [], set(fail)

    async def download_file(self, file_path, dest, on_progress=None):
        self.calls.append(file_path)
        if file_path in self.fail:
            raise RuntimeError("403")
        data = b"x" * 100
        with open(dest, "wb") as f:
            f.write(data)
        if on_progress:
            on_progress(len(data), len(data))
        return len(data)


def _item(name, size=100, week="1. Hafta"):
    return {"key": "K-" + name, "courseTitle": "Ders A", "weekName": week, "fileName": name, "size": size,
            "filePath": "u/" + name}


async def _run(mgr, n):
    for _ in range(200):
        await asyncio.sleep(0.01)
        if sum(1 for j in mgr.jobs.values() if j["status"] in ("done", "skipped", "error")) >= n:
            break
    await mgr.stop()


def test_indirme_atlama_cakisma_hata(tmp_path):
    async def main():
        dl = FakeDl(fail={"u/bozuk.pdf"})
        mgr = DownloadManager(dl, lambda: {"downloadDir": str(tmp_path), "splitWeeks": True})
        # ayni boyutta zaten var -> atlanir; ayni adda farkli boyut -> (2)
        d = tmp_path / "Ders A" / "1. Hafta"
        d.mkdir(parents=True)
        (d / "var.pdf").write_bytes(b"x" * 100)
        (d / "farkli.pdf").write_bytes(b"y" * 5)
        mgr.enqueue([_item("yeni.pdf"), _item("var.pdf"), _item("farkli.pdf"), _item("bozuk.pdf")])
        assert mgr.enqueue([_item("yeni.pdf")]) == 0  # kuyruktayken tekrar eklenmez
        await _run(mgr, 4)
        st = {j["fileName"]: j for j in mgr.public()["jobs"]}
        assert st["yeni.pdf"]["status"] == "done" and (d / "yeni.pdf").stat().st_size == 100
        assert st["var.pdf"]["status"] == "skipped" and "u/var.pdf" not in dl.calls
        assert st["farkli.pdf"]["status"] == "done" and (d / "farkli (2).pdf").exists()
        assert (d / "farkli.pdf").read_bytes() == b"y" * 5  # eski dosyaya dokunulmaz
        assert st["bozuk.pdf"]["status"] == "error" and "403" in st["bozuk.pdf"]["error"]
        assert not any(p.name.endswith(".part") for p in d.iterdir())
    asyncio.run(main())


def test_haftalara_ayirmadan(tmp_path):
    async def main():
        mgr = DownloadManager(FakeDl(), lambda: {"downloadDir": str(tmp_path), "splitWeeks": False})
        mgr.enqueue([_item("a.pdf")])
        await _run(mgr, 1)
        assert (tmp_path / "Ders A" / "a.pdf").exists()
    asyncio.run(main())
