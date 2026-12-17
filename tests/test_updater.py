"""Guncelleyici: surum secimi, SHA-256 dogrulama (yerel sunucudan gercek indirme), bekleyen guncelleme."""
import asyncio
import hashlib
import json

from aiohttp import web

from desktop.updater import Updater, newer, pick_github_release


def test_surum_karsilastirma():
    assert newer("0.6.0", "0.5.0") and newer("0.10.0", "0.9.9") and newer("1.0", "0.9.9")
    assert not newer("0.5.0", "0.5.0") and not newer("0.5", "0.5.0") and not newer("0.4.9", "0.5.0")


def _rel(tag, assets, pre=True, draft=False):
    return {"tag_name": tag, "prerelease": pre, "draft": draft, "body": "notlar", "html_url": "u",
            "assets": [{"name": n, "browser_download_url": f"https://x/{n}", "size": 10, "digest": d} for n, d in assets]}


def test_github_surum_secimi():
    rels = [
        _rel("masaustu-v0.5.0", [("ALMS-Ders-Izleme-0.5.0.exe", "sha256:aa")]),          # kurulum yok
        _rel("masaustu-v0.6.0", [("ALMS-Ders-Izleme-Kurulum-0.6.0.exe", "sha256:bb")]),
        _rel("masaustu-v0.7.0", [("ALMS-Ders-Izleme-Kurulum-0.7.0.exe", "sha256:cc")], draft=True),
        _rel("v1.01", [("x-Kurulum-9.0.exe", "sha256:dd")]),                              # baska etiket
    ]
    best = pick_github_release(rels, "0.5.0")
    assert best["version"] == "0.6.0" and best["sha256"] == "bb"
    assert pick_github_release(rels, "0.6.0") is None
    assert pick_github_release(rels, "0.5.0", include_prerelease=False) is None


def _serve(body: bytes):
    async def handler(request):
        return web.Response(body=body)
    app = web.Application()
    app.router.add_get("/k.exe", handler)
    return app


def _run_download(tmp_path, body, sha):
    async def main():
        runner = web.AppRunner(_serve(body))
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        up = Updater("0.5.0", str(tmp_path), lambda: {})
        up._info = {"version": "0.6.0", "url": f"http://127.0.0.1:{port}/k.exe", "sha256": sha,
                    "name": "ALMS-Ders-Izleme-Kurulum-0.6.0.exe"}
        if sha == hashlib.sha256(body).hexdigest():
            first, second = await asyncio.gather(up.download(), up.download())
            assert first == second
            path = first
        else:
            path = await up.download()
        await runner.cleanup()
        return up, path
    return asyncio.run(main())


def test_dogru_parmak_izi_kabul_edilir(tmp_path):
    body = b"MZ" + b"x" * 5000
    up, path = _run_download(tmp_path, body, hashlib.sha256(body).hexdigest())
    assert path and open(path, "rb").read() == body and up.state["status"] == "ready"
    assert json.load(open(path + ".json"))["version"] == "0.6.0"
    assert Updater("0.5.0", str(tmp_path), lambda: {}).pending_ready() == path
    assert Updater("0.6.0", str(tmp_path), lambda: {}).pending_ready() is None  # zaten o surumdeyiz


def test_yanlis_parmak_izi_reddedilir_ve_silinir(tmp_path):
    up, path = _run_download(tmp_path, b"kotu dosya", "0" * 64)
    assert path is None and up.state["status"] == "error" and "parmak izi" in up.state["error"]
    assert not list((tmp_path / "updates").glob("*.exe")) and not list((tmp_path / "updates").glob("*.part"))


def test_parmak_izi_yoksa_indirilmez(tmp_path):
    up, path = _run_download(tmp_path, b"x", None)
    assert path is None and "SHA-256" in up.state["error"]


def test_mismatched_setup_version():
    wrong = _rel("masaustu-v0.8.2", [("ALMS-Ders-Izleme-Kurulum-0.8.1.exe", "sha256:bb")], pre=False)
    assert pick_github_release([wrong], "0.8.0") is None
