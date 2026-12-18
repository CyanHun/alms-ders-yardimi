import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock

from desktop.background import Monitor, startup


def test_notifications_only_on_changes():
    engine = NS(client=NS(username="abc"), cached_lessons=[dict(activityId=1, isCompleted=False)])
    state = dict(status="idle")
    monitor = Monitor(NS(engine=engine, updater=NS(state=state)))
    assert monitor.changes(True) == []
    engine.cached_lessons[0]["isCompleted"] = True
    state.update(status="available", latest="0.8.4")
    assert len(monitor.changes(False)) == 3
    assert not monitor.changes(False)
    engine.client.username = "other"
    assert not monitor.changes(True)


def test_ram_limit_preserves_live_and_waits_for_saved_progress():
    eng = NS(slot_ids=[1, 2, 3], slots={1: dict(active=True), 2: dict(active=True, isLive=True),
                                         3: dict(active=False)}, ram_limit=None, switching=False,
             close_slot=AsyncMock())
    details = {1: dict(player=dict(unsavedSeconds=40)), 2: dict(player=dict(unsavedSeconds=0))}
    server = NS(engine=eng, smart_ram=True, draining=False, _slot_details=AsyncMock(return_value=details))
    monitor = Monitor(server)

    async def check():
        for _ in range(3):
            await monitor.balance(300)
        eng.close_slot.assert_not_called()
        details[1]["player"]["unsavedSeconds"] = 4
        for _ in range(3):
            await monitor.balance(300)
        eng.close_slot.assert_awaited_once_with(1)
        assert eng.ram_limit == 1
        eng.slots[1]["active"] = False
        for _ in range(6):
            await monitor.balance(4000)
        assert eng.ram_limit == 2
        server.smart_ram = False
        await monitor.balance(300)
        assert eng.ram_limit is None
    asyncio.run(check())


def test_startup_is_opt_in(monkeypatch):
    import sys
    registry = MagicMock()
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert startup(True)
    assert registry.SetValueEx.call_args.args[-1] == f'"{sys.executable}" --startup'
    assert not startup(False)
    registry.DeleteValue.assert_called_once()


def test_player_releases_only_idle_browser():
    from desktop.playwright_player import PlaywrightPlayer
    async def check():
        player = PlaywrightPlayer()
        player.browser = AsyncMock()
        browser = player.browser
        player.slots[1] = object()
        await player.release_idle(0)
        await player.release_idle(120)
        browser.close.assert_not_called()
        player.slots.clear()
        await player.release_idle(130)
        await player.release_idle(189)
        browser.close.assert_not_called()
        await player.release_idle(190)
        browser.close.assert_awaited_once()
    asyncio.run(check())
