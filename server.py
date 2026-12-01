"""The bot's own HTTPS server (standard library only).

  POST /free/api/config   Android app: {device} -> configs + quota
  GET  /s/<token>         private subscription link (panel domain hidden)
  GET  /ios/              iPhone Telegram mini app
  POST /ios/api/free      mini app data (Telegram initData checked)
  GET  /apk               latest Android APK
  GET  /health            "ok"
"""
import asyncio
import hashlib
import hmac
import json
import logging
import os
import ssl
import time
from urllib.parse import parse_qsl, unquote

import re

import config as C
import db
import freevpn
import subproxy

MAX_BODY = 64 * 1024
REASONS = {200: "OK", 400: "Bad Request", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed", 413: "Too Large",
           429: "Too Many Requests", 500: "Server Error", 502: "Bad Gateway", 503: "Unavailable"}
_hits = {}  # ip -> [window start, count]  (simple flood guard)


def _flood(ip, limit=600):
    now = time.time()
    w = _hits.get(ip)
    if not w or now - w[0] > 60:
        _hits[ip] = [now, 1]
        if len(_hits) > 20000:
            _hits.clear()
        return False
    w[1] += 1
    return w[1] > limit


def verify_init_data(init_data, bot_token, max_age=86400):
    """Telegram WebApp initData check. Returns the user dict or None."""
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=True))
    except ValueError:
        return None
    got = pairs.pop("hash", "")
    if not got:
        return None
    check = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(hmac.new(secret, check.encode(), hashlib.sha256).hexdigest(), got):
        return None
    try:
        if max_age and time.time() - int(pairs.get("auth_date", "0")) > max_age:
            return None
        user = json.loads(pairs.get("user", "{}"))
        return user if user.get("id") else None
    except (ValueError, TypeError):
        return None


DONATE_KEYS = ("rial", "trx", "usdt_trc20", "ton", "usdt_bep20")
DEFAULT_POPUP = "جهت حمایت از برنامه در کانال تلگرام جوین شوید\nT.me/NUFiLTER"
DEFAULT_UPDATE_TEXT = "جهت ارتقای سرعت و کیفیت ، از منوی کشویی برنامه را اپدیت کنید"


def download_url():
    return db.get_setting("free_download_url", "") or (C.public_base() + "/download" if C.public_base() else "")


DEVICE_RE = re.compile(r"^[A-Za-z0-9_\-]{16,64}$")
on_support = None  # set by bot.py: async fn(device, text, msg_id)
on_cleanips = None  # set by bot.py: async fn(kind, asn, isp, note, rows) — tells the admin about newly found clean IPs


def app_info(device=""):
    """What the app needs for its popups, the update check and the share text."""
    pop = db.get_setting("free_popup")
    return {"support_last": db.support_last_admin(device) if device and DEVICE_RE.match(device) else 0,"popup": DEFAULT_POPUP if pop is None else pop,
            "update": {"vc": int(db.get_setting("vpn_version_code", "0") or 0), "version": db.get_setting("vpn_version", ""),
                       "text": db.get_setting("free_update_text", "") or DEFAULT_UPDATE_TEXT, "path": "/download"},
            "download": download_url(),
            "news": (C.public_base() + "/news") if C.public_base() else "",
            "help": (C.public_base() + "/help") if C.public_base() else "",
            "popimg": __import__("popimg").url(),
            "bgs": __import__("bgs").items(),
            "scan": __import__("scanner").app_info(),
            "vip": {"url": db.get_setting("vip_url", "") or "https://t.me/nufilter_vip_bot", "benefits": db.get_setting("vip_text", "") or ""},
            "donate": {k: db.get_setting("free_don_" + k, "") or "" for k in DONATE_KEYS}}


def _json(code, obj):
    return code, {"Content-Type": "application/json; charset=utf-8"}, json.dumps(obj, ensure_ascii=False).encode()


