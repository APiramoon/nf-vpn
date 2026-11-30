"""Settings for the app's clean-IP scanner (Cloudflare / Fastly).

The ranges are the providers' official public IPv4 lists (Cloudflare: cloudflare.com/ips-v4, Fastly:
api.fastly.com/public-ip-list). They live on the server so they can be updated without a new app version.
The Fastly test uses the app's own configs (the ones whose address is the clean-IP domain); the Cloudflare
test config is set by the admin in the bot. The config itself is never shown to users.
"""
import ipaddress
import re

import db

CLOUDFLARE = ["173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18",
              "108.162.192.0/18", "190.93.240.0/20", "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17",
              "162.158.0.0/15", "104.16.0.0/13", "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22"]
FASTLY = ["23.235.32.0/20", "43.249.72.0/22", "90.98.0.0/17", "90.98.128.0/18", "103.244.50.0/24", "103.245.222.0/23",
          "103.245.224.0/24", "104.156.80.0/20", "140.248.64.0/18", "140.248.128.0/17", "146.75.0.0/17", "151.101.0.0/16",
          "157.52.64.0/18", "167.82.0.0/17", "167.82.128.0/20", "167.82.160.0/20", "167.82.224.0/20", "172.111.64.0/18",
          "185.31.16.0/22", "199.27.72.0/21", "199.232.0.0/16"]
LINK_RE = re.compile(r"^(vless|vmess|trojan|ss)://\S+$", re.I)
DOMAIN_RE = re.compile(r"^(?=.{3,253}$)([a-z0-9-]+\.)+[a-z]{2,}$", re.I)


def cf_config():
    return db.get_setting("scan_cf", "") or ""


def domain():
    return (db.get_setting("scan_dom", "") or "ipfast.com").lower()


def count():
    try:
        return max(1, min(10, int(db.get_setting("scan_n", "5") or 5)))
    except ValueError:
        return 5


def set_cf(link):
    link = (link or "").strip()
    if not LINK_RE.match(link):
        raise ValueError("link")
    db.set_setting("scan_cf", link)


def set_domain(d):
    d = (d or "").strip().lower()
    if not DOMAIN_RE.match(d):
        raise ValueError("domain")
    db.set_setting("scan_dom", d)


def set_count(n):
    n = int(str(n).strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")))
    if not 1 <= n <= 10:
        raise ValueError("count")
    db.set_setting("scan_n", str(n))


def app_info():
    return {"cf": cf_config(), "dom": domain(), "n": count(), "cfr": CLOUDFLARE, "fsr": FASTLY}


ISP_FA = {44244: "ایرانسل", 197207: "همراه اول", 57218: "رایتل", 58224: "مخابرات", 31549: "شاتل", 16322: "پارس آنلاین",
          43754: "آسیاتک", 12880: "زیرساخت"}
KIND_FA = {"fastly": "⚡ فستلی", "cf": "☁️ کلودفلر"}
_NETS = {"fastly": [ipaddress.ip_network(r) for r in FASTLY], "cf": [ipaddress.ip_network(r) for r in CLOUDFLARE]}


def isp_name(asn, given=""):
    return ISP_FA.get(int(asn or 0)) or (given or "").strip()[:40] or ("AS%d" % asn if asn else "نامشخص")


def valid_ip(kind, ip):
    """Only real addresses of that provider are accepted (no junk in other people's suggestions)."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.version == 4 and any(a in n for n in _NETS.get(kind, []))


def clean_report(device, js):
    """Validates an app report. Returns (kind, asn, isp, note, rows) or raises ValueError."""
    kind = js.get("kind")
    if kind not in _NETS:
        raise ValueError("kind")
    try:
        asn = max(0, min(10 ** 7, int(js.get("asn") or 0)))
    except (TypeError, ValueError):
        asn = 0
    rows = []
    for it in (js.get("ips") or [])[:15]:
        try:
            ip, ping = str(it[0]), int(it[1])
            jit = int(it[2]) if len(it) > 2 else 0
            loss = int(it[3]) if len(it) > 3 else 0
        except (TypeError, ValueError, IndexError):
            continue
        if valid_ip(kind, ip) and 0 < ping < 10000 and ip not in [r[0] for r in rows]:
            rows.append((ip, ping, max(0, min(5000, jit)), max(0, min(100, loss))))
    if not rows:
        raise ValueError("ips")
    note = re.sub(r"[<>\n\r]", " ", str(js.get("note") or ""))[:60].strip()
    return kind, asn, isp_name(asn, str(js.get("isp") or "")), note, rows
