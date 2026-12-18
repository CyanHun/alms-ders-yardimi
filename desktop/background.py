"""Optional Windows login startup and desktop background services."""
import asyncio
import logging
import os
import sys
from pathlib import Path
from queue import SimpleQueue

from .resources import measure, PER_LESSON_MB, HEADROOM_MB

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "CyanDersYardimcisi"
log = logging.getLogger("almscore.app")


def startup(enabled=None, executable=None):
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    import winreg
    command = f'"{executable or sys.executable}" --startup'
    mode = winreg.KEY_READ if enabled is None else winreg.KEY_SET_VALUE
    try:
        open_key = winreg.CreateKeyEx if enabled else winreg.OpenKey
        with open_key(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, mode) as key:
            if enabled is None:
                return winreg.QueryValueEx(key, NAME)[0] == command
            if enabled:
                winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command)
            else:
                winreg.DeleteValue(key, NAME)
    except FileNotFoundError:
        if enabled:
            raise
        return False
    return enabled


def signal_path(folder):
    return Path(folder) / "show-window.request"


class Monitor:
    def __init__(self, server):
        self.server = server
        self.messages = SimpleQueue()
        self.previous = {}
        self.account = None
        self.version = None
        self.connected = None
        self.low = self.high = 0

    def changes(self, connected):
        engine = self.server.engine
        account = engine.client.username
        current = {l["activityId"]: bool(l["isCompleted"]) for l in engine.cached_lessons}
        messages = []
        if account and account == self.account:
            done = sum(flag and self.previous.get(key) is False for key, flag in current.items())
            if done:
                messages.append(f"{done} ders tamamlandı.")
        self.account, self.previous = account, current
        if self.connected and not connected:
            messages.append("Ağ bağlantısı kesildi. İnternet bağlantını kontrol et.")
        self.connected = connected
        state = self.server.updater.state
        version = state.get("latest")
        if version and version != self.version and state["status"] in ("available", "downloading", "ready", "installing"):
            messages.append(f"Cyan {version} güncellemesi hazır.")
            self.version = version
        return messages

    async def balance(self, available):
        eng = self.server.engine
        maximum = len(eng.slot_ids)
        if not self.server.smart_ram:
            eng.ram_limit = None
            self.low = self.high = 0
            return
        active = [s for s in eng.slot_ids if eng.slots[s]["active"]]
        limit = min(maximum, eng.ram_limit or maximum)
        spare = max(0, (available - HEADROOM_MB) // PER_LESSON_MB)
        target = max(1, min(maximum, len(active) + spare))
        self.low = self.low + 1 if available < HEADROOM_MB + 150 else 0
        self.high = self.high + 1 if target > limit else 0
        reduce_now = self.low >= 3 and len(active) > 1
        if reduce_now:
            target = len(active) - 1
            self.low = 0
        if self.high >= 6:
            limit += 1
            self.high = 0
        eng.ram_limit = min(target, limit)
        if reduce_now and not eng.switching and not self.server.draining:
            # Never interrupt a live class or an uncommitted playback block.
            details = await self.server._slot_details()
            for slot in reversed(active):
                st = eng.slots.get(slot, {})
                seconds = (details.get(slot, {}).get("player") or {}).get("unsavedSeconds")
                if st.get("active") and not st.get("isLive") and seconds is not None and seconds < 10:
                    log.info("RAM sınırı nedeniyle tekrar duraklatılıyor: %s", slot)
                    await eng.close_slot(slot)
                    break

    async def run(self):
        while True:
            try:
                release_idle = getattr(self.server.engine.player, "release_idle", None)
                if release_idle:
                    await release_idle(asyncio.get_running_loop().time())
                if self.server.smart_ram:
                    await self.balance(measure()["availableMb"])
                if self.server.notifications:
                    import psutil
                    stats = await asyncio.to_thread(psutil.net_if_stats)
                    connected = any(v.isup and "loopback" not in k.lower() for k, v in stats.items())
                    for message in self.changes(connected):
                        self.messages.put(message)
                else:
                    self.previous = {}
                    self.connected = None
            except Exception:
                log.exception("Arka plan denetimi başarısız")
            await asyncio.sleep(5)
