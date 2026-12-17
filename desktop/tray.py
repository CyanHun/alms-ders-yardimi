"""Windows notification area controls on the existing WinForms UI thread."""
import logging
import sys

log = logging.getLogger(__name__)


def course_rows(lessons):
    totals = {}
    for lesson in lessons:
        title = lesson.get("courseTitle") or "Diğer"
        done, count = totals.get(title, (0, 0))
        totals[title] = done + int(bool(lesson.get("isCompleted"))), count + 1
    return [f"{name.replace('&', '&&')}   %{round(100 * done / count)} ({done}/{count})"
            for name, (done, count) in totals.items()]


class Tray:
    def __init__(self, window, server):
        self.window = window
        self.server = server
        self.exiting = False
        self.icon = None

    def attach(self):
        if sys.platform != "win32" or self.icon is not None:
            return
        try:
            from System.Windows.Forms import MethodInvoker
            self.window.native.BeginInvoke(MethodInvoker(self.setup))
        except Exception:
            log.exception("Tepsi başlatılamadı")

    def setup(self):
        try:
            from System.Windows.Forms import NotifyIcon, ContextMenuStrip, ToolStripSeparator
            from System.Drawing import Icon, SystemIcons
            form = self.window.native
            self.menu = ContextMenuStrip()
            self.menu.Items.Add("Cyan’ı aç").Click += self.restore
            self.menu.Items.Add(ToolStripSeparator())
            self.summary = self.menu.Items.Add("Dersler")
            self.menu.Items.Add(ToolStripSeparator())
            self.menu.Items.Add("Çık").Click += self.exit
            self.menu.Opening += self.refresh
            self.icon = NotifyIcon()
            self.icon.Icon = Icon.ExtractAssociatedIcon(sys.executable) or SystemIcons.Application
            self.icon.Text = "Cyan Ders Yardımcısı"
            self.icon.ContextMenuStrip = self.menu
            self.icon.DoubleClick += self.restore
            form.FormClosing += self.closing
            form.FormClosed += self.dispose
        except Exception:
            log.exception("Tepsi menüsü oluşturulamadı")

    def refresh(self, *_):
        rows = course_rows(self.server.engine.cached_lessons)
        self.summary.Text = f"Ders tamamlama ({len(rows)})" if rows else "Henüz ders yok"
        self.summary.Enabled = bool(rows)
        items = self.summary.DropDownItems
        while items.Count:
            items[0].Dispose()
        for row in rows:
            items.Add(row)

    def closing(self, form, event):
        from System.Windows.Forms import CloseReason
        if (self.exiting or not self.server.close_to_tray or event.Cancel
                or event.CloseReason != CloseReason.UserClosing):
            return
        try:
            self.icon.Visible = True
            form.Hide()
            event.Cancel = True
        except Exception:
            log.exception("Tepsiye küçültme başarısız")

    def restore(self, *_):
        from System.Windows.Forms import FormWindowState
        form = self.window.native
        form.Show()
        if form.WindowState == FormWindowState.Minimized:
            form.WindowState = FormWindowState.Normal
        form.Activate()
        self.icon.Visible = False

    def exit(self, *_):
        self.exiting = True
        self.window.native.Close()

    def quit_for_update(self):
        self.exiting = True
        self.window.destroy()

    def dispose(self, *_):
        self.icon.Visible = False
        self.icon.Dispose()
        self.menu.Dispose()
