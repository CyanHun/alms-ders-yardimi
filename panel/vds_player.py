"""VDS oynaticisi: Xvfb sanal ekraninda 2x2 Chromium penceresi, xdotool ile yerlestirme ve oynatma."""
import asyncio
import json
import logging
import os
import socket
import struct
import subprocess
import zlib
from typing import Dict, Optional, Tuple

from almscore.engine import Player
from almscore.timeutil import stamp_tr

log = logging.getLogger("panel.player")

DISPLAY = ":99"
PROFILE_ROOT = "/data/profiles"
EXTENSION_DIR = "/app/ext/cookie-accept"

SLOT_GEOMETRY = {
    1: (0, 0, 960, 540, "Sol-Üst"),
    2: (960, 0, 960, 540, "Sağ-Üst"),
    3: (0, 540, 960, 540, "Sol-Alt"),
    4: (960, 540, 960, 540, "Sağ-Alt"),
}


def capture_screen(path: str, shot_dir: str, keep: int = 60) -> bool:
    """Sanal ekranin (x11vnc :5900) PNG goruntusunu alir; ek paket gerektirmez. Yarim cozunurluk."""
    try:
        sck = socket.create_connection(("127.0.0.1", 5900), timeout=15)

        def rx(n):
            b = b""
            while len(b) < n:
                c = sck.recv(n - len(b))
                if not c:
                    raise EOFError
                b += c
            return b
        rx(12); sck.sendall(b"RFB 003.008\n")
        n = rx(1)[0]; types = rx(n)
        if 1 not in types:
            return False
        sck.sendall(b"\x01")
        if struct.unpack(">I", rx(4))[0] != 0:
            return False
        sck.sendall(b"\x01")
        w, h = struct.unpack(">HH", rx(4)); rx(16); rx(struct.unpack(">I", rx(4))[0])
        sck.sendall(struct.pack(">B3xBBBBHHHBBB3x", 0, 32, 24, 0, 1, 255, 255, 255, 16, 8, 0))
        sck.sendall(struct.pack(">BxHI", 2, 1, 0))
        sck.sendall(struct.pack(">BBHHHH", 3, 0, 0, 0, w, h))
        fb = bytearray(w * h * 4)
        while rx(1)[0] != 0:
            pass
        rx(1); nr = struct.unpack(">H", rx(2))[0]
        for _ in range(nr):
            x, y, rw, rh, _enc = struct.unpack(">HHHHi", rx(12))
            data = rx(rw * rh * 4)
            for row in range(rh):
                o = ((y + row) * w + x) * 4
                fb[o:o + rw * 4] = data[row * rw * 4:(row + 1) * rw * 4]
        sck.close()
        raw = bytearray()
        for yy in range(0, h, 2):
            raw.append(0)
            for xx in range(0, w, 2):
                o = (yy * w + xx) * 4
                raw += bytes((fb[o + 2], fb[o + 1], fb[o]))

        def chunk(t, d):
            return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w // 2, h // 2, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))
        with open(path, "wb") as f:
            f.write(png)
        shots = sorted(x for x in os.listdir(shot_dir) if x.endswith(".png"))
        for old in shots[:-keep]:
            try:
                os.remove(os.path.join(shot_dir, old))
            except Exception:
                pass
        return True
    except Exception as e:
        log.warning(f"Ekran goruntusu alinamadi: {e}")
        return False


