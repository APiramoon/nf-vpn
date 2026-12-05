"""Local HTTP server for NF VPN Arch Linux."""

import json
import mimetypes
import os
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .bridge import Bridge

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))


def _find_asset(rel_path: str) -> str:
    for base in (HERE, "/usr/share/nf-vpn", REPO_ROOT):
        p = os.path.join(base, rel_path)
        if os.path.exists(p):
            return p
    return ""


class EventHub:
    def __init__(self):
        self._lock = threading.Lock()
        self._clients: list[queue.Queue[str]] = []

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=256)
        with self._lock:
            self._clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]):
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)

    def emit(self, js_code: str):
        with self._lock:
            for q in list(self._clients):
                try:
                    q.put_nowait(js_code)
                except queue.Full:
                    pass


def make_handler(hub: EventHub, bridge: Bridge):
    shim_path = os.path.join(HERE, "shim.js")
    with open(shim_path, "r", encoding="utf-8") as f:
        shim_js = f.read()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                ui_path = _find_asset("vpnui.html")
                if not ui_path:
                    self.send_error(404, "vpnui.html not found")
                    return
                with open(ui_path, "r", encoding="utf-8") as f:
                    html = f.read()
                inject = f"<script>{shim_js}</script>"
                if "<head>" in html:
                    html = html.replace("<head>", "<head>" + inject, 1)
                else:
                    html = inject + html
                data = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if path == "/__nf/ev" or path == "/events":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                q = hub.subscribe()
                try:
                    self.wfile.write(b"retry: 1000\n\n")
                    self.wfile.flush()
                    while True:
                        try:
                            code = q.get(timeout=15)
                            payload = f"data: {json.dumps(code)}\n\n".encode("utf-8")
                            self.wfile.write(payload)
                            self.wfile.flush()
                        except queue.Empty:
                            self.wfile.write(b": k\n\n")
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    hub.unsubscribe(q)
                return

            if path.startswith("/appfonts/"):
                rel = path.lstrip("/")
                fp = _find_asset(rel)
                if fp and os.path.isfile(fp):
                    ctype, _ = mimetypes.guess_type(fp)
                    with open(fp, "rb") as f:
                        data = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", ctype or "application/octet-stream")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return

            self.send_error(404)

        def do_POST(self):
            if self.path.startswith("/__nf/b/"):
                method = self.path[len("/__nf/b/"):]
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                try:
                    args = json.loads(raw.decode("utf-8"))
                    if not isinstance(args, list):
                        args = []
                    res = bridge.call(method, args)
                except Exception as e:
                    res = json.dumps({"error": str(e)})
                data = res.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if self.path == "/bridge":
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                try:
                    req = json.loads(raw.decode("utf-8"))
                    res = bridge.call(req.get("method", ""), req.get("args", []))
                except Exception as e:
                    res = json.dumps({"error": str(e)})
                data = res.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self.send_error(404)

    return Handler


def start_server(host: str = "127.0.0.1", port: int = 0) -> tuple[ThreadingHTTPServer, int, Bridge]:
    hub = EventHub()
    bridge = Bridge(hub.emit)
    server = ThreadingHTTPServer((host, port), make_handler(hub, bridge))
    actual_port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, actual_port, bridge
