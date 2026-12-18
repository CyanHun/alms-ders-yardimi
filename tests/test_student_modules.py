import asyncio
import io
import time
import zipfile
from pathlib import Path

import pytest

from desktop.modules import paket, trust, get
from test_app_server import _with_server


IDS = ("cyan-takvim", "notmatik", "kyk-yemek", "gsb-pulse", "cyan-pdf", "cyan-burs", "cyan-sinav")


def prepare(folder):
    for mid in IDS:
        src = Path(__file__).parents[1] / "moduller" / mid
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as z:
            for f in src.rglob("*"):
                if f.is_file() and "__pycache__" not in f.parts:
                    z.write(f, f.relative_to(src).as_posix())
        data = stream.getvalue()
        meta, prefix, _ = paket.inspect_zip(data, set())
        assert meta["id"] == mid
        dest = folder / "extensions" / mid
        dest.parent.mkdir(exist_ok=True)
        paket.extract(data, prefix, str(dest))
        trust.grant(dest)


def test_student_modules(tmp_path, monkeypatch):
    prepare(tmp_path)

    async def check(srv, base, http):
        srv.engine.client.username = "demo-student"
        headers = {"X-App-Token": srv.token}

        async def call(route, body=None):
            async with http.request("GET" if body is None else "POST", base + "/api/m/" + route,
                                    json=body, headers=headers) as response:
                assert response.status == 200, await response.text()
                return await response.json()

        for mid in IDS:
            assert get(mid).loaded, get(mid).error

        mark = dict(title="Ders", mid=50, weight=40, target=60, minimum=50, credit=3)
        await call("notmatik/save", mark)
        res = await call("notmatik/list")
        assert res["rows"][0]["needed"] == 67 and res["average"] is None
        mark.update(id=res["rows"][0]["id"], final=75)
        await call("notmatik/save", mark)
        assert (await call("notmatik/list"))["average"] == 65
        await call("notmatik/save", dict(mark, id="", final=100, credit=1))
        assert (await call("notmatik/list"))["average"] == 68.75
        await call("notmatik/save", dict(id=mark["id"], delete=True))
        assert len((await call("notmatik/list"))["rows"]) == 1
        srv.engine.client.username = "second-student"
        assert not (await call("notmatik/list"))["rows"]
        srv.engine.client.username = "demo-student"

        await call("cyan-takvim/save", dict(kind="Sınav", title="Quiz", date="2027-01-10T09:00"))
        events = (await call("cyan-takvim/list"))["events"]
        exam = next(e for e in events if e["title"] == "Quiz")
        assert time.gmtime(exam["at"]).tm_hour == 6
        await call("cyan-takvim/save", dict(id=exam["id"], delete=True))
        assert all(e["id"] != exam["id"] for e in (await call("cyan-takvim/list"))["events"])

        assert len((await call("kyk-yemek/cities"))["cities"]) == 81
        import sys
        exam = dict(name="Final", date="2030-01-15", time="14:00", hall="A",
                    tasks=[dict(text="Konu tekrarı", done=False)])
        saved = (await call("cyan-sinav/save", dict(exam=exam)))["rows"][0]
        saved["tasks"][0]["done"] = True
        await call("cyan-sinav/save", dict(exam=saved))
        assert (await call("cyan-sinav/list"))["rows"][0]["tasks"][0]["done"]
        assert not (await call("cyan-sinav/save", dict(action="delete", id=saved["id"])))["rows"]
        burs = dict(name="Deneme", deadline="2030-01-15", monthly_amount=500,
                    documents=[dict(name="Belge")])
        row = (await call("cyan-burs/save", burs))["rows"][0]
        assert row["monthly_amount"] == 500 and not row["documents"][0]["done"]
        row["status"] = "Başvuruldu"
        await call("cyan-burs/save", row)
        assert (await call("cyan-burs/list"))["rows"][0]["status"] == row["status"]
        assert not (await call("cyan-burs/save", dict(action="delete", id=row["id"])))["rows"]

        from pypdf import PdfReader, PdfWriter
        from PIL import Image
        pdf = sys.modules[get("cyan-pdf").package]

        def read(raw):
            return [page.mediabox.width for page in PdfReader(io.BytesIO(raw)).pages]

        inputs = []
        for width in (210, 320):
            writer = PdfWriter()
            writer.add_blank_page(width=width, height=600)
            stream = io.BytesIO()
            writer.write(stream)
            inputs.append(stream.getvalue())
        combined = pdf.convert("merge", inputs, "")
        assert read(combined) == [210, 320]
        assert read(pdf.convert("split", [combined], "2,1")) == [320, 210]
        assert read(pdf.convert("compress", [combined], "")) == [210, 320]
        for invalid in ("0", "3", "2-1", "", "1,abc"):
            with pytest.raises(ValueError):
                pdf.convert("split", [combined], invalid)
        pics = []
        for fmt in ("PNG", "JPEG"):
            stream = io.BytesIO()
            Image.new("RGB", (80, 60), "white").save(stream, fmt)
            pics.append(stream.getvalue())
        assert len(read(pdf.convert("images", pics, ""))) == 2

        module = sys.modules[get("kyk-yemek").package]
        preset = dict(city="Nevşehir", dorm="Ürgüp Başhisar Öğrenci Yurdu (Erkek)")
        assert not (await call("kyk-yemek/select", preset))["days"]
        day = "2026-12-18"
        saved = await call("kyk-yemek/local/save", dict(**preset, date=day, morning="Süt"))
        assert saved["days"][day]["morning"] == ["Süt"]
        assert not (await call("kyk-yemek/select", dict(city="Nevşehir")))["days"]
        assert day in (await call("kyk-yemek/select", preset))["days"]
        await call("kyk-yemek/local/delete", dict(**preset, date=day))
        assert not (await call("kyk-yemek/select", preset))["days"]
        radar = sys.modules[get("gsb-pulse").package+".radar"]
        weak = dict(ssid="GSBWIFI", bssid="aa", signal=32, score=30)
        best = dict(ssid="GSBWIFI", bssid="bb", signal=81, score=79)
        data = dict(aps=[weak,best,dict(best, ssid="FakeGSBWIFI", score=99)], current_bssid="aa")
        assert radar.automatic(data) == best
        weak["signal"] = 60
        assert radar.automatic(data) is None
        assert not radar.valid(tmp_path/"missing.exe")
        assert module.source("İzmir") == "https://kykyemek.org/izmir/"
        with pytest.raises(ValueError):
            module.source("../bad")

        async def fixture(city):
            return module.parse_menu('<div data-date="2026-12-17"><div class="day__meal">Kahvaltı<ul><li>Süt</li></ul></div></div>')
        monkeypatch.setattr(module, "download", fixture)
        menu = await call("kyk-yemek/menu", {"city": "Ankara"})
        assert menu["days"] == {"2026-12-17": {"morning": ["Süt"]}}
        assert (await call("kyk-yemek/cities"))["selected"] == "Ankara"

    asyncio.run(_with_server(tmp_path, check))
