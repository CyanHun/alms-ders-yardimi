"""Windows notification area controls on the existing WinForms UI thread."""
import logging
import sys
import time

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
        self.signal = None
        self.start_hidden = False
        self.notice_until = 0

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
            self.icon.MouseClick += self.icon_click
            self.icon.Visible = True
            form.FormClosing += self.closing
            form.FormClosed += self.dispose
            from System.Windows.Forms import Timer
            self.timer = Timer()
            self.timer.Interval = 750
            self.timer.Tick += self.poll
            self.timer.Start()
            if self.start_hidden:
                self.hide(form)
        except Exception:
            log.exception("Tepsi menüsü oluşturulamadı")

    def poll(self, *_):
        try:
            if self.signal and self.signal.exists():
                self.signal.unlink(missing_ok=True)
                self.restore()
            now = time.monotonic()
            if self.notice_until > now:
                return
            if self.notice_until:
                self.notice_until = 0
            monitor = getattr(self.server, "monitor", None)
            if monitor and not monitor.messages.empty():
                message = monitor.messages.get_nowait()
                if self.server.notifications:
                    self.icon.BalloonTipTitle = "Cyan Ders Yardımcısı"
                    self.icon.BalloonTipText = message
                    self.icon.Visible = True
                    self.icon.ShowBalloonTip(5000)
                    self.notice_until = now + 8
        except Exception:
            log.exception("Tepsi denetimi başarısız")

    def set_idle(self, paused):
        browser = getattr(self.window.native, "browser", None)
        view = getattr(browser, "webview", None)
        if view is not None and hasattr(view, "ExecuteScriptAsync"):
            try:
                value = "true" if paused else "false"
                view.ExecuteScriptAsync(f"window.setTrayIdle?.({value})")
            except Exception:
                log.debug("WebView henüz hazır değil")

    def memory_mode(self, low):
        try:
            core = self.window.native.browser.webview.CoreWebView2
            prop = core.GetType().GetProperty("MemoryUsageTargetLevel")
            if prop:
                from System import Enum
                prop.SetValue(core, Enum.Parse(prop.PropertyType, "Low" if low else "Normal"))
        except Exception:
            log.debug("WebView2 bellek hedefi desteklenmiyor", exc_info=True)

    def hide(self, form):
        self.icon.Visible = True
        self.set_idle(True)
        form.Hide()
        self.memory_mode(True)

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
            self.hide(form)
            event.Cancel = True
        except Exception:
            log.exception("Tepsiye küçültme başarısız")

    def icon_click(self, sender, event):
        from System.Windows.Forms import MouseButtons
        if event.Button == MouseButtons.Left:
            self.restore()

    def restore(self, *_):
        from System.Windows.Forms import FormWindowState
        form = self.window.native
        self.memory_mode(False)
        form.Show()
        if form.WindowState == FormWindowState.Minimized:
            form.WindowState = FormWindowState.Normal
        form.Activate()
        self.set_idle(False)

    def exit(self, *_):
        self.exiting = True
        self.window.native.Close()

    def quit_for_update(self):
        self.exiting = True
        self.window.destroy()

    def dispose(self, *_):
        self.timer.Stop()
        self.timer.Dispose()
        self.icon.Visible = False
        self.icon.Dispose()
        self.menu.Dispose()
