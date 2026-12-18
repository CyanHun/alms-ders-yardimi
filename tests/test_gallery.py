"""Regression tests for the reviewed gallery, shortcuts and desktop restart."""
import asyncio
import importlib.util
import io
import json
import sys
import zipfile
from pathlib import Path
from unittest.mock import Mock

import pytest

from desktop import store
from desktop.modules import paket, trust
from test_app_server import _with_server

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("mid", list(store.APPROVED))
def test_reviewed_content(mid, tmp_path):
    entry = store.APPROVED[mid]
    folder = ROOT / "moduller" / mid
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for p in folder.rglob("*"):
            if not p.is_file() or "__pycache__" in p.parts:
                continue
            raw = p.read_bytes()
            if p.suffix in {".html", ".svg", ".js", ".css", ".json", ".py", ".md"}:
                raw = raw.replace(b"\r\n", b"\n")
            archive.writestr(p.relative_to(folder).as_posix(), raw)
    blob = data.getvalue()
    meta, prefix, _ = paket.inspect_zip(blob, set())
    assert (meta["id"], meta["version"]) == (mid, entry["version"])
    dest = tmp_path / mid
    paket.extract(blob, prefix, str(dest), entry["fingerprint"])
    assert store.profile(mid, meta["version"], dest)["official"]
    for name in [mid + ".svg", *entry["previews"]]:
        assert (ROOT / "desktop/ui/catalog" / name).is_file()
    (dest / "__init__.py").write_bytes(b"# changed")
    assert not store.profile(mid, meta["version"], dest)
    with pytest.raises(paket.PackageError):
        paket.extract(blob, prefix, str(dest), "0" * 64)
    assert (dest / "__init__.py").read_bytes() == b"# changed"


def test_local_preview_and_sidebar():
    meta = paket.clean_meta(dict(sidebar=False, screenshots=["../x.png", "a.svg", "normal.png"]))
    assert meta["screenshots"] == ["normal.png"] and not meta["sidebar"]
    assert paket.clean_meta({})["sidebar"]


def test_order_and_restart(tmp_path, monkeypatch):
    async def check(srv, base, http):
        headers = {"X-App-Token": srv.token}
        async def post(route, data):
            return await http.post(base + "/api/" + route, json=data, headers=headers)
        assert (await post("settings", {"navOrder": ["ayarlar"]})).status == 400
        order = ["m-notmatik", "ozet", "dersler"]
        assert (await post("settings", {"navOrder": order})).status == 200
        assert srv.storage.load_settings()["navOrder"] == order
        assert (await post("restart", {})).status == 400
        monkeypatch.setenv("CYAN_WORKER", "42")
        srv.request_quit = Mock()
        for _ in range(2):
            assert (await post("restart", {})).status == 200
        await asyncio.sleep(.6)
        srv.request_quit.assert_called_once()
    asyncio.run(_with_server(tmp_path, check))


def test_requested_restart_skips_safe_mode(monkeypatch):
    spec = importlib.util.spec_from_file_location("cyan_launcher", ROOT / "packaging/launcher.py")
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "argv", ["app.exe", "--startup"])
    monkeypatch.delenv("CYAN_WORKER", raising=False)
    monkeypatch.delenv("CYAN_SAFE_MODE", raising=False)
    call = Mock(side_effect=[75, 0])
    monkeypatch.setattr(launcher.subprocess, "call", call)
    assert launcher.launch() == 0
    assert call.call_args.args[0] == [sys.executable]
    assert "CYAN_SAFE_MODE" not in call.call_args.kwargs["env"]


@pytest.mark.parametrize("kind,field,value", [
    ("number", "min", None), ("number", "max", "inf"),
    ("number", "step", []), ("number", "default", "nan"),
    ("text", "maxLength", "bad"), ("secret", "maxLength", {}),
])
def test_invalid_numeric_metadata(kind, field, value):
    with pytest.raises(paket.PackageError, match="sample"):
        paket.clean_settings([{"type": kind, "key": "sample", field: value}])
