import sys
from types import SimpleNamespace

import pytest

from desktop.tray import Tray, course_rows


def test_course_rows():
    assert course_rows([]) == []
    lessons = [dict(courseTitle="A&B", isCompleted=x) for x in (True, False, True)]
    assert course_rows(lessons) == ["A&&B   %67 (2/3)"]


@pytest.mark.skipif(sys.platform != "win32", reason="WinForms")
def test_native_tray(tmp_path):
    import clr
    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    from System.Windows.Forms import Form, MouseButtons

    def create(enabled):
        form = Form()
        form.ShowInTaskbar = False
        server = SimpleNamespace(close_to_tray=enabled, engine=SimpleNamespace(
            cached_lessons=[dict(courseTitle="Test", isCompleted=True)]))
        tray = Tray(SimpleNamespace(native=form, destroy=form.Close), server)
        form.Show()
        tray.setup()
        assert tray.icon is not None and tray.icon.Visible
        return form, tray

    form, tray = create(False)
    form.Close()
    assert form.IsDisposed
    form, tray = create(True)
    form.Close()
    assert not form.Visible and tray.icon.Visible
    tray.refresh()
    tray.refresh()
    assert tray.summary.DropDownItems[0].Text == "Test   %100 (1/1)"
    tray.signal = tmp_path / "show-window.request"
    tray.signal.touch()
    tray.poll()
    assert form.Visible and not tray.signal.exists()
    form.Close()
    tray.menu.Items[0].PerformClick()
    assert form.Visible and tray.icon.Visible
    tray.notice_until = 1
    tray.poll()
    assert tray.icon.Visible
    form.Close()
    tray.icon_click(None, SimpleNamespace(Button=MouseButtons.Right))
    assert not form.Visible
    tray.icon_click(None, SimpleNamespace(Button=MouseButtons.Left))
    assert form.Visible and tray.icon.Visible
    form.Close()
    tray.menu.Items[4].PerformClick()
    assert form.IsDisposed
    form, tray = create(True)
    form.Close()
    tray.quit_for_update()
    assert form.IsDisposed
