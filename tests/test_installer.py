"""Kurulum: dosyalar dogru yere, kullanici dosyalari korunur, zip disina yazma engellenir. (Sessiz, kisayolsuz.)"""
import json
import os
import sys
import zipfile

import pytest

from desktop import installer

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows kurulumu")


def _payload(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)


@pytest.fixture
def no_running_app(tmp_path, monkeypatch):
    monkeypatch.setattr(installer, "data_folder", lambda: str(tmp_path / "data"))


def test_kurulum_ve_guncelleme(tmp_path, no_running_app):
    target = tmp_path / "Programs" / "ALMS Ders İzleme"
    p1 = tmp_path / "p1.zip"
    _payload(p1, {"ALMS-Ders-Izleme/ALMS-Ders-Izleme.exe": "v1", "ALMS-Ders-Izleme/_internal/eski.dll": "x",
                  "ALMS-Ders-Izleme/KULLANIM.txt": "k"})
    assert installer.install(str(p1), "0.5.0", ["/sessiz", "/kisayolsuz", f"/hedef={target}"]) == 0
    assert (target / "ALMS-Ders-Izleme.exe").read_text() == "v1"
    assert json.load(open(target / "kurulum.json"))["version"] == "0.5.0"
    # kullanicinin dosyasi
    (target / "İndirilenler").mkdir()
    (target / "İndirilenler" / "notlarim.pdf").write_text("benim")
    # guncelleme: _internal tamamen yenilenir, kullanici dosyasi korunur
    p2 = tmp_path / "p2.zip"
    _payload(p2, {"ALMS-Ders-Izleme/ALMS-Ders-Izleme.exe": "v2", "ALMS-Ders-Izleme/_internal/yeni.dll": "y",
                  "ALMS-Ders-Izleme/../../kacak.txt": "zip slip"})
    assert installer.install(str(p2), "0.6.0", ["/sessiz", "/kisayolsuz", "/guncelle", f"/hedef={target}"]) == 0
    assert (target / "ALMS-Ders-Izleme.exe").read_text() == "v2"
    assert not (target / "_internal" / "eski.dll").exists() and (target / "_internal" / "yeni.dll").exists()
    assert (target / "İndirilenler" / "notlarim.pdf").read_text() == "benim"
    assert installer.installed_version(str(target)) == "0.6.0"
    assert not (tmp_path / "kacak.txt").exists() and not (tmp_path / "Programs" / "kacak.txt").exists()


def test_uygulama_acikken_sessiz_kurulum_iptal(tmp_path, monkeypatch, no_running_app):
    p = tmp_path / "p.zip"
    _payload(p, {"ALMS-Ders-Izleme/ALMS-Ders-Izleme.exe": "v"})
    monkeypatch.setattr(installer, "app_running", lambda: True)
    monkeypatch.setattr(installer.time, "time", iter(range(0, 10000, 100)).__next__)
    monkeypatch.setattr(installer.time, "sleep", lambda s: None)
    assert installer.install(str(p), "0.6.0", ["/sessiz", "/kisayolsuz", f"/hedef={tmp_path / 't'}"]) == 2
    assert not (tmp_path / "t" / "ALMS-Ders-Izleme.exe").exists()


def test_arguman_ayristirma():
    a = installer.parse_args(["/sessiz", "/bekle=1234", "/hedef=C:\\x y"])
    assert a == {"sessiz": "1", "bekle": "1234", "hedef": "C:\\x y"}


def test_kaldirma_temizlik_komutu_gercekten_siler(tmp_path):
    import subprocess
    d = tmp_path / "Program Klasörü"
    (d / "_internal").mkdir(parents=True)
    (d / "ALMS-Ders-Izleme.exe").write_text("x")
    cmds = [f'rmdir /s /q "{d / "_internal"}"', f'del /f /q "{d / "ALMS-Ders-Izleme.exe"}"', f'rmdir "{d}"']
    assert subprocess.run(installer.cleanup_command(cmds), creationflags=0x08000000).returncode == 0
    assert not d.exists()


def test_rollback_on_health_failure(tmp_path, monkeypatch, no_running_app):
    target = tmp_path / "app"
    target.mkdir()
    (target / installer.EXE_NAME).write_text("old")
    (target / "_internal").mkdir()
    (target / "_internal" / "old.dll").write_text("ok")
    (target / "kurulum.json").write_text('{"version":"1"}')
    archive = tmp_path / "update.zip"
    _payload(archive, {"app/" + installer.EXE_NAME: "new", "app/_internal/new.dll": "new"})
    def fail(*args, **kwargs):
        assert (target / installer.EXE_NAME).read_text() == "new"
        raise RuntimeError("health")
    monkeypatch.setattr(installer.subprocess, "run", fail)
    with pytest.raises(RuntimeError, match="health"):
        installer.install(str(archive), "2", ["/sessiz", "/guncelle", f"/hedef={target}"])
    assert (target / installer.EXE_NAME).read_text() == "old"
    assert (target / "_internal" / "old.dll").read_text() == "ok"
    assert installer.installed_version(target) == "1"
    assert (tmp_path / "data/updates/rejected.txt").read_text() == "2"