async def cleanips_api(method, path, headers, body):
    """POST: the app reports the clean IPs a scan found. GET ?kind=&asn=: clean IPs other users on the same operator found."""
    import scanner
    from urllib.parse import parse_qs
    jh = {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"}
    device = headers.get("x-device", "")
    if method == "GET":
        q = {k: v[0] for k, v in parse_qs(path.partition("?")[2]).items()}
        kind = q.get("kind", "")
        if kind not in ("fastly", "cf"):
            return 400, jh, b'{"error":"kind"}'
        try:
            asn = int(q.get("asn") or 0)
        except ValueError:
            asn = 0
        scope, rows = db.clean_suggest(kind, asn, exclude_device=device)
        return 200, jh, json.dumps({"scope": scope, "ips": rows}).encode()
    if method != "POST":
        return 405, jh, b"{}"
    try:
        js = json.loads(body or b"{}")
    except ValueError:
        return 400, jh, b'{"error":"json"}'
    device = str(js.get("device") or device)
    if not DEVICE_RE.match(device) or not db.free_device(device):
        return 403, jh, b'{"error":"device"}'
    if time.time() - db.clean_last(device) < 180:  # one report per phone every 3 minutes
        return 429, jh, b'{"error":"wait"}'
    try:
        kind, asn, isp, note, rows = scanner.clean_report(device, js)
    except ValueError as e:
        return 400, jh, json.dumps({"error": str(e)}).encode()
    db.clean_add(device, kind, asn, isp, note, rows)
    if on_cleanips:
        try:
            await on_cleanips(kind, asn, isp, note, rows)
        except Exception:
            logging.exception("cleanips notify")
    return 200, jh, b'{"ok":true}'


async def support_api(method, headers, body, ip):
    try:
        js = json.loads(body.decode() or "{}") if body else {}
    except ValueError:
        js = {}
    device = str(js.get("device") or headers.get("x-device", ""))
    if not DEVICE_RE.match(device):
        return _json(400, {"error": "دستگاه نامعتبر"})
    if method == "POST" and "text" in js:
        text = str(js.get("text", "")).strip()[:2000]
        if not text:
            return _json(400, {"error": "پیام خالیه"})
        if db.support_recent_count(device, int(time.time()) - 3600) >= 20:
            return _json(429, {"error": "پیام‌هات زیاد شده؛ کمی بعد دوباره بفرست"})
        mid = db.support_add(device, "user", text)
        db.count_inc("support_msg")
        if on_support:
            try:
                await on_support(device, text, mid)
            except Exception:
                logging.exception("support notify")
    try:
        after = int(js.get("after", 0) or 0)
    except (TypeError, ValueError):
        after = 0
    return _json(200, {"messages": db.support_list(device, after)})


def _page(name):
    with open(os.path.join(C.HERE, name), encoding="utf-8") as f:
        return f.read()


async def iphone_api(act, body, ip):
    import iphoneapp
    import webfree
    try:
        js = json.loads(body.decode() or "{}")
        if not isinstance(js, dict):
            js = {}
    except ValueError:
        js = {}
    if act == "login":
        return _json(*iphoneapp.login_start(webfree.BOT_USERNAME))
    if act == "poll":
        return _json(*iphoneapp.poll(str(js.get("code", ""))))
    if act == "logout":
        iphoneapp.logout(str(js.get("session", "")))
        return _json(200, {"ok": True})
    if act == "config":
        tg = iphoneapp.user(str(js.get("session", "")))
        if not tg:
            return _json(401, {"error": "دوباره با تلگرام وارد شو", "login": True})
        db.touch_user(tg)
        code, data = await freevpn.config_for_telegram(tg)
        if isinstance(data, dict):
            data.pop("configs", None)  # the page only needs the links
            info = app_info()
            data.update({k: info[k] for k in ("news", "help", "donate", "popup") if k in info})
            data["support"] = C.SUPPORT_URL
            data["bot"] = webfree.BOT_USERNAME
            data["days"] = freevpn.config_days()
            data["tg"] = tg
        db.count_inc("iphone_open")
        return _json(code, data)
    return _json(404, {"error": "not found"})


async def route(method, path, headers, body, ip):
    """Returns (status, headers, body bytes)."""
    full_path, path = path, path.split("?", 1)[0]
    if method == "GET" and path == "/health":
        return 200, {"Content-Type": "text/plain"}, b"ok"
    if path == "/free/api/config":
        if method != "POST":
            return 405, {}, b""
        try:
            js = json.loads(body.decode() or "{}")
        except ValueError:
            js = {}
        device = str(js.get("device") or headers.get("x-device", ""))
        prev = str(js.get("prev") or "")
        if prev and prev != device and DEVICE_RE.match(prev) and DEVICE_RE.match(device):
            db.device_move(prev, device)  # app update: this phone's quota and tickets now live under the stable id
        if DEVICE_RE.match(device) and not device.startswith("h") and not db.free_device(device):
            # old app versions make a new random id when the app's data is cleared -> a fresh quota every time
            data = {"error": "نسخه‌ی برنامه‌ت قدیمیه؛ لطفاً نسخه‌ی جدید NF VPN رو نصب کن 🙏", "update": True,
                    "download": (C.public_base() + "/download") if C.public_base() else ""}
            return 426, {"Content-Type": "application/json; charset=utf-8"}, json.dumps(data, ensure_ascii=False).encode()
        plat = "windows" if js.get("platform") == "windows" else "android"
        code, data = await freevpn.config_for(device, ip=ip, platform=plat)
        if code == 200:
            db.count_inc("app_open")
            db.seen("app", device)
        if isinstance(data, dict):
            data.setdefault("support", C.SUPPORT_URL)
            data.update(app_info(device))
        return code, {"Content-Type": "application/json; charset=utf-8"}, json.dumps(data, ensure_ascii=False).encode()
    if path.startswith("/s/") and method in ("GET", "HEAD"):
        tok = unquote(path[3:]).strip("/")
        if not tok or len(tok) > 64:
            return 404, {}, b"not found"
        return await subproxy.handle(tok, headers.get("user-agent", ""))
    if path in ("/help", "/help/") and method in ("GET", "HEAD"):
        return 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"}, _page("help.html").encode()
    if path == "/help/api":
        import helpdocs
        import webfree
        return _json(200, {"guides": helpdocs.guides(webfree.BOT_USERNAME), "faq": helpdocs.faq(webfree.BOT_USERNAME),
                           "bot": webfree.BOT_USERNAME, "channel": freevpn.settings()["channel"]})
    if path in ("/news", "/news/") and method in ("GET", "HEAD"):
        return 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"}, _page("news.html").encode()
    if path == "/news/api":
        import newsapp
        return _json(200, {"items": newsapp.items(), "channel": freevpn.settings()["channel"], "download": download_url()})
    if path.startswith("/free/bg/") and method in ("GET", "HEAD"):
        import bgs
        p = bgs.path(path[len("/free/bg/"):])
        if not p:
            return 404, {}, b"not found"
        with open(p, "rb") as f:
            data = f.read()
        ct = "image/png" if p.endswith(".png") else "image/webp" if p.endswith(".webp") else "image/jpeg"
        return 200, {"Content-Type": ct, "Cache-Control": "public, max-age=31536000, immutable"}, data
    if path.startswith("/free/popimg/") and method in ("GET", "HEAD"):
        import popimg
        p = popimg.path(path[len("/free/popimg/"):])
        if not p:
            return 404, {}, b"not found"
        with open(p, "rb") as f:
            data = f.read()
        return 200, {"Content-Type": "image/png" if p.endswith(".png") else "image/jpeg", "Cache-Control": "public, max-age=86400"}, data
    if path.startswith("/news/img/") and method in ("GET", "HEAD"):
        import newsapp
        p = newsapp.image_path(path[10:])
        if not p:
            return 404, {}, b"not found"
        with open(p, "rb") as f:
            data = f.read()
        ctype = "image/png" if p.endswith(".png") else "image/jpeg"
        return 200, {"Content-Type": ctype, "Cache-Control": "public, max-age=604800"}, data
    if path in ("/", "/web", "/web/") and method in ("GET", "HEAD"):
        return 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"}, _page("webapp.html").encode()
    if path == "/logo.png" and method in ("GET", "HEAD"):
        import base64
        from icons import LOGO
        return 200, {"Content-Type": "image/png", "Cache-Control": "public, max-age=86400"}, base64.b64decode(LOGO)
    if path == "/web/api/info" and method in ("GET", "POST"):
        import qrsvg
        don = app_info()["donate"]
        return _json(200, {"donate": don, "channel": freevpn.settings()["channel"],
                           "qrs": {k: qrsvg.svg(v) for k, v in don.items() if v and k != "rial"}})
    if path == "/web/api/start" and method == "POST":
        import webfree
        try:
            js = json.loads(body.decode() or "{}")
        except ValueError:
            js = {}
        code, data = webfree.start(str(js.get("token", "")), str(js.get("fp", "")), ip)
        return _json(code, data)
    if path == "/web/api/config" and method == "POST":
        import webfree
        try:
            js = json.loads(body.decode() or "{}")
        except ValueError:
            js = {}
        code, data = await webfree.config_for(str(js.get("token", "")), ip)
        return _json(code, data)
    if path in ("/iphone", "/iphone/") and method in ("GET", "HEAD"):
        return 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"}, _page("iphone.html").encode()
    if path == "/iphone/manifest.json":
        man = {"name": "NF VPN", "short_name": "NF VPN", "start_url": "/iphone/", "scope": "/iphone/", "display": "standalone",
               "background_color": "#05081a", "theme_color": "#05081a", "lang": "fa", "dir": "rtl",
               "icons": [{"src": "/iphone/icon.png", "sizes": "192x192", "type": "image/png"}]}
        return 200, {"Content-Type": "application/manifest+json", "Cache-Control": "public, max-age=86400"}, json.dumps(man, ensure_ascii=False).encode()
    if path == "/iphone/icon.png" and method in ("GET", "HEAD"):
        import base64
        from icons import ICONS
        return 200, {"Content-Type": "image/png", "Cache-Control": "public, max-age=604800"}, base64.b64decode(ICONS["xxxhdpi"])
    if path.startswith("/iphone/api/") and method == "POST":
        return await iphone_api(path[len("/iphone/api/"):], body, ip)
    if path in ("/ios", "/ios/") and method == "GET":
        return 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"}, _page("freeios.html").encode()
    if path == "/ios/api/free" and method == "POST":
        user = verify_init_data(headers.get("x-init-data", ""), C.BOT_TOKEN)
        if not user:
            return 403, {"Content-Type": "application/json; charset=utf-8"}, json.dumps({"error": "این صفحه رو از داخل ربات تلگرام باز کن"}, ensure_ascii=False).encode()
        db.touch_user(int(user["id"]))
        code, data = await freevpn.config_for_telegram(user["id"])
        return code, {"Content-Type": "application/json; charset=utf-8"}, json.dumps(data, ensure_ascii=False).encode()
    if path == "/free/api/version":
        return _json(200, app_info(headers.get("x-device", "")))
    if path == "/free/api/notify" and method == "POST":
        try:
            after = int(json.loads(body.decode() or "{}").get("after", 0) or 0)
        except (ValueError, TypeError, AttributeError):
            after = 0
        return _json(200, {"items": db.notices_after(after), "max": db.notice_max()})
    if path == "/free/api/proxies":
        import proxies as _px
        latest = db.proxy_latest(400)
        missing = [str(p["server"]).lower() for p in latest if str(p["server"]).lower() not in _px.IPS]
        if missing:  # look the names up first (max ~6 s) so the list really has one proxy per IP
            try:
                await asyncio.wait_for(asyncio.shield(_px.resolve_hosts(missing)), 6)
            except asyncio.TimeoutError:
                pass
        return _json(200, {"proxies": _px.unique(latest, 150)})
    if path == "/free/api/support":
        return await support_api(method, headers, body, ip)
    if path == "/free/api/cleanips":
        return await cleanips_api(method, full_path, headers, body)
    if path in ("/download/windows", "/windows", "/download/windows7", "/windows7") and method == "GET":
        w7 = path.endswith("7")
        z = db.get_setting("win7_path" if w7 else "win_path")
        if z and os.path.exists(z):
            db.count_inc("download_win7" if w7 else "download_win")
            return 200, {"Content-Type": "application/vnd.microsoft.portable-executable", "Cache-Control": "no-cache, no-transform",
                         "X-File-Size": str(os.path.getsize(z)),
                         "Content-Disposition": f'attachment; filename="{os.path.basename(z)}"'}, ("file", z)
        return 404, {"Content-Type": "text/plain; charset=utf-8"}, "نسخه‌ی ویندوز هنوز آماده نیست.".encode()
    if path in ("/apk", "/download", "/download/") and method == "GET":
        apk = db.get_setting("apk_path")
        if apk and os.path.exists(apk):
            db.count_inc("download")
            vn = db.get_setting("vpn_version", "1")
            return 200, {"Content-Type": "application/vnd.android.package-archive", "Cache-Control": "no-cache, no-transform",
                         "X-File-Size": str(os.path.getsize(apk)),
                         "Content-Disposition": f'attachment; filename="NF-VPN-{vn}.apk"'}, ("file", apk)
        return 404, {}, b"not built yet"
    return 404, {"Content-Type": "text/plain"}, b"not found"


async def _handle(reader, writer):
    peer = writer.get_extra_info("peername")
    ip = peer[0] if peer else ""
    try:
        line = await asyncio.wait_for(reader.readline(), 20)
        parts = line.decode("latin-1").split()
        if len(parts) < 2:
            return
        method, path = parts[0].upper(), parts[1]
        headers = {}
        while True:
            h = await asyncio.wait_for(reader.readline(), 20)
            if h in (b"\r\n", b"\n", b""):
                break
            if b":" in h:
                k, v = h.decode("latin-1").split(":", 1)
                headers[k.strip().lower()] = v.strip()
            if len(headers) > 100:
                return
        real = headers.get("cf-connecting-ip") or ""
        if real and (ip.startswith("127.") or _is_cloudflare(ip)):
            ip = real
        n = int(headers.get("content-length", "0") or 0)
        chunked = "chunked" in headers.get("transfer-encoding", "").lower()
        if n > MAX_BODY:
            status, rh, body = 413, {}, b""
        else:
            if chunked:
                body = await asyncio.wait_for(_read_chunked(reader), 20)
            else:
                body = await asyncio.wait_for(reader.readexactly(n), 20) if n else b""
            if _flood(ip):
                status, rh, body = 429, {}, b"slow down"
            else:
                try:
                    status, rh, body = await route(method, path, headers, body, ip)
                except Exception:
                    logging.exception("http %s %s", method, path)
                    status, rh, body = 500, {}, b"error"
        fpath = body[1] if isinstance(body, tuple) else None
        size = os.path.getsize(fpath) if fpath else len(body)
        head = [f"HTTP/1.1 {status} {REASONS.get(status, 'OK')}", f"Content-Length: {size}", "Connection: close"]
        rh = dict(rh)
        rh.setdefault("Content-Type", "text/plain")
        head += [f"{k}: {v}" for k, v in rh.items()]
        writer.write(("\r\n".join(head) + "\r\n\r\n").encode("utf-8"))
        if method != "HEAD":
            if fpath:  # stream big files (the APK) instead of loading them into memory
                with open(fpath, "rb") as f:
                    while True:
                        chunk = f.read(256 * 1024)
                        if not chunk:
                            break
                        writer.write(chunk)
                        await asyncio.wait_for(writer.drain(), 120)
            else:
                writer.write(body)
        await writer.drain()
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionError, ssl.SSLError, ValueError):
        pass
    except Exception:
        logging.exception("http connection")
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def _read_chunked(reader):
    out = b""
    while True:
        size = int((await reader.readline()).split(b";")[0].strip() or b"0", 16)
        if size == 0:
            while (await reader.readline()) not in (b"\r\n", b"\n", b""):
                pass
            return out
        out += await reader.readexactly(size)
        await reader.readline()
        if len(out) > MAX_BODY:
            raise ValueError("too large")


_CF = ("173.245.48.", "103.21.244.", "103.22.200.", "103.31.4.", "141.101.", "108.162.", "190.93.", "188.114.", "197.234.",
       "198.41.", "162.15", "104.1", "104.2", "104.3", "172.64.", "172.65.", "172.66.", "172.67.", "172.68.", "172.69.",
       "172.7", "131.0.72.", "2400:cb00", "2606:4700", "2803:f800", "2405:b500", "2405:8100", "2a06:98c", "2c0f:f248")


def _is_cloudflare(ip):
    return ip.startswith(_CF)


async def serve():
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain(C.CERT_PATH, C.KEY_PATH)
    srv = await asyncio.start_server(_handle, host=None, port=C.PORT, ssl=ctx, ssl_handshake_timeout=15)
    logging.info("https server on port %s", C.PORT)
    return srv
