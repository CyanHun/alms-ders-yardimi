"""packaging/build.py Windows kod imzalama akisi icin mock birim testleri."""
import importlib.util
import os
import subprocess
import sys
import types
import zipfile
from pathlib import Path

import pytest

BUILD_PATH = Path(__file__).resolve().parent.parent / "packaging" / "build.py"
VALID_TP = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"


def _load_build():
    spec = importlib.util.spec_from_file_location("packaging_build_under_test", BUILD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_sign_thumbprint_empty_or_missing():
    build = _load_build()
    assert build.sign_thumbprint({}) == ""
    assert build.sign_thumbprint({"CYAN_SIGN_THUMBPRINT": "   "}) == ""


def test_sign_thumbprint_valid_and_invalid():
    build = _load_build()
    spaced = " ".join(VALID_TP[i:i + 4] for i in range(0, len(VALID_TP), 4))
    assert build.sign_thumbprint({"CYAN_SIGN_THUMBPRINT": spaced}) == VALID_TP.upper()
    with pytest.raises(ValueError):
        build.sign_thumbprint({"CYAN_SIGN_THUMBPRINT": "12345"})
    with pytest.raises(ValueError):
        build.sign_thumbprint({"CYAN_SIGN_THUMBPRINT": "z" * 40})


def test_find_signtool_sdk_fallback_and_missing(monkeypatch):
    build = _load_build()
    monkeypatch.setattr(build.shutil, "which", lambda _name: None)
    kits = [
        r"C:\Program Files (x86)\Windows Kits\10\bin\10.0.19041.0\x64\signtool.exe",
        r"C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64\signtool.exe",
    ]
    monkeypatch.setattr(build.glob, "glob", lambda pattern: kits if "x86" in pattern else [])
    assert build.find_signtool() == kits[1]

    monkeypatch.setattr(build.glob, "glob", lambda _pattern: [])
    with pytest.raises(RuntimeError):
        build.find_signtool()


def test_sign_binary_calls_sign_and_verify(tmp_path, monkeypatch):
    build = _load_build()
    exe = tmp_path / "app.exe"
    exe.write_bytes(b"MZ-test")
    calls = []

    def fake_check_call(cmd, **_kwargs):
        calls.append(cmd)
        return 0

    monkeypatch.setattr(build.subprocess, "check_call", fake_check_call)
    build.sign_binary(str(exe), VALID_TP.upper(), signtool="signtool.exe")

    assert len(calls) == 2
    sign_cmd, verify_cmd = calls
    assert sign_cmd[:2] == ["signtool.exe", "sign"]
    assert "/sm" not in sign_cmd
    assert "/s" in sign_cmd and sign_cmd[sign_cmd.index("/s") + 1] == "My"
    assert "/sha1" in sign_cmd and sign_cmd[sign_cmd.index("/sha1") + 1] == VALID_TP.upper()
    assert "/fd" in sign_cmd and sign_cmd[sign_cmd.index("/fd") + 1] == "SHA256"
    assert "/tr" in sign_cmd and sign_cmd[sign_cmd.index("/tr") + 1] == build.TIMESTAMP_URL
    assert "/td" in sign_cmd and sign_cmd[sign_cmd.index("/td") + 1] == "SHA256"
    assert sign_cmd[-1] == str(exe)
    assert verify_cmd == ["signtool.exe", "verify", "/pa", str(exe)]


def test_sign_binary_stops_on_sign_or_verify_failure(tmp_path, monkeypatch):
    build = _load_build()
    exe = tmp_path / "app.exe"
    exe.write_bytes(b"MZ-test")

    # Imzalama hatasi verify adimina gecmeden durmali
    seen = []

    def fail_sign(cmd, **_kwargs):
        seen.append(cmd[1])
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(build.subprocess, "check_call", fail_sign)
    with pytest.raises(subprocess.CalledProcessError):
        build.sign_binary(str(exe), VALID_TP.upper(), signtool="signtool.exe")
    assert seen == ["sign"]

    # Verify /pa hatasi yayini durdurmali
    seen.clear()

    def fail_verify(cmd, **_kwargs):
        seen.append(cmd[1])
        if cmd[1] == "verify":
            raise subprocess.CalledProcessError(1, cmd)
        return 0

    monkeypatch.setattr(build.subprocess, "check_call", fail_verify)
    with pytest.raises(subprocess.CalledProcessError):
        build.sign_binary(str(exe), VALID_TP.upper(), signtool="signtool.exe")
    assert seen == ["sign", "verify"]


def _patch_main_deps(build, monkeypatch, out_dir: Path):
    fake_make_icon = types.SimpleNamespace(main=lambda: None)
    monkeypatch.setitem(sys.modules, "make_icon", fake_make_icon)
    monkeypatch.setattr(build, "write_version_info", lambda _ver: None)
    monkeypatch.setattr(build, "app_version", lambda: "0.8.14")
    monkeypatch.setattr(sys, "argv", ["build.py", "--cikti", str(out_dir)])

    def fake_pyinstaller(cmd, **_kwargs):
        dist_dir = Path(cmd[cmd.index("--distpath") + 1])
        spec_path = cmd[-1]
        if spec_path.endswith("setup.spec"):
            dist_dir.mkdir(parents=True, exist_ok=True)
            (dist_dir / f"{build.NAME}-Kurulum.exe").write_bytes(b"setup-unsigned")
        elif dist_dir.name == "dist1":
            dist_dir.mkdir(parents=True, exist_ok=True)
            (dist_dir / f"{build.NAME}.exe").write_bytes(b"onefile-unsigned")
        else:
            app_dir = dist_dir / build.NAME
            app_dir.mkdir(parents=True, exist_ok=True)
            (app_dir / f"{build.NAME}.exe").write_bytes(b"installed-unsigned")
        return 0

    return fake_pyinstaller


def test_main_unsigned_warns_and_builds(tmp_path, monkeypatch, capsys):
    build = _load_build()
    monkeypatch.delenv("CYAN_SIGN_THUMBPRINT", raising=False)
    fake_pyinstaller = _patch_main_deps(build, monkeypatch, tmp_path)
    signed = []

    monkeypatch.setattr(build.subprocess, "check_call", fake_pyinstaller)
    monkeypatch.setattr(build, "sign_binary", lambda *a, **kw: signed.append(a[0]))

    build.main()
    out = capsys.readouterr().out
    assert "IMZASIZ" in out
    assert signed == []
    assert (tmp_path / f"{build.NAME}-0.8.14.exe").is_file()
    assert (tmp_path / f"{build.NAME}-0.8.14-windows.zip").is_file()
    assert (tmp_path / f"{build.NAME}-Kurulum-0.8.14.exe").is_file()
    assert out.count("SHA256 ") == 3


def test_main_signed_order_and_final_hashes(tmp_path, monkeypatch, capsys):
    build = _load_build()
    monkeypatch.setenv("CYAN_SIGN_THUMBPRINT", VALID_TP)
    monkeypatch.setattr(build, "find_signtool", lambda: "signtool.exe")
    fake_pyinstaller = _patch_main_deps(build, monkeypatch, tmp_path)
    events = []

    def fake_check_call(cmd, **kwargs):
        if cmd[0] == "signtool.exe":
            action = cmd[1]
            target = Path(cmd[-1])
            events.append((action, target.name))
            if action == "sign":
                target.write_bytes(target.read_bytes() + b"-SIGNED")
            return 0
        return fake_pyinstaller(cmd, **kwargs)

    orig_sha256 = build.sha256

    def tracked_sha256(path: str) -> str:
        events.append(("sha256", os.path.basename(path)))
        return orig_sha256(path)

    monkeypatch.setattr(build.subprocess, "check_call", fake_check_call)
    monkeypatch.setattr(build, "sha256", tracked_sha256)

    build.main()
    capsys.readouterr()

    # Zip icindeki kurulu exe zip oncesi imzalanmis olmali
    zip_path = tmp_path / f"{build.NAME}-0.8.14-windows.zip"
    with zipfile.ZipFile(zip_path, "r") as zf:
        inner = zf.read(f"{build.NAME}/{build.NAME}.exe")
    assert inner == b"installed-unsigned-SIGNED"

    # Tek exe ve kurulum exe son hash oncesinde imzalanmis olmali
    one_name = f"{build.NAME}-0.8.14.exe"
    setup_name = f"{build.NAME}-Kurulum-0.8.14.exe"
    assert (tmp_path / one_name).read_bytes() == b"onefile-unsigned-SIGNED"
    assert (tmp_path / setup_name).read_bytes() == b"setup-unsigned-SIGNED"

    first_hash_idx = next(i for i, e in enumerate(events) if e[0] == "sha256")
    assert events[:first_hash_idx] == [
        ("sign", f"{build.NAME}.exe"),
        ("verify", f"{build.NAME}.exe"),
        ("sign", one_name),
        ("verify", one_name),
        ("sign", setup_name),
        ("verify", setup_name),
    ]


def test_main_signed_aborts_on_error(tmp_path, monkeypatch):
    build = _load_build()
    monkeypatch.setenv("CYAN_SIGN_THUMBPRINT", VALID_TP)
    monkeypatch.setattr(build, "find_signtool", lambda: "signtool.exe")
    fake_pyinstaller = _patch_main_deps(build, monkeypatch, tmp_path)

    def fail_on_sign(cmd, **kwargs):
        if cmd[0] == "signtool.exe":
            raise subprocess.CalledProcessError(1, cmd)
        return fake_pyinstaller(cmd, **kwargs)

    monkeypatch.setattr(build.subprocess, "check_call", fail_on_sign)
    with pytest.raises(subprocess.CalledProcessError):
        build.main()
