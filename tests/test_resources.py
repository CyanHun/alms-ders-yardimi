from desktop.resources import suggest_slots


def test_bu_bilgisayar_gibi_ram_sikisik():
    # 17.12.2026 olcumu: i5-12450H (8 cekirdek), bos RAM ~700 MB
    r = suggest_slots(available_mb=700, cores=8)
    assert r["suggested"] == 1 and r["tight"] and "RAM" in r["reason"]


def test_ram_rahat_islemci_sinirli():
    r = suggest_slots(available_mb=32000, cores=4)
    assert r["byCpu"] == 4 and r["suggested"] == 4 and not r["tight"]


def test_ust_sinir_8():
    assert suggest_slots(available_mb=64000, cores=32)["suggested"] == 8


def test_orta_seviye_dizustu():
    # 16 GB, ~6 GB bos, 6 cekirdek
    r = suggest_slots(available_mb=6000, cores=6)
    assert r["byRam"] == 6 and r["byCpu"] == 7 and r["suggested"] == 6


def test_en_az_1():
    assert suggest_slots(available_mb=100, cores=1)["suggested"] == 1
