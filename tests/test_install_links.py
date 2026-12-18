"""Windows kısayol üretimi ve kurulum kısayol akışı testleri."""

import ctypes
import os
import sys
import types
from pathlib import Path
from typing import Callable, Optional

import pytest

from desktop import installer


def _read_shortcut(lnk: Path) -> dict:
    """Read the persisted shortcut with Unicode Shell APIs on every Windows locale."""
    from desktop.installer import _com, _guid, CLSID_SHELLLINK, IID_ISHELLLINKW, IID_IPERSISTFILE
    from ctypes import byref, c_void_p, c_int, c_wchar_p, create_unicode_buffer
    ole = ctypes.OleDLL("ole32")
    ole.CoInitialize(None)
    link, persist = c_void_p(), c_void_p()
    try:
        ole.CoCreateInstance(byref(_guid(CLSID_SHELLLINK)), None, 1,
                             byref(_guid(IID_ISHELLLINKW)), byref(link))
        _com(link, 0, [c_void_p, c_void_p], byref(_guid(IID_IPERSISTFILE)), byref(persist))
        _com(persist, 5, [c_wchar_p, ctypes.c_ulong], str(lnk), 0)
        buf = create_unicode_buffer(4096)
        def read(index, types=(), *args):
            buf.value = ""
            _com(link, index, [c_wchar_p, c_int, *types], buf, len(buf), *args)
            return buf.value
        icon_index = c_int()
        icon = read(16, [c_void_p], byref(icon_index))
        return dict(TargetPath=read(3, [c_void_p, c_int], None, 4),
                    WorkingDirectory=read(8), Arguments=read(10),
                    IconLocation=f"{icon},{icon_index.value}")
    finally:
        for obj in (persist, link):
            if obj.value:
                _com(obj, 2, [], restype=ctypes.c_ulong)
        ole.CoUninitialize()


@pytest.mark.skipif(sys.platform != "win32", reason="Gerçek .lnk üretimi Windows'a özeldir")
def test_make_shortcut_turkish_and_spaced_paths_create_and_recreate(tmp_path: Path) -> None:
    """Türkçe ve boşluklu yollarla gerçek .lnk üretimi ve üzerine yeniden oluşturma."""
    hedef_klasor = tmp_path / "Programlar Öğrenci" / "ALMS Ders İzleme"
    hedef_klasor.mkdir(parents=True)
    hedef_exe = hedef_klasor / "Cyan Ders Yardımcısı.exe"
    hedef_exe.write_bytes(b"MZ")

    calisma_dizini = tmp_path / "Çalışma Klasörü ğüşiöç"
    calisma_dizini.mkdir(parents=True)

    kisayol_klasoru = tmp_path / "Sahte Masaüstü Alanı"
    kisayol_klasoru.mkdir(parents=True)
    lnk = kisayol_klasoru / "Cyan Ders Yardımcısı.lnk"

    installer.make_shortcut(
        str(lnk),
        str(hedef_exe),
        str(calisma_dizini),
        args='--profil "Türkçe İsim"',
    )

    assert lnk.is_file()
    assert lnk.stat().st_size > 0
    ilk = _read_shortcut(lnk)
    assert os.path.normcase(ilk["TargetPath"]) == os.path.normcase(str(hedef_exe))
    assert os.path.normcase(ilk["WorkingDirectory"]) == os.path.normcase(str(calisma_dizini))
    assert ilk["Arguments"] == '--profil "Türkçe İsim"'
    assert os.path.normcase(ilk["IconLocation"]) == os.path.normcase(f"{hedef_exe},0")

    # Aynı kısayolu farklı hedef ve argümanlarla yeniden oluştur
    yeni_klasor = tmp_path / "Güncel Sürüm ŞĞÜÖÇ"
    yeni_klasor.mkdir(parents=True)
    yeni_exe = yeni_klasor / "ALMS-Ders-Izleme.exe"
    yeni_exe.write_bytes(b"MZ")
    yeni_wd = tmp_path / "Yeni Çalışma Dizini"
    yeni_wd.mkdir(parents=True)

    installer.make_shortcut(
        str(lnk),
        str(yeni_exe),
        str(yeni_wd),
        args="--yeniden",
    )

    assert lnk.is_file()
    ikinci = _read_shortcut(lnk)
    assert os.path.normcase(ikinci["TargetPath"]) == os.path.normcase(str(yeni_exe))
    assert os.path.normcase(ikinci["WorkingDirectory"]) == os.path.normcase(str(yeni_wd))
    assert ikinci["Arguments"] == "--yeniden"
    assert os.path.normcase(ikinci["IconLocation"]) == os.path.normcase(f"{yeni_exe},0")


