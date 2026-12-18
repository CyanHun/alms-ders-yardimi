"""Windows Wi-Fi management, captive-portal internet probe, and live NIC throughput meter."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any





CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

def decode_win_bytes(raw: bytes | None) -> str:
    """Decode Windows console/CLI bytes cleanly without Turkish mojibake."""
    if not raw:
        return ""
    for enc in ("utf-8", "cp1254", "cp857", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def humanize_win_error(text: str) -> str:
    """Translate cryptic Windows CLI phrases (e.g. 'elevation') into clear Turkish."""
    low = (text or "").lower()
    if "elevation" in low or "yükseltme gerekiyor" in low or "yukseltme gerekiyor" in low or "access is denied" in low or "erişim engellendi" in low:
        return "Bu işlem için Windows Yönetici İzni (UAC) gerekiyor."
    return (text or "").strip()


def _run_hidden(cmd: list[str], timeout: int = 8) -> subprocess.CompletedProcess:
    kwargs: dict[str, Any] = {"capture_output": True, "timeout": timeout}
    if sys.platform == "win32" and CREATE_NO_WINDOW:
        kwargs["creationflags"] = CREATE_NO_WINDOW
    proc = subprocess.run(cmd, **kwargs)
    proc.stdout = decode_win_bytes(proc.stdout)  # type: ignore[assignment]
    proc.stderr = decode_win_bytes(proc.stderr)  # type: ignore[assignment]
    return proc


def _split_nmcli_terse_line(line: str) -> list[str]:
    """Split an nmcli -t colon-separated line respecting backslash-escaped colons (e.g. MACs)."""
    parts: list[str] = []
    buf: list[str] = []
    esc = False
    for ch in line:
        if esc:
            buf.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts


def _linux_get_wifi_info() -> dict[str, Any]:
    info: dict[str, Any] = {
        "connected": False,
        "ssid": "",
        "bssid": "",
        "signal": 0,
        "band": "",
        "rx_mbps": 0.0,
        "tx_mbps": 0.0,
        "adapter": "",
        "state": "disconnected",
    }
    if not shutil.which("nmcli"):
        return info
    try:
        res = _run_hidden(
            ["nmcli", "-t", "-f", "ACTIVE,SSID,BSSID,SIGNAL,FREQ,RATE,DEVICE", "dev", "wifi", "list", "--rescan", "no"],
            timeout=5,
        )
        for line in (res.stdout or "").splitlines():
            cols = _split_nmcli_terse_line(line)
            if len(cols) >= 6 and cols[0].strip().lower() in ("yes", "evet", "*"):
                info["connected"] = True
                info["state"] = "connected"
                info["ssid"] = cols[1].strip()
                info["bssid"] = cols[2].strip().lower()
                if cols[3].strip().isdigit():
                    info["signal"] = int(cols[3].strip())
                m_freq = re.search(r"(\d+)", cols[4])
                if m_freq:
                    mhz = int(m_freq.group(1))
                    info["band"] = "5 GHz" if mhz >= 4900 else ("2.4 GHz" if mhz >= 2400 else "")
                m_rate = re.search(r"([\d.]+)", cols[5])
                if m_rate:
                    try:
                        info["rx_mbps"] = float(m_rate.group(1))
                        info["tx_mbps"] = info["rx_mbps"]
                    except ValueError:
                        pass
                if len(cols) >= 7:
                    info["adapter"] = cols[6].strip()
                break
    except Exception:
        pass
    return info


def get_wifi_info() -> dict[str, Any]:
    """Parse current Wi-Fi interface state (Windows netsh / Linux nmcli)."""
    if sys.platform != "win32":
        return _linux_get_wifi_info()
    info: dict[str, Any] = {
        "connected": False,
        "ssid": "",
        "bssid": "",
        "signal": 0,
        "band": "",
        "rx_mbps": 0.0,
        "tx_mbps": 0.0,
        "adapter": "",
        "state": "disconnected",
    }
    try:
        res = _run_hidden(["netsh", "wlan", "show", "interfaces"], timeout=5)
        out = res.stdout or ""
    except Exception:
        return info

    def _extract(pattern: str) -> str:
        m = re.search(pattern, out, re.IGNORECASE | re.MULTILINE)
        return m.group(1).strip() if m else ""

    state = _extract(r"^\s*(?:State|Durum)\s*:\s*(.+)$").lower()
    info["state"] = state or "disconnected"
    info["connected"] = state in ("connected", "bağlandı", "bağlı")
    info["adapter"] = _extract(r"^\s*(?:Description|Açıklama)\s*:\s*(.+)$")
    info["ssid"] = _extract(r"^\s*SSID\s*:\s*(.+)$")
    info["bssid"] = _extract(r"^\s*(?:AP BSSID|BSSID)\s*:\s*(.+)$")
    info["band"] = _extract(r"^\s*(?:Band|Bant)\s*:\s*(.+)$")

    sig_str = _extract(r"^\s*(?:Signal|Sinyal)\s*:\s*(\d+)%")
    if sig_str.isdigit():
        info["signal"] = int(sig_str)

    rx_str = _extract(r"^\s*(?:Receive rate|Alma hızı)[^:]*:\s*([\d.,]+)")
    tx_str = _extract(r"^\s*(?:Transmit rate|İletim hızı)[^:]*:\s*([\d.,]+)")
    for key, raw in (("rx_mbps", rx_str), ("tx_mbps", tx_str)):
        if raw:
            try:
                info[key] = float(raw.replace(",", "."))
            except ValueError:
                pass
    return info


def scan_available_ssids() -> list[str]:
    """Return visible Wi-Fi SSIDs near the device."""
    if sys.platform != "win32":
        if not shutil.which("nmcli"):
            return []
        try:
            res = _run_hidden(["nmcli", "-t", "-f", "SSID", "dev", "wifi", "list"], timeout=8)
            unique: list[str] = []
            for ln in (res.stdout or "").splitlines():
                s = ln.strip()
                if s and s not in unique:
                    unique.append(s)
            return unique
        except Exception:
            return []
    try:
        res = _run_hidden(["netsh", "wlan", "show", "networks"], timeout=6)
        ssids = re.findall(r"^\s*SSID\s+\d+\s*:\s*(.+)$", res.stdout or "", re.MULTILINE)
        unique: list[str] = []
        for s in ssids:
            cleaned = s.strip()
            if cleaned and cleaned not in unique:
                unique.append(cleaned)
        return unique
    except Exception:
        return []


def connect_to_wifi(ssid: str = "GSBWIFI", timeout_sec: int = 18) -> tuple[bool, str]:
    """Connect Wi-Fi to an open SSID (Windows netsh / Linux nmcli)."""
    current = get_wifi_info()
    if current["connected"] and current["ssid"].lower() == ssid.lower():
        return True, f"Zaten {ssid} ağına bağlısınız."

    if sys.platform != "win32":
        if not shutil.which("nmcli"):
            return False, "Linux'ta otomatik Wi-Fi geçişi için NetworkManager (nmcli) gerekiyor."
        res = _run_hidden(["nmcli", "dev", "wifi", "connect", ssid], timeout=max(10, timeout_sec))
        if res.returncode == 0:
            return True, f"{ssid} ağına bağlanıldı."
        err = (res.stderr or res.stdout or "").strip()
        return False, f"Wi-Fi bağlantısı başarısız: {err or 'Ağ bulunamadı'}"

    try:
        profiles = _run_hidden(["netsh", "wlan", "show", "profiles"], timeout=5).stdout or ""
    except Exception as exc:
        return False, f"Wi-Fi profilleri okunamadı: {exc}"

    if not re.search(rf":\s*{re.escape(ssid)}\s*$", profiles, re.IGNORECASE | re.MULTILINE):
        profile_xml = f"""<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
    <name>{ssid}</name>
    <SSIDConfig>
        <SSID><name>{ssid}</name></SSID>
        <nonBroadcast>false</nonBroadcast>
    </SSIDConfig>
    <connectionType>ESS</connectionType>
    <connectionMode>manual</connectionMode>
    <MSM>
        <security>
            <authEncryption>
                <authentication>open</authentication>
                <encryption>none</encryption>
                <useOneX>false</useOneX>
            </authEncryption>
        </security>
    </MSM>
</WLANProfile>"""
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".xml", delete=False, encoding="utf-8") as f:
                f.write(profile_xml)
                tmp_path = f.name
            _run_hidden(["netsh", "wlan", "add", "profile", f"filename={tmp_path}", "user=current"], timeout=5)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    res = _run_hidden(["netsh", "wlan", "connect", f"name={ssid}"], timeout=6)
    if res.returncode != 0:
        err = humanize_win_error((res.stderr or res.stdout or "").strip())
        return False, f"Wi-Fi bağlantı komutu başarısız: {err or 'Ağ bulunamadı'}"

    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        info = get_wifi_info()
        if info["connected"] and info["ssid"].lower() == ssid.lower():
            return True, f"{ssid} ağına bağlanıldı."
        time.sleep(1.0)
    return False, f"{ssid} ağına {timeout_sec} sn içinde bağlanılamadı."
