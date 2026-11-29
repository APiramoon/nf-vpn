"""Collects Telegram MTProto proxies from public channels.

For every channel it reads the web preview (t.me/s/<channel>), looks at the last few messages (5 by default), and
takes every link that is a proxy: hidden text links (the word «پروکسی» / "Connect" linked to t.me/proxy?…),
buttons, plain tg://proxy links and "Server / Port / Secret" text. Each proxy is then tested from this server
(a TCP connection); the app tests them again on the user's own phone."""
import socket
import asyncio
import html
import json
import logging
import re
import time
from urllib.parse import parse_qs, urlparse

import db
import httpc

ANCHOR_RE = re.compile(r'<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)
RAW_LINK_RE = re.compile(r'(?:tg://proxy|https?://(?:t|telegram)\.me/(?:web)?proxy)\?[^\s"\'<>]+', re.I)
SECRET_RE = re.compile(r"^[A-Za-z0-9_\-+/=]{16,}$")
HOST_RE = re.compile(r"^[a-z0-9.\-]{3,253}$")
TEXT_RE = re.compile(r"server\s*[:=]\s*([A-Za-z0-9.\-]+).{0,80}?port\s*[:=]\s*(\d{1,5}).{0,80}?secret\s*[:=]\s*([A-Za-z0-9_\-+/=]{16,})", re.I | re.S)
TAG_RE = re.compile(r"<[^>]+>")


DEFAULT_CHANNELS = ["iMTProto", "iRoProxy", "proxymtprotoir"]


def channels():
    raw = db.get_setting("proxy_channels")
    if raw is None:
        return list(DEFAULT_CHANNELS)
    try:
        return json.loads(raw or "[]")
    except ValueError:
        return []


def set_channels(lst):
    db.set_setting("proxy_channels", json.dumps(sorted(set(lst)), ensure_ascii=False))


def per_channel():
    try:
        return max(1, min(20, int(float(db.get_setting("proxy_last_n", "3") or 3))))
    except ValueError:
        return 3


def norm_channel(text):
    t = text.strip().split("?")[0].rstrip("/")
    for p in ("https://t.me/s/", "https://t.me/", "http://t.me/", "t.me/s/", "t.me/", "https://telegram.me/", "@"):
        if t.lower().startswith(p):
            t = t[len(p):]
    t = t.split("/")[0]
    return t if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{3,31}", t) else ""


def parse_proxy_link(url):
    url = html.unescape(url).strip()
    low = url.lower()
    if not (low.startswith("tg://proxy") or re.match(r"https?://(t|telegram)\.me/(web)?proxy\?", low)):
        return None
    q = parse_qs(urlparse(url.replace("tg://proxy?", "https://t.me/proxy?")).query)
    server = (q.get("server") or [""])[0].strip().lower()
    port = (q.get("port") or ["443"])[0].strip()
    secret = (q.get("secret") or [""])[0].strip()
    if not HOST_RE.match(server) or not port.isdigit() or not (0 < int(port) < 65536) or not SECRET_RE.match(secret):
        return None
    return server, int(port), secret


def messages(page, last=3):
    """The HTML of the last `last` messages of a t.me/s page."""
    parts = page.split('class="tgme_widget_message_wrap')
    if len(parts) > 1:
        return parts[1:][-last:]
    return [page]  # unknown layout: look at the whole page


def parse_page(page, last=3):
    """Returns (list of proxies, number of messages scanned)."""
    msgs = messages(page, last)
    out = []
    for m in msgs:
        for href, inner in ANCHOR_RE.findall(m):  # text links (e.g. the word «پروکسی»), buttons
            p = parse_proxy_link(href)
            if p:
                out.append(p)
        for raw in RAW_LINK_RE.findall(html.unescape(m)):  # any proxy link anywhere in the message's HTML
            p = parse_proxy_link(raw)
            if p:
                out.append(p)
        text = html.unescape(TAG_RE.sub(" ", m))
        for raw in RAW_LINK_RE.findall(text):  # links written out in the text
            p = parse_proxy_link(raw)
            if p:
                out.append(p)
        for server, port, secret in TEXT_RE.findall(text):  # "Server: … Port: … Secret: …"
            p = parse_proxy_link(f"https://t.me/proxy?server={server}&port={port}&secret={secret}")
            if p:
                out.append(p)
    seen, uniq = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq, len(msgs)


async def fetch_channel(name):
    last_err = None
    for base in ("https://t.me/s/", "https://telegram.me/s/"):
        try:
            code, _, body = await httpc.request("GET", base + name, timeout=25,
                                                headers={"Accept-Language": "en-US,en;q=0.9", "Accept": "text/html"})
        except OSError as e:
            last_err = f"سرور به تلگرام وصل نشد: {e}"
            continue
        page = body.decode("utf-8", "ignore")
        if code == 200 and "tgme_widget_message" in page:
            return page
        last_err = f"HTTP {code}" if code != 200 else "پیامی دیده نشد (کانال خصوصیه یا پیش‌نمایش وبش بسته‌ست)"
    raise OSError(last_err)


async def tcp_ping(server, port, timeout=4.0):
    t0 = time.monotonic()
    try:
        r, w = await asyncio.wait_for(asyncio.open_connection(server, port), timeout)
        w.close()
        return int((time.monotonic() - t0) * 1000) or 1
    except Exception:
        return -1


async def test_all(items, limit=30):
    sem = asyncio.Semaphore(limit)

    async def one(p):
        async with sem:
            return p, await tcp_ping(p[0], p[1])
    return await asyncio.gather(*(one(p) for p in items))


async def collect():
    """Returns (found, new, errors, report lines)."""
    found = new = alive = 0
    errors, report = [], []
    last = per_channel()
    for ch in channels():
        try:
            page = await fetch_channel(ch)
        except Exception as e:
            errors.append(f"@{ch}: {e}")
            report.append(f"❌ @{ch}: {e}")
            continue
        items, scanned = parse_page(page, last)
        raw_hits = page.count("proxy?server") + page.count("proxy?port")
        if not items and raw_hits:
            items, _ = parse_page(page, 1000)  # the newest posts had none: look at every post on the page
        if not items:
            try:  # keep the page so it can be checked: /opt/freevpn_bot/data/proxy_debug_<channel>.html
                import config as C
                import os
                with open(os.path.join(C.DATA_DIR, f"proxy_debug_{ch}.html"), "w", encoding="utf-8") as f:
                    f.write(page)
            except OSError:
                pass
        results = await test_all(items)
        ok = 0
        for (server, port, secret), ms in results:
            found += 1
            if ms > 0:
                ok += 1
            if db.proxy_upsert(server, port, secret, ch, ms):
                new += 1
        alive += ok
        report.append(f"{'✅' if ok else '⚠️'} @{ch}: {scanned} پیام بررسی شد، {len(items)} پروکسی، {ok} تا سالم"
                      + ("" if items else f" (لینک خام توی صفحه: {raw_hits}، صفحه {len(page) // 1024}KB)"))
    db.proxy_prune()
    if errors:
        logging.warning("proxy collect: %s", errors)
    return found, new, errors, report


def from_message(m):
    """Proxies in a Telegram message sent/forwarded to the bot (hidden text links, buttons, plain links)."""
    out = []
    for text_key, ent_key in (("text", "entities"), ("caption", "caption_entities")):
        text = m.get(text_key) or ""
        for e in m.get(ent_key) or []:
            url = e.get("url") if e.get("type") == "text_link" else None
            if e.get("type") == "url":
                url = text[e["offset"]:e["offset"] + e["length"]]  # (UTF-16 offsets; good enough for ASCII links)
            p = parse_proxy_link(url or "")
            if p:
                out.append(p)
        for raw in RAW_LINK_RE.findall(text):
            p = parse_proxy_link(raw)
            if p:
                out.append(p)
    for row in ((m.get("reply_markup") or {}).get("inline_keyboard") or []):
        for b in row:
            p = parse_proxy_link(b.get("url") or "")
            if p:
                out.append(p)
    return list(dict.fromkeys(out))


async def save_tested(items, source):
    results = await test_all(items)
    new = ok = 0
    for (server, port, secret), ms in results:
        ok += ms > 0
        new += db.proxy_upsert(server, port, secret, source, ms)
    return len(results), ok, new


# ---------- one proxy per server address (several proxies often share an IP with different ports) ----------
IPS = {}  # host -> (ipv4 or host, resolved_at)


async def _resolve(host):
    if re.match(r"^\d+\.\d+\.\d+\.\d+$", host):
        return host
    try:
        infos = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, None, family=socket.AF_INET), 4)
        return infos[0][4][0] if infos else host
    except Exception:
        return host


async def resolve_hosts(hosts):
    now = time.time()
    todo = [h for h in set(hosts) if h not in IPS or now - IPS[h][1] > 6 * 3600]
    for i in range(0, len(todo), 20):
        part = todo[i:i + 20]
        res = await asyncio.gather(*[_resolve(h) for h in part])
        for h, ip in zip(part, res):
            # a failed lookup is retried after ~10 minutes instead of 6 hours
            IPS[h] = (ip, now if ip != h or _is_ip(h) else now - 6 * 3600 + 600)


def _is_ip(x):
    return bool(re.match(r"^\d+\.\d+\.\d+\.\d+$", str(x)))


def unique(items, limit=150):
    """Latest proxies, exactly one per IP address. Proxies whose IP isn't known yet are left out (they come back once
    the background lookup has resolved them), so two names pointing at the same server can never both be listed."""
    out, seen = [], set()
    for p in items:
        host = str(p["server"]).lower()
        ip = host if _is_ip(host) else IPS.get(host, (host, 0))[0]
        if not _is_ip(ip) or ip in seen:
            continue
        seen.add(ip)
        seen.add(host)
        out.append({"server": p["server"], "port": p["port"], "secret": p["secret"], "ip": ip})
        if len(out) >= limit:
            break
    return out