def test_known_folder_uses_shgetknownfolderpath_falls_back_and_raises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """known_folder önce SHGetKnownFolderPath, sonra SHGetFolderPathW dener; ikisi de başarısızsa OSError verir."""
    sahte_masaustu = tmp_path / "OneDrive Masaüstü"
    sahte_programs = tmp_path / "Başlat Programlar"
    known_buf = ctypes.create_unicode_buffer(str(sahte_masaustu))
    freed = []
    csidl_calls = []

    state = {"known_ok": True, "old_ok": True}

    def fake_sh_get_known(guid_ptr, flags, token, out_ptr):
        if state["known_ok"]:
            out_ptr._obj.value = ctypes.addressof(known_buf)
            return 0
        return -1

    def fake_sh_get_old(hwnd, csidl, token, flags, buf):
        csidl_calls.append(csidl)
        if state["old_ok"]:
            buf.value = str(sahte_programs)
            return 0
        return -1

    def fake_co_task_mem_free(ptr):
        freed.append(ptr.value)

    shell32 = types.SimpleNamespace(
        SHGetKnownFolderPath=fake_sh_get_known,
        SHGetFolderPathW=fake_sh_get_old,
    )
    ole32 = types.SimpleNamespace(CoTaskMemFree=fake_co_task_mem_free)

    def fake_windll(name: str):
        if name == "shell32":
            return shell32
        if name == "ole32":
            return ole32
        raise AssertionError(f"Beklenmeyen DLL: {name}")

    monkeypatch.setattr(installer.ctypes, "WinDLL", fake_windll, raising=False)

    # 1. SHGetKnownFolderPath başarılı ve CoTaskMemFree çağrılır
    assert installer.known_folder("Desktop") == str(sahte_masaustu)
    assert freed == [ctypes.addressof(known_buf)]

    # 2. SHGetKnownFolderPath başarısız -> SHGetFolderPathW yedeğine düşer
    state["known_ok"] = False
    assert installer.known_folder("Programs") == str(sahte_programs)
    assert csidl_calls == [installer.FOLDERS["Programs"][1]]

    # 3. İkisi de başarısız -> OSError
    state["old_ok"] = False
    with pytest.raises(OSError):
        installer.known_folder("Desktop")


def test_write_shortcut_preserves_existing_on_failure_and_cleans_temp(tmp_path: Path) -> None:
    """write_shortcut mevcut kısayol ile kullanıcının .yeni.lnk dosyasını korur ve geçici dosyayı temizler."""
    lnk = tmp_path / "Masaüstü" / f"{installer.APP_TITLE}.lnk"
    lnk.parent.mkdir(parents=True)
    lnk.write_bytes(b"mevcut-kisayol")
    user_yeni_lnk = lnk.with_name(f"{installer.APP_TITLE}.yeni.lnk")
    user_yeni_lnk.write_bytes(b"kullanici-yeni-kisayol")
    created_temps = []

    def failing_maker(path: str, target: str, workdir: str) -> None:
        created_temps.append(Path(path))
        Path(path).write_bytes(b"")  # 0 bayt: bozuk kısayol

    with pytest.raises(OSError):
        installer.write_shortcut(str(lnk), "C:\\app.exe", "C:\\app", maker=failing_maker)

    assert lnk.read_bytes() == b"mevcut-kisayol"
    assert user_yeni_lnk.read_bytes() == b"kullanici-yeni-kisayol"
    assert len(created_temps) == 1
    assert created_temps[0] != user_yeni_lnk
    assert not created_temps[0].exists()
    assert sorted(p.name for p in lnk.parent.iterdir()) == sorted([lnk.name, user_yeni_lnk.name])

    def ok_maker(path: str, target: str, workdir: str) -> None:
        created_temps.append(Path(path))
        Path(path).write_bytes(b"guncel-kisayol")

    installer.write_shortcut(str(lnk), "C:\\app.exe", "C:\\app", maker=ok_maker)

    assert lnk.read_bytes() == b"guncel-kisayol"
    assert user_yeni_lnk.read_bytes() == b"kullanici-yeni-kisayol"
    assert len(created_temps) == 2
    assert created_temps[1] != user_yeni_lnk
    assert not created_temps[1].exists()
    assert sorted(p.name for p in lnk.parent.iterdir()) == sorted([lnk.name, user_yeni_lnk.name])


