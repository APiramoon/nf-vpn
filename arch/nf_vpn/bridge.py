"""AppBridge implementation for NF VPN on Arch Linux."""

import hashlib
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from typing import Callable

from . import __version__
from .sysproxy import get_autostart, set_autostart, set_kill_switch, set_system_proxy
from .xray import XrayRunner, build_xray_config, tcp_ping

STATE_DIR = os.path.expanduser("~/.config/nf-vpn")
CONFIG_FILE = os.path.join(STATE_DIR, "config.json")


class Bridge:
    def __init__(self, emit_js: Callable[[str], None]):
        self.emit_js = emit_js
        self.xray = XrayRunner()
        self.logs: list[str] = []
        self.mode = "proxy"  # "proxy" or "tun"
        self.kill_switch = False
        self.socks_port = 10808
        self.http_port = 10809
        self._load_state()

    def _load_state(self):
        os.makedirs(STATE_DIR, exist_ok=True)
        if os.path.isfile(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.mode = data.get("mode", "proxy")
                self.kill_switch = bool(data.get("kill_switch", False))
            except (OSError, json.JSONDecodeError):
                pass

    def _save_state(self):
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({"mode": self.mode, "kill_switch": self.kill_switch}, f, indent=2)

    def _log(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        self.logs.append(f"[{ts}] {msg}")
        if len(self.logs) > 500:
            self.logs = self.logs[-500:]

    def call(self, method: str, args: list) -> str:
        s = lambda i: str(args[i]) if i < len(args) and args[i] is not None else ""
        n = lambda i: int(args[i]) if i < len(args) and args[i] is not None else 0

        if method == "getConfig":
            return json.dumps({
                "platform": "arch",
                "os": "linux",
                "version": __version__,
                "socksPort": self.socks_port,
                "httpPort": self.http_port,
            })

        if method == "getDevice":
            mid = ""
            for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
                if os.path.isfile(p):
                    with open(p, "r", encoding="utf-8") as f:
                        mid = f.read().strip()
                    break
            raw = f"arch-{mid or os.uname().nodename}"
            return hashlib.sha256(raw.encode()).hexdigest()[:32]

        if method == "getLegacyDevice":
            return ""

        if method == "getState":
            return json.dumps({
                "connected": self.xray.connected,
                "mode": self.mode,
                "killSwitch": self.kill_switch,
                "uptime": int(time.time() - self.xray.start_time) if self.xray.connected else 0,
            })

        if method == "getTraffic":
            return json.dumps({"up": 0, "down": 0, "upSpeed": 0, "downSpeed": 0})

        if method == "getLog":
            out = "\n".join(self.logs)
            xlog = self.xray.get_logs()
            if xlog:
                out += "\n----- xray -----\n" + xlog
            return out

        if method == "log":
            self._log(s(0)[:400])
            return ""

        if method == "tcpPing":
            host, port, cb_id = s(0), n(1), s(2)
            threading.Thread(target=self._do_tcp_ping, args=(host, port, cb_id), daemon=True).start()
            return ""

        if method == "connect":
            uri = s(0)
            threading.Thread(target=self._do_connect, args=(uri,), daemon=True).start()
            return ""

        if method == "disconnect":
            threading.Thread(target=self._do_disconnect, daemon=True).start()
            return ""

        if method == "getMode":
            return self.mode

        if method == "setMode":
            mode = s(0)
            if mode in ("proxy", "tun"):
                self.mode = mode
                self._save_state()
                self._log(f"Mode set to {mode}")
            return self.mode

        if method == "getKillSwitch":
            return "true" if self.kill_switch else "false"

        if method == "setKillSwitch":
            enable = s(0).lower() in ("1", "true", "yes")
            ok, msg = set_kill_switch(enable)
            if ok:
                self.kill_switch = enable
                self._save_state()
            self._log(f"Kill switch {'on' if enable else 'off'}: {ok} {msg}")
            return json.dumps({"ok": ok, "message": msg})

        if method == "getAutostart":
            return "true" if get_autostart() else "false"

        if method == "setAutostart":
            enable = s(0).lower() in ("1", "true", "yes")
            set_autostart(enable)
            return "true" if enable else "false"

        if method == "openUrl":
            url = s(0)
            if url.startswith(("http://", "https://")):
                subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return ""

        if method == "fetchSub":
            url, cb_id = s(0), s(1)
            threading.Thread(target=self._do_fetch_sub, args=(url, cb_id), daemon=True).start()
            return ""

        if method == "ispInfo":
            cb_id = s(0)
            threading.Thread(target=self._do_isp_info, args=(cb_id,), daemon=True).start()
            return ""

        return ""

    def _do_tcp_ping(self, host: str, port: int, cb_id: str):
        ms = tcp_ping(host, port)
        self.emit_js(f"window._nfCb && window._nfCb({json.dumps(cb_id)}, {ms});")

    def _do_connect(self, uri: str):
        try:
            cfg = build_xray_config(
                uri,
                socks_port=self.socks_port,
                http_port=self.http_port,
                tun_mode=(self.mode == "tun"),
            )
            ok, err = self.xray.start(cfg)
            if not ok:
                self._log(f"Connect failed: {err}")
                self.emit_js(f"window._nfState && window._nfState(false, {json.dumps(err)});")
                return
            if self.mode == "proxy":
                set_system_proxy(True, self.socks_port, self.http_port)
            self._log("Connected")
            self.emit_js("window._nfState && window._nfState(true, '');")
        except Exception as e:
            self._log(f"Connect error: {e}")
            self.emit_js(f"window._nfState && window._nfState(false, {json.dumps(str(e))});")

    def _do_disconnect(self):
        self.xray.stop()
        if self.mode == "proxy":
            set_system_proxy(False)
        self._log("Disconnected")
        self.emit_js("window._nfState && window._nfState(false, '');")

    def _do_fetch_sub(self, url: str, cb_id: str):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": f"NF-VPN-Arch/{__version__}"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            self.emit_js(f"window._nfCb && window._nfCb({json.dumps(cb_id)}, {json.dumps(body)});")
        except Exception as e:
            self.emit_js(f"window._nfCb && window._nfCb({json.dumps(cb_id)}, '');")
            self._log(f"fetchSub error: {e}")

    def _do_isp_info(self, cb_id: str):
        try:
            req = urllib.request.Request("https://ipinfo.io/json", headers={"User-Agent": f"NF-VPN-Arch/{__version__}"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            self.emit_js(f"window._nfCb && window._nfCb({json.dumps(cb_id)}, {json.dumps(body)});")
        except Exception:
            self.emit_js(f"window._nfCb && window._nfCb({json.dumps(cb_id)}, '{{}}');")
