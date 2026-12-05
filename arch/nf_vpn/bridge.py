"""AppBridge implementation for NF VPN on Arch Linux (matching Windows/Android bridge)."""

import hashlib
import json
import os
import re
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

from . import __version__
from .sysproxy import get_autostart, set_autostart, set_kill_switch, set_system_proxy
from .xray import XrayRunner, build_xray_config, tcp_ping

STATE_DIR = os.path.expanduser("~/.config/nf-vpn")
CONFIG_FILE = os.path.join(STATE_DIR, "config.json")
IMG_DIR = os.path.join(STATE_DIR, "img")

DEFAULT_SRV_BASE = os.environ.get("NF_VPN_SERVER", "https://nufilter.xyz")


class Bridge:
    def __init__(self, emit_js: Callable[[str], None]):
        self.emit_js = emit_js
        self.xray = XrayRunner()
        self.logs: list[str] = []
        self.mode = "proxy"  # "proxy" or "tun"
        self.kill_switch = False
        self.socks_port = 10808
        self.http_port = 10809
        self.srv_base = DEFAULT_SRV_BASE
        self.app_config: dict = {
            "platform": "windows",
            "os": "linux",
            "version": __version__,
            "socksPort": self.socks_port,
            "httpPort": self.http_port,
        }
        self._load_state()
        self._ssl_ctx = ssl.create_default_context()
        self._ssl_ctx.check_hostname = False
        self._ssl_ctx.verify_mode = ssl.CERT_NONE

    def _load_state(self):
        os.makedirs(STATE_DIR, exist_ok=True)
        for cfg_path in ("/usr/share/nf-vpn/config.json", CONFIG_FILE):
            if os.path.isfile(cfg_path):
                try:
                    with open(cfg_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if "mode" in data:
                        self.mode = data["mode"]
                    if "kill_switch" in data:
                        self.kill_switch = bool(data["kill_switch"])
                    host = data.get("host", "")
                    port = int(data.get("port", 443) or 443)
                    if host:
                        self.srv_base = f"https://{host}:{port}"
                        self.app_config.update(data)
                        self.app_config["platform"] = "windows"
                except (OSError, json.JSONDecodeError, ValueError):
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

    def get_device_id(self) -> str:
        mid = ""
        for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            if os.path.isfile(p):
                with open(p, "r", encoding="utf-8") as f:
                    mid = f.read().strip()
                break
        raw = f"arch-{mid or os.uname().nodename}"
        return hashlib.sha256(raw.encode()).hexdigest()[:32]

    def _srv_do(self, method: str, path: str, body: bytes | None = None, via_vpn: bool = False) -> tuple[int, bytes]:
        url = self.srv_base.rstrip("/") + path
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "X-Device": self.get_device_id(),
            "User-Agent": f"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 NUFiLTER-Arch/{__version__}",
        }
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        if via_vpn:
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{self.http_port}", "https": f"http://127.0.0.1:{self.http_port}"}),
                urllib.request.HTTPSHandler(context=self._ssl_ctx),
            )
        else:
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}),
                urllib.request.HTTPSHandler(context=self._ssl_ctx),
            )
        try:
            with opener.open(req, timeout=30) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def call(self, method: str, args: list) -> str:
        s = lambda i: str(args[i]) if i < len(args) and args[i] is not None else ""
        n = lambda i: int(args[i]) if i < len(args) and args[i] is not None else 0

        if method == "getConfig":
            return json.dumps(self.app_config)

        if method == "getDevice":
            return self.get_device_id()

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

        if method == "request":
            req_id, http_method, path, body = s(0), s(1), s(2), s(3)
            threading.Thread(target=self._do_request, args=(req_id, http_method, path, body), daemon=True).start()
            return ""

        if method == "loadImg":
            img_id, url = s(0), s(1)
            threading.Thread(target=self._do_load_img, args=(img_id, url), daemon=True).start()
            return ""

        if method == "tcpPing":
            host, port, cb_id = s(0), n(1), s(2)
            threading.Thread(target=self._do_tcp_ping, args=(host, port, cb_id), daemon=True).start()
            return ""

        if method == "pingConfig":
            cb_id, uri = s(0), s(1)
            threading.Thread(target=self._do_ping_config, args=(cb_id, uri), daemon=True).start()
            return ""

        if method == "connect":
            uri = s(0)
            threading.Thread(target=self._do_connect, args=(uri,), daemon=True).start()
            return ""

        if method == "disconnect":
            threading.Thread(target=self._do_disconnect, daemon=True).start()
            return ""

        if method == "winGet":
            return json.dumps({
                "mode": self.mode,
                "killSwitch": self.kill_switch,
                "autostart": get_autostart(),
                "socksPort": self.socks_port,
                "httpPort": self.http_port,
            })

        if method == "winSet":
            key, val = s(0), s(1)
            if key == "mode" and val in ("proxy", "tun"):
                self.mode = val
                self._save_state()
            elif key == "killSwitch":
                enable = val.lower() in ("1", "true", "yes")
                ok, _ = set_kill_switch(enable)
                if ok:
                    self.kill_switch = enable
                    self._save_state()
            elif key == "autostart":
                set_autostart(val.lower() in ("1", "true", "yes"))
            return "ok"

        if method == "copy":
            text = s(0)
            for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]):
                try:
                    subprocess.run(cmd, input=text, text=True, timeout=2, check=True)
                    break
                except Exception:
                    continue
            return ""

        if method == "openUrl":
            url = s(0)
            if url.startswith(("http://", "https://")):
                subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return ""

        if method == "fetchSub":
            cb_id, url = s(0), s(1)
            threading.Thread(target=self._do_fetch_sub, args=(cb_id, url), daemon=True).start()
            return ""

        if method == "ispInfo":
            cb_id = s(0)
            threading.Thread(target=self._do_isp_info, args=(cb_id,), daemon=True).start()
            return ""

        if method == "ipNow":
            cb_id = s(0)
            threading.Thread(target=self._do_isp_info, args=(cb_id,), daemon=True).start()
            return ""

        return ""

    def _do_request(self, req_id: str, http_method: str, path: str, body: str):
        if path == "/free/api/config":
            body = body.replace('"platform":"android"', '"platform":"windows"')
        raw_body = body.encode("utf-8") if body and http_method.upper() != "GET" else None
        try:
            code, data = self._srv_do(http_method.upper(), path, raw_body, via_vpn=False)
            text = data.decode("utf-8", errors="replace") or "{}"
        except Exception as e:
            self._log(f"request {path} failed: {e}")
            if self.xray.connected:
                try:
                    code, data = self._srv_do(http_method.upper(), path, raw_body, via_vpn=True)
                    text = data.decode("utf-8", errors="replace") or "{}"
                except Exception as e2:
                    code = 0
                    text = json.dumps({"error": "ارتباط با سرور برقرار نشد", "detail": str(e2)})
            else:
                code = 0
                text = json.dumps({"error": "ارتباط با سرور برقرار نشد", "detail": str(e)})
        self.emit_js(f"window.__bridgeResp({json.dumps(req_id)},{code},{json.dumps(text)})")

    def _do_load_img(self, img_id: str, url: str):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": f"NF-VPN-Arch/{__version__}"})
            opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=self._ssl_ctx))
            with opener.open(req, timeout=15) as resp:
                data = resp.read()
            import base64
            b64 = base64.b64encode(data).decode("ascii")
            self.emit_js(f"window.__onImg && window.__onImg({json.dumps(img_id)}, 'data:image/png;base64,{b64}')")
        except Exception:
            self.emit_js(f"window.__onImg && window.__onImg({json.dumps(img_id)}, '')")

    def _do_tcp_ping(self, host: str, port: int, cb_id: str):
        ms = tcp_ping(host, port)
        self.emit_js(f"window.__onTcpPing && window.__onTcpPing({json.dumps(cb_id)}, {ms});")

    def _do_ping_config(self, cb_id: str, uri: str):
        m = re.search(r"@([^:/?#]+):(\d+)", uri)
        if m:
            ms = tcp_ping(m.group(1), int(m.group(2)))
        else:
            ms = -1
        self.emit_js(f"window.__onPing && window.__onPing({json.dumps(cb_id)}, {ms});")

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
                self.emit_js(f"window.__onState && window.__onState(false, {json.dumps(err)});")
                return
            if self.mode == "proxy":
                set_system_proxy(True, self.socks_port, self.http_port)
            self._log("Connected")
            self.emit_js("window.__onState && window.__onState(true, '');")
        except Exception as e:
            self._log(f"Connect error: {e}")
            self.emit_js(f"window.__onState && window.__onState(false, {json.dumps(str(e))});")

    def _do_disconnect(self):
        self.xray.stop()
        if self.mode == "proxy":
            set_system_proxy(False)
        self._log("Disconnected")
        self.emit_js("window.__onState && window.__onState(false, '');")

    def _do_fetch_sub(self, cb_id: str, url: str):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": f"NF-VPN-Arch/{__version__}"})
            opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=self._ssl_ctx))
            with opener.open(req, timeout=15) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            self.emit_js(f"window.__onSub && window.__onSub({json.dumps(cb_id)}, {json.dumps(body)});")
        except Exception as e:
            self.emit_js(f"window.__onSub && window.__onSub({json.dumps(cb_id)}, '');")
            self._log(f"fetchSub error: {e}")

    def _do_isp_info(self, cb_id: str):
        try:
            req = urllib.request.Request("https://ipinfo.io/json", headers={"User-Agent": f"NF-VPN-Arch/{__version__}"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            self.emit_js(f"window.__onIsp && window.__onIsp({json.dumps(cb_id)}, {json.dumps(body)});")
        except Exception:
            self.emit_js(f"window.__onIsp && window.__onIsp({json.dumps(cb_id)}, '{{}}');")