def _isolate_install(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    maker: Optional[Callable[[str, str, str], None]] = None,
):
    """install çağrısını dosya yazma, kısayollar, kayıt defteri ve başlangıçtan tamamen izole eder."""
    veri_dizini = tmp_path / "Veri Klasörü"
    veri_dizini.mkdir(parents=True, exist_ok=True)
    programs_dir = tmp_path / "Başlat Menüsü"
    desktop_dir = tmp_path / "Masaüstü"
    programs_dir.mkdir(parents=True, exist_ok=True)
    desktop_dir.mkdir(parents=True, exist_ok=True)

    klasorler = {"Programs": programs_dir, "Desktop": desktop_dir}
    start_lnk = programs_dir / f"{installer.APP_TITLE}.lnk"
    desk_lnk = desktop_dir / f"{installer.APP_TITLE}.lnk"
    old_start = programs_dir / f"{installer.LEGACY_TITLE}.lnk"
    old_desk = desktop_dir / f"{installer.LEGACY_TITLE}.lnk"

    deploy_calls = []
    registry_calls = []
    startup_calls = []
    popen_calls = []
    shortcut_wrapper_calls = []
    maker_calls = []

    def fake_folder(place: str) -> str:
        return str(klasorler[place])

    def default_maker(path: str, target: str, workdir: str) -> None:
        maker_calls.append((path, target, workdir))
        Path(path).write_bytes(b"sahte-lnk")

    active_maker = maker or default_maker
    orig_install_shortcuts = installer.install_shortcuts

    # install_shortcuts varsayılan argümanları tanım anında yakaladığı için
    # gerçek masaüstüne dokunulmaması adına wrapper ile tmp_path folder + mock maker geçirilir.
    def wrapped_install_shortcuts(exe: str, workdir: str, folder=None, maker=None):
        shortcut_wrapper_calls.append((exe, workdir))
        return orig_install_shortcuts(exe, workdir, folder=fake_folder, maker=active_maker)

    monkeypatch.setattr(installer, "default_target", lambda: str(tmp_path / "Varsayılan Hedef"))
    monkeypatch.setattr(installer, "data_folder", lambda: str(veri_dizini))
    monkeypatch.setattr(installer, "app_running", lambda: False)
    monkeypatch.setattr(installer, "msg", lambda *a, **kw: installer.IDYES)
    monkeypatch.setattr(installer, "install_shortcuts", wrapped_install_shortcuts)
    monkeypatch.setattr(
        installer,
        "deploy",
        lambda target_dir, payload, version, verify: (
            deploy_calls.append((target_dir, payload, version, verify)) or 4096
        ),
    )
    monkeypatch.setattr(
        installer,
        "write_registry",
        lambda target, version, size_kb: registry_calls.append((target, version, size_kb)),
    )
    monkeypatch.setattr(
        installer.subprocess,
        "Popen",
        lambda *a, **kw: popen_calls.append((a, kw)),
    )
    monkeypatch.setitem(
        sys.modules,
        "desktop.background",
        types.SimpleNamespace(startup=lambda enabled, executable=None: startup_calls.append((enabled, executable))),
    )

    return {
        "programs_dir": programs_dir,
        "desktop_dir": desktop_dir,
        "start_lnk": start_lnk,
        "desk_lnk": desk_lnk,
        "old_start": old_start,
        "old_desk": old_desk,
        "deploy_calls": deploy_calls,
        "registry_calls": registry_calls,
        "startup_calls": startup_calls,
        "popen_calls": popen_calls,
        "shortcut_wrapper_calls": shortcut_wrapper_calls,
        "maker_calls": maker_calls,
    }


def test_install_creates_desktop_shortcut_even_when_start_menu_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Başlat menüsü kısayolu başarısız olsa bile masaüstü kısayolu oluşturulmalı, eski başlat kısayolu korunmalıdır."""
    denenen = []
    olusturulan = []
    programs_dir = tmp_path / "Başlat Menüsü"

    def fake_maker(path: str, target: str, workdir: str) -> None:
        denenen.append(path)
        if Path(path).parent == programs_dir:
            raise OSError("Başlat menüsü kısayolu oluşturulamadı")
        Path(path).write_bytes(b"sahte-lnk")
        olusturulan.append((path, target, workdir))

    ctx = _isolate_install(monkeypatch, tmp_path, maker=fake_maker)
    ctx["old_start"].write_bytes(b"eski-baslat")
    ctx["old_desk"].write_bytes(b"eski-masaustu")

    hedef = tmp_path / "Kurulum Hedefi Türkçe"
    payload = tmp_path / "payload.zip"
    payload.write_bytes(b"")

    rc = installer.install(str(payload), "2.0.0", ["/sessiz", f"/hedef={hedef}"])

    assert rc == 0
    assert len(ctx["shortcut_wrapper_calls"]) == 1
    assert any(Path(p).parent == ctx["programs_dir"] for p in denenen)
    assert any(Path(p).parent == ctx["desktop_dir"] for p, _, _ in olusturulan)
    assert ctx["desk_lnk"].is_file()
    assert not ctx["start_lnk"].exists()
    assert ctx["old_start"].exists()
    assert not ctx["old_desk"].exists()
    assert len(ctx["registry_calls"]) == 1
    assert len(ctx["startup_calls"]) == 1


def test_install_kisayolsuz_skips_shortcuts_and_registry(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """/kisayolsuz bayrağı kısayol, kayıt defteri ve başlangıç işlemlerini atlar."""
    ctx = _isolate_install(monkeypatch, tmp_path)
    ctx["old_desk"].write_bytes(b"eski")
    hedef = tmp_path / "Kurulum Kısayolsuz"
    payload = tmp_path / "payload.zip"
    payload.write_bytes(b"")

    rc = installer.install(
        str(payload),
        "2.0.0",
        ["/sessiz", "/kisayolsuz", f"/hedef={hedef}"],
    )

    assert rc == 0
    assert ctx["shortcut_wrapper_calls"] == []
    assert ctx["maker_calls"] == []
    assert ctx["registry_calls"] == []
    assert ctx["startup_calls"] == []
    assert ctx["old_desk"].exists()
    assert len(ctx["deploy_calls"]) == 1
    assert ctx["deploy_calls"][0][3] is False
