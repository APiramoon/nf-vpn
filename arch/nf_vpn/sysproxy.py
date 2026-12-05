"""Arch Linux system proxy, TUN routing, nftables kill switch, and autostart."""

import os
import shutil
import subprocess

AUTOSTART_DIR = os.path.expanduser("~/.config/autostart")
AUTOSTART_FILE = os.path.join(AUTOSTART_DIR, "nf-vpn.desktop")


def _run(cmd: list[str]) -> tuple[int, str]:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return res.returncode, (res.stdout + res.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def detect_desktop() -> str:
    de = (os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("DESKTOP_SESSION") or "").lower()
    if "gnome" in de or "cinnamon" in de or "mate" in de:
        return "gnome"
    if "kde" in de or "plasma" in de:
        return "kde"
    return "generic"


def set_system_proxy(enable: bool, socks_port: int = 10808, http_port: int = 10809) -> tuple[bool, str]:
    """Enable or disable desktop system proxy on Arch Linux (GNOME / KDE)."""
    de = detect_desktop()
    if de == "gnome" and shutil.which("gsettings"):
        if enable:
            _run(["gsettings", "set", "org.gnome.system.proxy", "mode", "manual"])
            _run(["gsettings", "set", "org.gnome.system.proxy.http", "host", "127.0.0.1"])
            _run(["gsettings", "set", "org.gnome.system.proxy.http", "port", str(http_port)])
            _run(["gsettings", "set", "org.gnome.system.proxy.https", "host", "127.0.0.1"])
            _run(["gsettings", "set", "org.gnome.system.proxy.https", "port", str(http_port)])
            _run(["gsettings", "set", "org.gnome.system.proxy.socks", "host", "127.0.0.1"])
            _run(["gsettings", "set", "org.gnome.system.proxy.socks", "port", str(socks_port)])
        else:
            _run(["gsettings", "set", "org.gnome.system.proxy", "mode", "none"])
        return True, f"gnome:{'on' if enable else 'off'}"

    if de == "kde":
        kwrite = shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")
        if kwrite:
            if enable:
                _run([kwrite, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "ProxyType", "1"])
                _run([kwrite, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "httpProxy", f"http://127.0.0.1:{http_port}"])
                _run([kwrite, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "httpsProxy", f"http://127.0.0.1:{http_port}"])
                _run([kwrite, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "socksProxy", f"socks://127.0.0.1:{socks_port}"])
            else:
                _run([kwrite, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "ProxyType", "0"])
            return True, f"kde:{'on' if enable else 'off'}"

    return True, f"generic:{'on' if enable else 'off'}"


def set_kill_switch(enable: bool) -> tuple[bool, str]:
    """Enable or disable nftables kill switch (blocks non-tunnel traffic)."""
    if not shutil.which("nft"):
        return False, "nftables (nft) not found. Install with: sudo pacman -S nftables"

    prefix = [] if os.geteuid() == 0 else (["pkexec"] if shutil.which("pkexec") else [])
    if os.geteuid() != 0 and not prefix:
        return False, "Root privileges or pkexec required for Kill Switch"

    if enable:
        rules = (
            "table inet nfvpn_ks { "
            "chain output { type filter hook output priority 0; policy drop; "
            "oifname \"lo\" accept; "
            "oifname \"nfvpn0\" accept; "
            "ip daddr 127.0.0.0/8 accept; "
            "ip daddr 192.168.0.0/16 accept; "
            "ip daddr 10.0.0.0/8 accept; "
            "ct state established,related accept; "
            "} }"
        )
        rc, out = _run(prefix + ["nft", rules])
        return rc == 0, out
    else:
        rc, out = _run(prefix + ["nft", "delete", "table", "inet", "nfvpn_ks"])
        return rc == 0 or "No such file" in out, out


def get_autostart() -> bool:
    return os.path.isfile(AUTOSTART_FILE)


def set_autostart(enable: bool) -> bool:
    if enable:
        os.makedirs(AUTOSTART_DIR, exist_ok=True)
        with open(AUTOSTART_FILE, "w", encoding="utf-8") as f:
            f.write(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=NF VPN\n"
                "Exec=nf-vpn\n"
                "Icon=nf-vpn\n"
                "Terminal=false\n"
                "X-GNOME-Autostart-enabled=true\n"
            )
        return True
    if os.path.isfile(AUTOSTART_FILE):
        os.remove(AUTOSTART_FILE)
    return True
