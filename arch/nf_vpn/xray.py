"""Xray-core process and configuration manager for Arch Linux."""

import base64
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from urllib.parse import parse_qs, unquote, urlparse


def find_xray_binary() -> str:
    """Locate the xray binary on Arch Linux."""
    for candidate in (
        os.environ.get("NF_VPN_XRAY", ""),
        shutil.which("xray") or "",
        "/usr/bin/xray",
        "/usr/local/bin/xray",
    ):
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return ""


def _b64_decode(data: str) -> str:
    pad = (-len(data)) % 4
    return base64.urlsafe_b64decode(data + ("=" * pad)).decode("utf-8", errors="replace")


def parse_proxy_uri(uri: str) -> dict:
    """Parse vless://, vmess://, trojan://, or ss:// into an Xray outbound dict."""
    uri = uri.strip()
    if uri.startswith("{"):
        cfg = json.loads(uri)
        if "outbounds" in cfg and cfg["outbounds"]:
            return cfg["outbounds"][0]
        return cfg

    if uri.startswith("vmess://"):
        raw = _b64_decode(uri[len("vmess://"):].strip())
        v = json.loads(raw)
        net = v.get("net", "tcp")
        tls = v.get("tls", "")
        outbound = {
            "protocol": "vmess",
            "settings": {
                "vnext": [{
                    "address": v["add"],
                    "port": int(v["port"]),
                    "users": [{
                        "id": v["id"],
                        "alterId": int(v.get("aid", 0)),
                        "security": v.get("scy", "auto"),
                    }],
                }]
            },
            "streamSettings": _build_stream_settings(
                net=net,
                security=tls,
                sni=v.get("sni", "") or v.get("host", ""),
                host=v.get("host", ""),
                path=v.get("path", "/"),
                fp=v.get("fp", ""),
            ),
        }
        return outbound

    parsed = urlparse(uri)
    scheme = parsed.scheme.lower()
    qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}
    host = parsed.hostname or ""
    port = parsed.port or 443
    user = unquote(parsed.username or "")

    if scheme == "vless":
        return {
            "protocol": "vless",
            "settings": {
                "vnext": [{
                    "address": host,
                    "port": port,
                    "users": [{
                        "id": user,
                        "encryption": qs.get("encryption", "none"),
                        "flow": qs.get("flow", ""),
                    }],
                }]
            },
            "streamSettings": _build_stream_settings(
                net=qs.get("type", "tcp"),
                security=qs.get("security", "none"),
                sni=qs.get("sni", ""),
                host=qs.get("host", ""),
                path=qs.get("path", "/"),
                fp=qs.get("fp", ""),
                pbk=qs.get("pbk", ""),
                sid=qs.get("sid", ""),
            ),
        }

    if scheme == "trojan":
        return {
            "protocol": "trojan",
            "settings": {
                "servers": [{
                    "address": host,
                    "port": port,
                    "password": user,
                }]
            },
            "streamSettings": _build_stream_settings(
                net=qs.get("type", "tcp"),
                security=qs.get("security", "tls"),
                sni=qs.get("sni", host),
                host=qs.get("host", ""),
                path=qs.get("path", "/"),
                fp=qs.get("fp", ""),
            ),
        }

    if scheme == "ss":
        if parsed.password:
            method, password = user, unquote(parsed.password)
        else:
            decoded = _b64_decode(user)
            method, _, password = decoded.partition(":")
        return {
            "protocol": "shadowsocks",
            "settings": {
                "servers": [{
                    "address": host,
                    "port": port,
                    "method": method,
                    "password": password,
                }]
            },
        }

    raise ValueError(f"Unsupported URI scheme: {scheme}")


