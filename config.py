"""Settings from /opt/freevpn_bot/.env (KEY=value lines). Only the Python standard library is used in this bot."""
import os

import httpc  # noqa: F401  (switches all connections to IPv4)

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_env(path):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            os.environ.setdefault(k.strip(), v)


_load_env(os.path.join(HERE, ".env"))


def _get(k, d=""):
    return os.getenv(k, d).strip()


BOT_TOKEN = _get("BOT_TOKEN")
ADMIN_IDS = {int(x) for x in _get("ADMIN_IDS").replace(" ", "").split(",") if x.lstrip("-").isdigit()}

# the Marzban panel the free configs are made on (a sudo admin)
FREE_PANEL_URL = _get("FREE_PANEL_URL", "").split("#")[0].rstrip("/")
if FREE_PANEL_URL.endswith("/dashboard"):
    FREE_PANEL_URL = FREE_PANEL_URL[:-len("/dashboard")]
FREE_PANEL_USERNAME = _get("FREE_PANEL_USERNAME")
FREE_PANEL_PASSWORD = _get("FREE_PANEL_PASSWORD")
FREE_ADMIN = _get("FREE_ADMIN", "free-app")
# SHA-256 of the panel servers' TLS certificate; added to every config as pcs / pinnedPeerCertSha256
FREE_PCS = _get("FREE_PCS", "cd6e838b9bfe31cab8b3d5c858b0d6223fe84ece236c1fdb281be93c302e1e6e")  # every free user is put under this (non-sudo) admin

# this bot's own HTTPS server: the app, the iPhone mini app and the sub links all use it.
# PUBLIC_HOST is a domain of yours (not the panel's) pointing at this server, e.g. free.example.com
PUBLIC_HOST = _get("PUBLIC_HOST")
_port = _get("PORT", "2096")
PORT = int(_port) if _port.isdigit() else 2096  # Cloudflare also proxies 2053 2083 2087 2096 8443

APP_NAME = _get("APP_NAME", "NF VPN")
APP_PACKAGE = _get("APP_PACKAGE", "com.nufilter.vpn")
CHANNEL_ID = _get("CHANNEL_ID", "@NUFiLTER")  # where "post APK to channel" sends it (the bot must be admin there)
CHANNEL_URL = _get("CHANNEL_URL", "https://t.me/NUFiLTER")
SUPPORT_URL = _get("SUPPORT_URL", "https://t.me/ruyaii")

DATA_DIR = _get("DATA_DIR", os.path.join(HERE, "data"))
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "bot.db")
CERT_PATH = os.path.join(DATA_DIR, "server.pem")
KEY_PATH = os.path.join(DATA_DIR, "server.key")
KEYSTORE = os.path.join(DATA_DIR, "release.keystore")
ANDROID_SDK = _get("ANDROID_SDK", "/opt/android-sdk")


def public_base():
    return f"https://{PUBLIC_HOST}:{PORT}" if PUBLIC_HOST else ""
