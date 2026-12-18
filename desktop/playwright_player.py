"""Masaustu oynaticisi: Playwright ile bilgisayardaki Edge (ya da Chrome).

- Tek tarayici sureci, her bolme ayri bir baglam (BrowserContext): ayri cerezler, daha az RAM.
- Varsayilan gizli (headless); gizli izlemenin ALMS'de sayildigi dogrulandi.
- Playwright'in kendi Chromium'u kullanilmaz: H.264 calamadigi icin Perculus kayitlari oynamayabilir.
- Oynatma: Perculus kaydi kendiliginden baslar; oynat butonu "Oynat" diyorsa basilir, "Duraklat" diyorsa dokunulmaz.
- Izleme verisi (ag olcumu): Perculus oynarken 30 sn'de bir, duraklatinca hemen
  POST /iapi/log/replay-watch {"segments":[{"from":0,"to":213}],"recording_duration":...,"replay_speed":1} gonderir.
  ALMS izlemeyi her oturumda 310 sn'lik TAM bloklarla sayiyor (5 olcumle dogrulandi, bkz. docs/perculus-sayim.md):
  yarim kalan son blok kaybolur. Bu yuzden bolmeleri gereksiz kapatmamak onemli; unsaved_seconds() kaybolacak
  sureyi verir. Kapatirken once duraklatilir (son veri gider), kisa beklenir.
"""
import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

from almscore.engine import Player
from .live_join import PROBE, confirm_join, deny_devices

log = logging.getLogger("almscore.player")

PLAY_BUTTON = "button[class*='_play']"
# ALMS'nin sayim birimi: bir oturumda bu kadar saniyelik tam bloklar sayilir
ALMS_BLOCK_S = 310

TIME_RE = re.compile(r"^\d{1,2}:\d{2}(:\d{2})?$")
STATE_JS = r"""() => {
  const out = []; const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) { const t = w.currentNode.textContent.trim(); if (/^\d{1,2}:\d{2}(:\d{2})?$/.test(t)) out.push(t); }
  const b = document.querySelector("button[class*='_play']");
  return {times: out.slice(0, 2), button: b ? b.getAttribute('aria-label') : null};
}"""


def unsaved_of(session_s: float, block_s: int = ALMS_BLOCK_S) -> int:
    """Bu oturumda oynanan sureden ALMS'nin henuz saymadigi (yarim blok) kisim."""
    return int(max(0.0, session_s) % block_s)


def to_seconds(t: Optional[str]) -> Optional[int]:
    if not t or not TIME_RE.match(t):
        return None
    parts = [int(x) for x in t.split(":")]
    s = 0
    for p in parts:
        s = s * 60 + p
    return s


@dataclass
class _Slot:
    context: Any
    page: Any
    live: bool
    crashed: bool = False
    first_pos: Optional[int] = None   # oturumda ilk gorulen sayac (sn)
    last_pos: Optional[int] = None
    tasks: list = field(default_factory=list)