def _build_stream_settings(
    net: str = "tcp",
    security: str = "none",
    sni: str = "",
    host: str = "",
    path: str = "/",
    fp: str = "",
    pbk: str = "",
    sid: str = "",
) -> dict:
    ss: dict = {"network": net}
    if security == "tls":
        ss["security"] = "tls"
        tls_cfg: dict = {}
        if sni:
            tls_cfg["serverName"] = sni
        if fp:
            tls_cfg["fingerprint"] = fp
        ss["tlsSettings"] = tls_cfg
    elif security == "reality":
        ss["security"] = "reality"
        ss["realitySettings"] = {
            "serverName": sni,
            "fingerprint": fp or "chrome",
            "publicKey": pbk,
            "shortId": sid,
        }
    else:
        ss["security"] = "none"

    if net == "ws":
        ws_cfg: dict = {"path": path or "/"}
        if host:
            ws_cfg["headers"] = {"Host": host}
        ss["wsSettings"] = ws_cfg
    elif net == "grpc":
        ss["grpcSettings"] = {"serviceName": path.lstrip("/")}
    elif net == "httpupgrade":
        hu_cfg: dict = {"path": path or "/"}
        if host:
            hu_cfg["host"] = host
        ss["httpupgradeSettings"] = hu_cfg

    return ss


def build_xray_config(
    uri_or_json: str,
    socks_port: int = 10808,
    http_port: int = 10809,
    tun_mode: bool = False,
) -> dict:
    """Build a complete Xray-core JSON configuration."""
    outbound = parse_proxy_uri(uri_or_json)
    outbound["tag"] = "proxy"

    inbounds = [
        {
            "tag": "socks-in",
            "port": socks_port,
            "listen": "127.0.0.1",
            "protocol": "socks",
            "settings": {"auth": "noauth", "udp": True},
            "sniffing": {"enabled": True, "destOverride": ["http", "tls"]},
        },
        {
            "tag": "http-in",
            "port": http_port,
            "listen": "127.0.0.1",
            "protocol": "http",
            "sniffing": {"enabled": True, "destOverride": ["http", "tls"]},
        },
    ]

    if tun_mode:
        inbounds.append({
            "tag": "tun-in",
            "port": 0,
            "protocol": "tun",
            "settings": {
                "name": "nfvpn0",
                "MTU": 1500,
                "userLevel": 0,
            },
            "sniffing": {"enabled": True, "destOverride": ["http", "tls"]},
        })

    return {
        "log": {"loglevel": "warning"},
        "inbounds": inbounds,
        "outbounds": [
            outbound,
            {"tag": "direct", "protocol": "freedom"},
            {"tag": "block", "protocol": "blackhole"},
        ],
        "routing": {
            "domainStrategy": "IPIfNonMatch",
            "rules": [
                {
                    "type": "field",
                    "ip": ["geoip:private"],
                    "outboundTag": "direct",
                },
            ],
        },
    }


class XrayRunner:
    """Manages the Xray-core child process."""

    def __init__(self):
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._cfg_file: str | None = None
        self._logs: list[str] = []
        self.connected = False
        self.start_time = 0.0

    def start(self, config: dict) -> tuple[bool, str]:
        self.stop()
        xray_bin = find_xray_binary()
        if not xray_bin:
            return False, "xray binary not found. Install it with: sudo pacman -S xray"

        fd, path = tempfile.mkstemp(prefix="nfvpn-xray-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
        self._cfg_file = path

        try:
            proc = subprocess.Popen(
                [xray_bin, "run", "-c", path],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except OSError as e:
            return False, f"Failed to start xray: {e}"

        with self._lock:
            self._proc = proc
            self.connected = True
            self.start_time = time.time()

        threading.Thread(target=self._read_logs, args=(proc,), daemon=True).start()
        time.sleep(0.3)
        if proc.poll() is not None:
            self.connected = False
            return False, f"xray exited immediately (code {proc.returncode}): {self.get_logs()}"
        return True, ""

    def stop(self):
        with self._lock:
            proc = self._proc
            self._proc = None
            self.connected = False
            cfg_file = self._cfg_file
            self._cfg_file = None

        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()

        if cfg_file and os.path.exists(cfg_file):
            try:
                os.remove(cfg_file)
            except OSError:
                pass

    def _read_logs(self, proc: subprocess.Popen):
        if not proc.stdout:
            return
        for line in proc.stdout:
            line = line.rstrip("\n")
            if line:
                with self._lock:
                    self._logs.append(line)
                    if len(self._logs) > 500:
                        self._logs = self._logs[-500:]

    def get_logs(self) -> str:
        with self._lock:
            return "\n".join(self._logs)


def tcp_ping(host: str, port: int, timeout: float = 3.0) -> int:
    """Measure TCP connect latency in milliseconds, or -1 on failure."""
    t0 = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return max(1, int((time.monotonic() - t0) * 1000))
    except OSError:
        return -1
