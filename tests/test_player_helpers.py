from desktop.playwright_player import ALMS_BLOCK_S, to_seconds, unsaved_of


def test_sayac_cevirme():
    assert to_seconds("00:08") == 8
    assert to_seconds("01:54:48") == 6888
    assert to_seconds("12:05") == 725
    assert to_seconds("") is None and to_seconds(None) is None and to_seconds("abc") is None


def test_kaydedilmemis_sure_olcumlerle_uyumlu():
    # 17.12.2026 olcumleri: oynanan -> ALMS'nin saydigi = oynanan - kaydedilmemis
    for played, counted in ((25, 0), (213, 0), (368, 310), (526, 310), (665, 620)):
        assert played - unsaved_of(played) == counted
    assert ALMS_BLOCK_S == 310
    assert unsaved_of(-5) == 0
