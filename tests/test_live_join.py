import asyncio
import pytest
from desktop.live_join import confirm_join, deny_devices


def test_join_needs_stable_room():
    states = ["permission", "clicked", "room", "offline", "room", "room"]
    clicks = []

    async def probe(click):
        clicks.append(click)
        return states.pop(0)

    asyncio.run(confirm_join(probe, interval=0))
    assert not states
    assert clicks == [True, True, False, False, False, False]


def test_lobby_timeout_and_retry():
    async def stuck(click):
        return "disabled"

    async def room(click):
        return "room"

    with pytest.raises(RuntimeError, match="disabled"):
        asyncio.run(confirm_join(stuck, timeout=.05, interval=.001))
    asyncio.run(confirm_join(room, interval=0))


def test_media_denied_in_lesson_context():
    calls = []

    async def send(method, args):
        assert method == "Browser.setPermission"
        assert args["setting"] == "denied"
        assert args["browserContextId"] == "lesson"
        calls.append(args["permission"]["name"])

    asyncio.run(deny_devices(send, "lesson"))
    assert sorted(calls) == ["camera", "microphone"]