class PlaywrightPlayer(Player):
    max_slots = 8

    def __init__(self, slot_count: int = 1, headless: bool = True, channels=("msedge", "chrome"),
                 flush_wait_s: float = 5.0, viewport=(960, 540)):
        self.slot_count = slot_count
        self.headless = headless
        self.channels = channels
        self.flush_wait_s = flush_wait_s
        self.viewport = {"width": viewport[0], "height": viewport[1]}
        self._pw = None
        self.browser = None
        self.launched_headless: Optional[bool] = None   # calisan tarayicinin acildigi mod
        self.channel: Optional[str] = None
        self.slots: Dict[int, _Slot] = {}
        self._closing: set = set()
        self._lifecycle = asyncio.Lock()
        self._idle_since = None

    async def start(self) -> None:
        if self.browser and self.browser.is_connected():
            if not self.window_mode_stale() or self.slots:
                return
            await self.shutdown()
        from playwright.async_api import async_playwright
        if self._pw is None:
            self._pw = await async_playwright().start()
        last_err = None
        for ch in self.channels:
            try:
                self.browser = await self._pw.chromium.launch(
                    channel=ch, headless=self.headless,
                    args=["--autoplay-policy=no-user-gesture-required", "--mute-audio",
                          "--disable-features=Translate", "--no-first-run"])
                self.channel = ch
                self.launched_headless = self.headless
                log.info(f"Tarayici acildi: {ch} ({'gizli' if self.headless else 'gorunur'})")
                return
            except Exception as e:
                last_err = e
                log.warning(f"{ch} acilamadi: {str(e).splitlines()[0]}")
        raise RuntimeError(f"Edge ya da Chrome bulunamadı: {last_err}")

    async def open(self, slot: int, url: str, live: bool) -> None:
        async with self._lifecycle:
            self._idle_since = None
            st = await self._open(slot, live)
        try:
            if live:
                cdp = await st.context.new_cdp_session(st.page)
                target = await cdp.send("Target.getTargetInfo")
                await deny_devices(cdp.send, target["targetInfo"]["browserContextId"])
                await cdp.detach()
            await st.page.goto(url, wait_until="domcontentloaded", timeout=60000)
            if live:
                async def probe(click):
                    if st.page.is_closed() or self.slots.get(slot) is not st:
                        raise RuntimeError("Canli pencere kapandi")
                    for frame in st.page.frames:
                        try:
                            status = await frame.evaluate(PROBE, click)
                        except Exception:
                            continue  # navigation can replace a frame
                        if status != "waiting":
                            return status
                    return "waiting"
                await confirm_join(probe)
                log.info(f"Bolme {slot}: canli oda dogrulandi, kamera ve mikrofon engelli")
            elif self.slots.get(slot) is st:
                st.tasks.append(asyncio.create_task(self._prepare(slot, st)))
        except BaseException:
            if self.slots.get(slot) is st:
                await self.close(slot)
            raise

    async def release_idle(self, now):
        if self.slots or self._closing or not self.browser or self._lifecycle.locked():
            self._idle_since = None
            return
        if self._idle_since is None:
            self._idle_since = now
        elif now - self._idle_since >= 60:
            async with self._lifecycle:
                if not self.slots and not self._closing:
                    await self.shutdown()
                    self._idle_since = None

    async def _open(self, slot, live):
        await self.start()
        await self.close(slot)
        context = await self.browser.new_context(viewport=self.viewport, permissions=[])
        page = await context.new_page()
        st = _Slot(context=context, page=page, live=live)
        page.on("crash", lambda _p: self._mark_crash(slot, st))
        self.slots[slot] = st
        return st

    def window_mode_stale(self) -> bool:
        """Calisan tarayici, simdiki 'pencereleri goster' ayarindan farkli bir modda acilmis mi?"""
        return bool(self.browser and self.launched_headless is not None and self.launched_headless != self.headless)

    def is_alive(self, slot: int) -> Tuple[bool, Optional[int]]:
        st = self.slots.get(slot)
        if not st:
            return False, None
        if st.crashed or st.page.is_closed() or not (self.browser and self.browser.is_connected()):
            return False, 1
        return True, None

    async def close(self, slot: int) -> None:
        """Bolmeyi hemen bosaltir; duraklatma + son verinin gonderilmesi + kapatma arka planda."""
        st = self.slots.pop(slot, None)
        if not st:
            return
        for t in st.tasks:
            t.cancel()
        task = asyncio.create_task(self._graceful_close(slot, st))
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)

    async def shutdown(self) -> None:
        for s in list(self.slots):
            await self.close(s)
        if self._closing:
            log.info(f"{len(self._closing)} bolme kapaniyor, son izleme verisi bekleniyor "
                     f"({int(self.flush_wait_s)} sn)...")
            await asyncio.gather(*list(self._closing), return_exceptions=True)
        if self.browser:
            await self.browser.close()
            self.browser = None
        if self._pw:
            await self._pw.stop()
            self._pw = None

    async def state(self, slot: int) -> Dict[str, Any]:
        """Oynaticinin sayaci: {'position': sn, 'duration': sn, 'playing': bool}."""
        st = self.slots.get(slot)
        if not st or st.page.is_closed():
            return {}
        try:
            js = await st.page.evaluate(STATE_JS)
        except Exception:
            return {}
        times = js.get("times") or []
        pos = to_seconds(times[0]) if times else None
        if pos is not None:
            if st.first_pos is None:
                st.first_pos = pos
            st.last_pos = pos
        session = (st.last_pos - st.first_pos) if (st.first_pos is not None and st.last_pos is not None) else 0
        return {
            "sessionSeconds": session,
            "unsavedSeconds": unsaved_of(session),
            "position": pos,
            "duration": to_seconds(times[1]) if len(times) > 1 else None,
            "playing": (js.get("button") or "").lower().startswith("duraklat"),
            "button": js.get("button"),
        }

    def _mark_crash(self, slot: int, st: _Slot) -> None:
        st.crashed = True
        log.warning(f"Bolme {slot}: sayfa coktu")

    async def _prepare(self, slot: int, st: _Slot) -> None:
        """Cerez bildirimini kabul et, kayit oynamiyorsa oynat. 60 sn boyunca dener."""
        page = st.page
        cookie_done = False
        for _ in range(12):
            await asyncio.sleep(5)
            if page.is_closed():
                return
            if not cookie_done:
                try:
                    btn = page.get_by_role("button", name="Kabul ediyorum")
                    if await btn.count():
                        await btn.first.click(timeout=3000)
                        cookie_done = True
                        log.debug(f"Bolme {slot}: cerez bildirimi kabul edildi")
                except Exception:
                    pass
            try:
                play = page.locator(PLAY_BUTTON).first
                if not await play.count():
                    continue
                label = (await play.get_attribute("aria-label", timeout=3000) or "").lower()
                if label.startswith("oynat"):
                    await play.click(timeout=3000)
                    log.info(f"Bolme {slot}: kayit duruyordu, oynat'a basildi")
                elif label.startswith("duraklat"):
                    log.debug(f"Bolme {slot}: kayit oynuyor")
                    if cookie_done:
                        return
            except Exception as e:
                log.debug(f"Bolme {slot}: oynatma kontrolu: {e}")

    async def _graceful_close(self, slot: int, st: _Slot) -> None:
        try:
            if not st.page.is_closed() and not st.live:
                try:
                    play = st.page.locator(PLAY_BUTTON).first
                    label = (await play.get_attribute("aria-label", timeout=2000) or "").lower()
                    if label.startswith("duraklat"):
                        await play.click(timeout=2000)
                except Exception:
                    pass
            if self.flush_wait_s > 0 and not st.page.is_closed():
                await asyncio.sleep(self.flush_wait_s)
        except asyncio.CancelledError:
            pass
        finally:
            try:
                await st.context.close()
            except Exception:
                pass
            log.info(f"Bolme {slot}: kapatildi")
