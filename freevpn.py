"""Free VPN: every device gets its own end-user on the free panel with a daily volume that the panel refills
every day (data_limit_reset_strategy = day). The Android app asks /free/api/config; iPhone users get a link from the bot."""
import hashlib
import logging
import time

import config as C
import db
import subproxy
import xrayconf
from panel import GB, Panel, PanelError

FREE = None
if C.FREE_PANEL_URL and C.FREE_PANEL_USERNAME and C.FREE_PANEL_PASSWORD:
    FREE = Panel(C.FREE_PANEL_URL, C.FREE_PANEL_USERNAME, C.FREE_PANEL_PASSWORD)


DEFAULT_BENEFITS = "🚀 سرعت بسیار بالاتر\n🌍 لوکیشن‌های بیشتر (آلمان، هلند، فنلاند، ترکیه و …)\n♾ بدون محدودیت حجم روزانه\n🎮 پینگ پایین برای بازی و تماس تصویری\n🔒 اتصال پایدارتر حتی در ساعات شلوغ\n💬 پشتیبانی اختصاصی"


def settings():
    def num(k, d):
        try:
            return float(db.get_setting(k, d))
        except ValueError:
            return float(d)
    g = num("free_daily_gb", "5")
    ig = num("free_ios_gb", "5")
    return {"enabled": db.get_setting("free_enabled", "1") == "1", "daily_gb": int(g) if g == int(g) else g,
            "ios_gb": int(ig) if ig == int(ig) else ig,
            "location": db.get_setting("free_location", "🇺🇸 آمریکا") or "🇺🇸 آمریکا",
            "pcs": (db.get_setting("free_pcs", "") or C.FREE_PCS).replace(":", "").replace(" ", "").lower(),
            "benefits": [x.strip() for x in (db.get_setting("free_benefits", "") or DEFAULT_BENEFITS).split("\n") if x.strip()],
            "ip_limit": int(num("free_ip_limit", "30")), "announce": db.get_setting("free_announce", "") or "",
            "channel": db.get_setting("free_channel", "") or C.CHANNEL_URL,
            "vip": db.get_setting("free_vip", "") or C.SUPPORT_URL}


async def ensure_admin(random_password):
    """Creates the admin that owns all free configs on the free panel. Returns credentials text if it was just created."""
    if not FREE:
        return None
    if await FREE.admin_exists(C.FREE_ADMIN):
        return None
    pw = random_password()
    await FREE.create_admin(C.FREE_ADMIN, pw)
    return f"{FREE.url}/dashboard/\nuser: {C.FREE_ADMIN}\npassword: {pw}"


def _username(device):
    return "fa_" + hashlib.sha256(device.encode()).hexdigest()[:10]


