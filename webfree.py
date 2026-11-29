"""Web app for iPhone and computers: every Telegram account gets ONE config a day (5 GB by default).
The browser is confirmed once a day by pressing Start on the bot (a t.me/<bot>?start=w_<code> link) — the bot only
learns the account's numeric id, nothing else.
The config only lives until midnight (Tehran time); after that it is deleted from the panel and a new one is needed,
so nobody can resell it."""
import logging
import re
import secrets
import time

import config as C
import db
import freevpn
import xrayconf
from panel import GB, PanelError

TEHRAN = int(3.5 * 3600)  # Iran has no daylight saving time
TOKEN_RE = re.compile(r"^[a-f0-9]{32}$")
FP_RE = re.compile(r"^[a-f0-9]{8,64}$")
BOT_USERNAME = ""  # set by bot.py at start
PER_DEVICE = 2  # Telegram accounts per device (same fingerprint + IP) per day


def today():
    return time.strftime("%y%m%d", time.gmtime(time.time() + TEHRAN))


def day_end():
    """Unix time of the next midnight in Tehran."""
    t = int(time.time()) + TEHRAN
    return t - t % 86400 + 86400 - TEHRAN


def web_settings():
    def num(k, d):
        try:
            return float(db.get_setting(k, d))
        except (TypeError, ValueError):
            return float(d)
    gb = num("free_web_gb", "5")
    return {"gb": int(gb) if gb == int(gb) else gb, "ip_limit": int(num("free_web_ip_limit", "10"))}


def start(token, fp, ip):
    """Step 1: the page asks for a Telegram confirmation link."""
    if not TOKEN_RE.match(token or ""):
        return 400, {"error": "صفحه رو دوباره باز کن"}
    if db.web_token_get(token, today()):
        return 200, {"verified": True}
    if not BOT_USERNAME:
        return 503, {"error": "ربات هنوز آماده نیست؛ چند دقیقه دیگه دوباره امتحان کن"}
    code = secrets.token_urlsafe(9).replace("-", "x").replace("_", "y")
    db.web_code_add(code, token, fp if FP_RE.match(fp or "") else "", ip)
    return 200, {"verified": False, "link": f"https://t.me/{BOT_USERNAME}?start=w_{code}"}


def verify(code, tg_id):
    """Step 2: the user pressed Start in the bot. Returns (ok, message for the bot)."""
    row = db.web_code_get(code)
    if not row:
        return False, "⌛️ این لینک منقضی شده. صفحه رو دوباره باز کن و «تأیید با تلگرام» رو بزن."
    day = today()
    w = web_settings()
    fp, ip = row["fp"] or "", row["ip"] or ""
    if fp and ip and db.web_accounts_on_device(day, fp, ip, tg_id) >= PER_DEVICE:
        return False, "⛔️ امروز از این دستگاه کانفیگ گرفته شده. فردا دوباره سر بزن 🌙"
    if ip and db.web_accounts_on_ip(day, ip, tg_id) >= w["ip_limit"]:
        return False, "⛔️ از این اینترنت امروز کانفیگ‌های زیادی گرفته شده؛ فردا دوباره امتحان کن."
    db.web_token_set(row["token"], day, int(tg_id), fp, ip)
    db.web_code_del(code)
    return True, "✅ تأیید شد! برگرد به صفحه‌ی مرورگر؛ کانفیگ امروزت آماده‌ست."


async def config_for(token, ip=""):
    s, w = freevpn.settings(), web_settings()
    FREE = freevpn.FREE
    if not FREE:
        return 503, {"error": "سرویس هنوز راه‌اندازی نشده"}
    if not s["enabled"]:
        return 503, {"error": "سرویس رایگان فعلاً غیرفعاله"}
    if not TOKEN_RE.match(token or ""):
        return 400, {"error": "صفحه رو دوباره باز کن"}
    day = today()
    t = db.web_token_get(token, day)
    if not t:
        return 403, {"need_verify": True, "error": "اول با تلگرام تأیید کن"}
    owner = f"tg{t['tg_id']}"  # one live config per Telegram account, whatever browser asks
    life, now = int(freevpn.config_days() * 86400), int(time.time())
    row = db.web_latest(owner)
    if row and row["created_at"] + life <= now:
        row = None  # expired: the cleanup loop deletes it; a fresh one is made below
    try:
        user = await FREE.get_user(row["username"]) if row else None
        if user is not None and (user.get("status") == "expired" or 0 < int(user.get("expire") or 0) <= now):
            await _drop(row)
            row, user = None, None
        if user is None:
            import hashlib
            name = row["username"] if row else "w" + hashlib.sha256(f"{owner}:{now}".encode()).hexdigest()[:13]
            user = await FREE.get_user(name)
            expire = (row["created_at"] if row else now) + life
            if user is None:
                args = dict(note="web 2day", reset="no_reset", expire=expire)
                try:
                    user = await FREE.create_owned_user(C.FREE_ADMIN, name, int(w["gb"] * GB), **args)
                except PanelError as e:
                    if "admin not found" not in str(e).lower():
                        raise
                    await freevpn.ensure_admin(lambda: secrets.token_urlsafe(12))
                    user = await FREE.create_owned_user(C.FREE_ADMIN, name, int(w["gb"] * GB), **args)
            db.web_add(owner, day, name, ip)
            db.count_inc("web_config")
    except PanelError as e:
        logging.warning("web config %s: %s", token[:6], e)
        return 502, {"error": "الان سرور شلوغه؛ چند دقیقه دیگه دوباره امتحان کن"}
    links = xrayconf.add_pcs_all(user.get("links") or [], s["pcs"])[:5]
    base = s["location"].strip()
    named = [l.split("#", 1)[0] + "#" + _q(f"NF {base} {i + 1}") for i, l in enumerate(links)]
    import qrsvg  # no subscription link here on purpose: only single configs (+ QR codes)
    return 200, {"links": named, "qrs": [qrsvg.svg(l) for l in named], "used": int(user.get("used_traffic") or 0),
                 "limit": int(user.get("data_limit") or 0), "expires": int(user.get("expire") or 0) or ((row["created_at"] if row else now) + life),
                 "status": user.get("status"),
                 "location": base, "channel": s["channel"], "gb": w["gb"],
                 "days": (lambda d: int(d) if d == int(d) else d)(freevpn.config_days())}


def _q(t):
    from urllib.parse import quote
    return quote(t, safe="")


async def _drop(r):
    import stats
    try:
        await stats.account_before_delete(r["username"])  # keep its traffic in the statistics
        await freevpn.FREE.delete_user(r["username"])
    except PanelError as e:
        if "(404)" not in str(e):
            logging.warning("web cleanup %s: %s", r["username"], e)
            return False
    db.sub_forget(r["username"])
    db.web_delete(r["token"], r["day"])
    return True


async def cleanup():
    """Deletes every web config whose time is up (panel user, sub link, record) as soon as it expires.
    Configs made before the 2-day switch still die at their old midnight."""
    if not freevpn.FREE:
        return 0
    since = int(db.get_setting("web_2day_since", "0") or 0)
    if not since:
        since = int(time.time())
        db.set_setting("web_2day_since", since)
    now, n = int(time.time()), 0
    rows = list(db.web_expired(now - int(freevpn.config_days() * 86400)))
    rows += [r for r in db.web_old(today()) if r["created_at"] < since]
    seen = set()
    for r in rows:
        if (r["token"], r["day"]) in seen:
            continue
        seen.add((r["token"], r["day"]))
        n += await _drop(r)
    return n
