"""Statistics: traffic used by the app / iPhone / web configs (from the panel) plus usage counters, shown in the bot."""
import logging
import time

import config as C
import db
import freevpn

_last = {"at": 0, "online": 0, "users": 0, "today_used": 0}
GB = 1024 ** 3


def category(username):
    if username.startswith("w"):
        return "web"
    p = db.device_platform(username)
    return "ios" if p == "ios" else "android"


async def collect():
    """Reads every free user from the panel and books the traffic used since the last run. Safe to call often."""
    if not freevpn.FREE:
        return _last
    try:
        users = await freevpn.FREE.list_users(admin=C.FREE_ADMIN)
    except Exception as e:
        logging.warning("stats: %s", e)
        return _last
    users = [u for u in users if str(u.get("username", "")).startswith(("fa_", "w"))]
    now = time.time()
    online = 0
    first = db.get_setting("stats_baseline") is None  # first run after install: don't count older traffic as today's
    for u in users:
        name = u["username"]
        life = int(u.get("lifetime_used_traffic") or 0) or int(u.get("used_traffic") or 0)
        db.usage_record(name, life, category(name), baseline=first)
        on = u.get("online_at")
        if on:
            try:
                import datetime
                t = datetime.datetime.fromisoformat(str(on).replace("Z", "+00:00"))
                if t.tzinfo is None:
                    t = t.replace(tzinfo=datetime.timezone.utc)
                if now - t.timestamp() < 180:
                    online += 1
            except ValueError:
                pass
    if first:
        db.set_setting("stats_baseline", int(now))
    _last.update(at=now, online=online, users=len(users))
    return _last


async def account_before_delete(username):
    """Books a user's last traffic just before the panel user is deleted (web configs at midnight)."""
    try:
        u = await freevpn.FREE.get_user(username)
        if u:
            db.usage_record(username, int(u.get("lifetime_used_traffic") or 0) or int(u.get("used_traffic") or 0), category(username))
    except Exception:
        pass
    db.usage_forget(username)


def gb(b):
    v = b / GB
    return f"{v:.2f}" if v < 10 else f"{v:.1f}" if v < 100 else f"{v:.0f}"


def spark(values):
    bars = "▁▂▃▄▅▆▇█"
    m = max(values) if values and max(values) > 0 else 1
    return "".join(bars[min(7, int(v / m * 7.999))] if v else "▁" for v in values)


def report():
    """The text of the stats page (Persian, HTML)."""
    days = [db.tehran_day(i) for i in range(29, -1, -1)]  # oldest -> today
    tr = db.traffic_days(30)
    tot = lambda d: sum(tr.get(d, {}).values())
    cat = lambda d, c: tr.get(d, {}).get(c, 0)
    today, yday = days[-1], days[-2]
    last7, last30 = days[-7:], days
    s7 = sum(tot(d) for d in last7)
    s30 = sum(tot(d) for d in last30)
    opens = db.counter_days("app_open", 30)
    webc = db.counter_days("web_config", 30)
    dl = db.counter_days("download", 30)
    st = db.free_stats()
    lines = [
        "📊 <b>آمار کامل NF VPN</b>",
        f"🟢 الان آنلاین: <b>{_last['online']}</b> | کاربر روی پنل: {_last['users']}",
        "",
        "📶 <b>ترافیک مصرفی</b>",
        f"امروز: <b>{gb(tot(today))} GB</b>  (اندروید {gb(cat(today, 'android'))} · آیفون‌ربات {gb(cat(today, 'ios'))} · وب‌اپ {gb(cat(today, 'web'))})",
        f"دیروز: {gb(tot(yday))} GB",
        f"۷ روز: {gb(s7)} GB  |  ۳۰ روز: {gb(s30)} GB",
        f"۷ روز اخیر: <code>{spark([tot(d) for d in last7])}</code>",
        "",
        "👥 <b>کاربرها</b>",
        f"اپ اندروید: {st['android']} دستگاه (امروز فعال {db.seen_count('app', 1)}، ۷ روز {db.seen_count('app', 7)}، جدید امروز {st['android_new']})",
        f"آیفون از ربات: {st['ios']} (جدید امروز {st['ios_new']})",
        f"وب‌اپ: امروز {webc.get(today, 0)} کانفیگ، ۷ روز {sum(webc.get(d, 0) for d in last7)}",
        f"کاربرای ربات: {st['bot_users']} (امروز فعال {db.seen_count('bot', 1)})",
        "",
        "📈 <b>فعالیت</b>",
        f"باز شدن اپ امروز: {opens.get(today, 0)} | ۷ روز: {sum(opens.get(d, 0) for d in last7)}",
        f"دانلود APK امروز: {dl.get(today, 0)} | ۷ روز: {sum(dl.get(d, 0) for d in last7)}",
        f"پیام پشتیبانی امروز: {db.counter_days('support_msg', 1).get(today, 0)}",
        f"پروکسی تلگرام: {db.proxy_count()} (سالم {db.proxy_alive_count()})",
    ]
    top = db.top_users(today, 5)
    if top:
        lines += ["", "🔝 <b>پرمصرف‌ترین‌های امروز</b>"]
        for i, t in enumerate(top, 1):
            lines.append(f"{i}. <code>{t['username']}</code> ({ {'android': 'اندروید', 'ios': 'آیفون', 'web': 'وب'}[category(t['username'])] }) — {gb(t['bytes'])} GB")
    ago = int((time.time() - _last["at"]) / 60) if _last["at"] else None
    lines += ["", f"🕒 آخرین به‌روزرسانی از پنل: {'—' if ago is None else str(ago) + ' دقیقه پیش'}"]
    return "\n".join(lines)


def traffic_table(days=14):
    tr = db.traffic_days(days)
    rows = ["📅 <b>ترافیک روزانه (GB)</b>", "<code>روز        کل    اندروید  آیفون  وب</code>"]
    for i in range(days - 1, -1, -1):
        d = db.tehran_day(i)
        x = tr.get(d, {})
        rows.append(f"<code>{d[5:]}   {gb(sum(x.values())):>6} {gb(x.get('android', 0)):>7} {gb(x.get('ios', 0)):>6} {gb(x.get('web', 0)):>5}</code>")
    return "\n".join(rows)