async def config_for(device, ip="", platform="android", daily_gb=None, expire=0, name=None):
    """Returns (status_code, payload). daily_gb overrides the Android daily volume (iPhone mini app uses its own)."""
    s = settings()
    extra = {"announce": s["announce"], "channel": s["channel"], "vip": s["vip"], "location": s["location"], "benefits": s["benefits"]}
    if not FREE:
        return 503, {"error": "فیلترشکن رایگان هنوز راه‌اندازی نشده"}
    if not s["enabled"]:
        return 503, dict(extra, error="فیلترشکن رایگان فعلاً غیرفعاله")
    device = (device or "").strip()
    if not (16 <= len(device) <= 80):
        return 400, {"error": "شناسه‌ی دستگاه نامعتبره"}
    gb = daily_gb if daily_gb is not None else s["daily_gb"]
    reset = "no_reset" if expire else "day"  # timed configs: one fixed volume, never refilled
    limit = int(gb * GB)
    row = db.free_device(device)
    try:
        if row:
            user = await FREE.get_user(row["username"])
        else:
            if ip and db.free_new_from_ip(ip, int(time.time()) - 86400) >= s["ip_limit"]:
                return 429, {"error": "از این اینترنت امروز دستگاه‌های زیادی ثبت شده؛ فردا دوباره امتحان کن"}
            user = None
        if user is None:
            name = row["username"] if row else (name or _username(device))
            user = await FREE.get_user(name)  # e.g. the device was deleted from the bot but not from the panel
            if user is None:
                try:
                    user = await FREE.create_owned_user(C.FREE_ADMIN, name, limit, note=f"free {platform}", reset=reset, expire=expire)
                except PanelError as e:
                    if "admin not found" not in str(e).lower():
                        raise
                    import secrets  # the free-app admin was deleted on the panel: make it again and retry once
                    await ensure_admin(lambda: secrets.token_urlsafe(12))
                    user = await FREE.create_owned_user(C.FREE_ADMIN, name, limit, note=f"free {platform}", reset=reset, expire=expire)
            db.free_add_device(device, name, platform, ip)
        else:
            db.free_seen(device, ip)
            changes = {}
            if int(user.get("data_limit") or 0) != limit:
                changes.update(data_limit=limit, data_limit_reset_strategy=reset)
            if expire and (int(user.get("expire") or 0) != expire or user.get("data_limit_reset_strategy") != "no_reset"):
                changes.update(expire=expire, data_limit_reset_strategy="no_reset")
            if changes:
                await FREE.modify_user(user["username"], **changes)
                user["data_limit"] = limit
    except PanelError as e:
        logging.warning("free vpn %s: %s", device[:8], e)
        return 502, dict(extra, error="الان سرور شلوغه؛ چند دقیقه دیگه دوباره امتحان کن")
    links = xrayconf.add_pcs_all(user.get("links") or [], settings()["pcs"])
    configs = xrayconf.configs_from_links(links)
    sub = subproxy.public_url(user["username"])  # never the panel's own link
    return 200, {"configs": configs, "sub": sub, "links": subproxy.rename_list(links[:8], subproxy.label()), "status": user.get("status"),
                 "used": int(user.get("used_traffic") or 0), "limit": int(user.get("data_limit") or limit),
                 "daily_gb": gb, "expire": expire, **extra}


async def cleanup(days=30):
    """Deletes devices that haven't asked for their config in `days` days (and their panel users)."""
    if not FREE:
        return 0
    n = 0
    import stats
    for r in db.free_stale(int(time.time()) - days * 86400):
        await stats.account_before_delete(r["username"])
        try:
            await FREE.delete_user(r["username"])
        except PanelError as e:
            if "(404)" not in str(e):
                logging.warning("free cleanup %s: %s", r["username"], e)
                continue
        db.free_delete(r["device"])
        db.sub_forget(r["username"])
        n += 1
    return n


def tg_device(tg_id):
    return f"tg:{int(tg_id):012d}:nufilter"


def config_days():
    """How long an iPhone / web-app config lives (its volume is never refilled)."""
    try:
        d = float(db.get_setting("free_cfg_days", "2") or 2)
        return d if 0 < d <= 60 else 2.0
    except ValueError:
        return 2.0


async def _drop_device(row):
    import stats
    try:
        await stats.account_before_delete(row["username"])
        await FREE.delete_user(row["username"])
    except PanelError as e:
        if "(404)" not in str(e):
            logging.warning("drop %s: %s", row["username"], e)
            return False
    db.free_delete(row["device"])
    db.sub_forget(row["username"])
    return True


async def config_for_telegram(tg_id):
    """iPhone users (bot / Telegram mini app): one config per Telegram account that lives `config_days()` days with a
    fixed volume (not refilled). When it expires it is deleted and the next request makes a fresh one."""
    if not FREE:
        return await config_for(tg_device(tg_id), platform="ios")
    device, life, now = tg_device(tg_id), int(config_days() * 86400), int(time.time())
    row = db.free_device(device)
    if row:
        dead = row["created_at"] + life <= now
        if not dead:
            try:
                u = await FREE.get_user(row["username"])
                dead = bool(u) and (u.get("status") == "expired" or 0 < int(u.get("expire") or 0) <= now)
            except PanelError:
                pass
        if dead and await _drop_device(row):
            row = None
    created = row["created_at"] if row else now
    return await config_for(device, platform="ios", daily_gb=settings()["ios_gb"], expire=created + life,
                            name=_username(f"{device}:{now}"))


async def cleanup_expired():
    """Deletes iPhone (bot) configs whose time is up, right away, so the panel stays small."""
    if not FREE:
        return 0
    n = 0
    for row in db.free_expired_tg(int(time.time()) - int(config_days() * 86400)):
        n += await _drop_device(row)
    return n
