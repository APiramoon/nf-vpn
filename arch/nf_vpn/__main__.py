"""Entry point for NF VPN on Arch Linux."""

import argparse
import shutil
import signal
import subprocess
import sys
import time

from . import __app_name__, __version__
from .server import start_server


def _open_webkit_window(url: str) -> bool:
    try:
        import gi  # type: ignore
        gi.require_version("Gtk", "3.0")
        try:
            gi.require_version("WebKit2", "4.1")
        except ValueError:
            gi.require_version("WebKit2", "4.0")
        from gi.repository import Gtk, WebKit2  # type: ignore
    except Exception:
        return False

    win = Gtk.Window(title=__app_name__)
    win.set_default_size(430, 780)
    win.connect("destroy", Gtk.main_quit)
    webview = WebKit2.WebView()
    webview.load_uri(url)
    win.add(webview)
    win.show_all()
    Gtk.main()
    return True


def _open_browser_app(url: str):
    for browser in ("chromium", "google-chrome-stable", "microsoft-edge-stable", "brave"):
        exe = shutil.which(browser)
        if exe:
            subprocess.Popen([exe, f"--app={url}", "--window-size=430,780"])
            return
    if shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", url])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nf-vpn", description="NF VPN for Arch Linux")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--port", type=int, default=0, help="Local UI HTTP port (default: random)")
    parser.add_argument("--server", default="", help="Backend server URL (e.g. https://example.com:8443)")
    parser.add_argument("--headless", action="store_true", help="Run without opening a GUI window")
    args = parser.parse_args(argv)

    server, port, bridge = start_server("127.0.0.1", args.port)
    if args.server:
        bridge.srv_base = args.server.rstrip("/")
    url = f"http://127.0.0.1:{port}/"
    print(f"NF VPN listening on {url}", flush=True)

    def _cleanup(*_):
        bridge.xray.stop()
        server.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, _cleanup)
    signal.signal(signal.SIGTERM, _cleanup)

    if not args.headless:
        if _open_webkit_window(url):
            _cleanup()
            return 0
        _open_browser_app(url)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        _cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
