from desktop.single_instance import already_running


def test_ikinci_kopya_kilidi_alamaz(tmp_path):
    first = already_running(str(tmp_path))
    assert first is not None
    assert already_running(str(tmp_path)) is None
    first.release()
    again = already_running(str(tmp_path))
    assert again is not None
    again.release()