class XvfbChromiumPlayer(Player):
    slot_count = 4
    max_slots = 4  # 1920x1080 ekranda 2x2

    def __init__(self, shot_dir: str):
        self.shot_dir = shot_dir
        self.procs: Dict[int, subprocess.Popen] = {}

    def slot_label(self, slot: int) -> str:
        return SLOT_GEOMETRY[slot][4]

    def _env(self):
        env = os.environ.copy()
        env["DISPLAY"] = DISPLAY
        return env

    def _kill(self, slot: int) -> None:
        proc = self.procs.pop(slot, None)
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        profile_dir = f"{PROFILE_ROOT}/slot_{slot}"
        subprocess.run(["pkill", "-9", "-f", profile_dir], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for lock_name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
            lp = os.path.join(profile_dir, lock_name)
            if os.path.lexists(lp):
                try:
                    os.unlink(lp)
                except Exception:
                    pass

    async def open(self, slot: int, url: str, live: bool) -> None:
        self._kill(slot)
        x, y, w, h, _label = SLOT_GEOMETRY[slot]
        profile_dir = f"{PROFILE_ROOT}/slot_{slot}"
        os.makedirs(profile_dir, exist_ok=True)
        # Chromium'un 'Crashed' balonunu onlemek icin Preferences temizligi
        pref_file = os.path.join(profile_dir, "Default", "Preferences")
        if os.path.exists(pref_file):
            try:
                with open(pref_file, "r", encoding="utf-8") as f:
                    pjs = json.load(f)
                if "profile" in pjs:
                    pjs["profile"]["exit_type"] = "Normal"
                    pjs["profile"]["exited_cleanly"] = True
                with open(pref_file, "w", encoding="utf-8") as f:
                    json.dump(pjs, f)
            except Exception:
                pass
        cmd = [
            "/usr/bin/chromium",
            "--no-sandbox",
            "--test-type",
            f"--disable-extensions-except={EXTENSION_DIR}",
            f"--load-extension={EXTENSION_DIR}",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-infobars",
            "--disable-session-crashed-bubble",
            "--disable-features=Translate,InfiniteSessionRestore",
            "--autoplay-policy=no-user-gesture-required",
            f"--user-data-dir={profile_dir}",
            f"--window-position={x},{y}",
            f"--window-size={w},{h}",
            f"--app={url}",
        ]
        proc = subprocess.Popen(cmd, env=self._env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.procs[slot] = proc
        log.info(f"Bolme {slot}: Chromium baslatildi (pid {proc.pid})")
        asyncio.create_task(self._place_and_play(slot, proc, x, y, w, h))
        if live:
            asyncio.create_task(self._live_screenshots(slot))

    def is_alive(self, slot: int) -> Tuple[bool, Optional[int]]:
        proc = self.procs.get(slot)
        if not proc:
            return False, None
        code = proc.poll()
        return code is None, code

    async def close(self, slot: int) -> None:
        self._kill(slot)

    async def _place_and_play(self, slot: int, proc: subprocess.Popen, x: int, y: int, w: int, h: int) -> None:
        """Pencereyi tam yerine oturtur, sonra Perculus'un ortadaki Oynat simgesine bir kez tiklar."""
        await asyncio.sleep(4.0)
        if self.procs.get(slot) is not proc or proc.poll() is not None:
            return
        env = self._env()
        try:
            out = subprocess.check_output(["xdotool", "search", "--pid", str(proc.pid)], env=env,
                                          stderr=subprocess.DEVNULL).decode().strip().splitlines()
            log.debug(f"Bolme {slot}: {len(out)} pencere bulundu, yerine oturtuluyor")
            for wid in out:
                subprocess.run(["xdotool", "windowmove", wid, str(x), str(y), "windowsize", wid, str(w), str(h)],
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            log.warning(f"Bolme {slot}: pencere bulunamadi/yerlestirilemedi: {e}")
        await asyncio.sleep(5.0)
        if self.procs.get(slot) is not proc:
            return
        cx, cy = x + w // 2, y + h // 2
        subprocess.run(["xdotool", "mousemove", str(cx), str(cy), "click", "1"], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log.debug(f"Bolme {slot}: oynat tiklamasi yapildi ({cx},{cy})")

    async def _live_screenshots(self, slot: int) -> None:
        """Canli ders acilinca ekrani 20 sn, 1 dk ve 3 dk sonra kaydet (sorun olursa bakmak icin)."""
        for delay in (20, 40, 120):
            await asyncio.sleep(delay)
            path = os.path.join(self.shot_dir, f"{stamp_tr()}_canli_bolme{slot}.png")
            ok = await asyncio.get_running_loop().run_in_executor(None, capture_screen, path, self.shot_dir)
            if ok:
                log.info(f"Bolme {slot}: canli ders ekran goruntusu kaydedildi: {os.path.basename(path)}")
