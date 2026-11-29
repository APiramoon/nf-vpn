"""Comments-group helper: spots install / connection questions (mostly iPhone) and replies with the right guide + buttons."""
import re
import time

import config as C
import db

NORM = str.maketrans({"ي": "ی", "ك": "ک", "‌": "", "‏": "", "أ": "ا", "إ": "ا", "آ": "ا", "ۀ": "ه", "ة": "ه"})

PLAT = {
    "ios": r"ایفون|ای ?فون|iphone|i ?phone|ios|ای ?او ?اس|اپل|apple|ایپد|ipad|اپ ?استور|app ?store",
    "and": r"اندروید|اندرویید|android|سامسونگ|samsung|شیائومی|شیامی|xiaomi|redmi|ردمی|پوکو|poco|هواوی|huawei|موتورولا|نوکیا|apk",
    "pc": r"کامپیوتر|ویندوز|windows|لپ ?تاپ|laptop|\bpc\b|سیستم|مک ?بوک|macbook|\bmac\b|\bمک\b",
}
FAIL = r"وصل ?نمی|وصل ?نش|وصل ?نمیش|کانکت ?نمی|کار ?نمی ?کن|کار ?نمیکن|کار ?نکرد|فیلد|فیل ?می|فیل ?شد|fail|error|ارور|خطا|نمیاره|نمیاد|نمی ?اد|باز ?نمیش|باز ?نشد|قطع|کنده|نمیشه|نشد|مشکل|خراب|timeout|تایم ?اوت|پینگ ?نمی|-1"
INSTALL = r"نصب|چجوری|چطوری|چطور|چگونه|دانلود|بریز|ریخت|کجا|لینک|اموزش|چیکار|چه ?کار|چه ?شکلی|بگیرم|استفاده|\?|؟"
QUOTA = r"حجم|تموم ?شد|تمام ?شد|گیگ ?تموم|limited|محدود"

DEFAULTS = {
    "grp_ios_install": (
        "🍏 <b>آموزش اتصال آیفون</b>\n\n"
        "⚠️ فایل برنامه‌ی کانال (APK) <b>فقط برای اندرویده</b> و روی آیفون نصب نمی‌شه.\n\n"
        "۱. اپ <b>Happ</b> رو از اپ‌استور نصب کن (یا <b>V2Box Pro</b>).\n"
        "۲. دکمه‌ی «🍏 گرفتن کانفیگ آیفون» پایین رو بزن و توی ربات استارت کن؛ لینک اختصاصیت میاد.\n"
        "۳. لینک رو کپی کن ← توی Happ دکمه‌ی <b>+</b> ← <b>Paste from clipboard</b>\n"
        "۴. کانفیگ رو انتخاب کن و دکمه‌ی اتصال رو بزن ✅\n\n"
        "💡 اگه توی مینی‌اپ نتونستی کانفیگ بگیری، <b>اصلاً نگران نباش</b>؛ همه‌ی کانفیگ‌ها رو یکجا از اینجا بگیر:\n"
        "👉 https://t.me/freeappnfvpnbot?start=ios\n\n"
        "⚠️ Happ یا V2Box Pro باید <b>آخرین نسخه</b> باشه (برای پشتیبانی از SHA-256)، وگرنه وصل نمی‌شه.\n\n"
        "🎁 هر کانفیگ ۵ گیگ رایگان با ۲ روز اعتبار"),
    "grp_ios_fail": (
        "🍏 <b>آیفون وصل نمی‌شه؟ این‌ها رو به ترتیب چک کن:</b>\n\n"
        "۰. فایل برنامه‌ی کانال (APK) <b>فقط برای اندرویده</b>؛ آیفون باید از اپ Happ و کانفیگ ربات استفاده کنه.\n"
        "۱. فقط <b>Happ</b> یا <b>V2Box Pro</b> با <b>آخرین نسخه</b> کار می‌کنن، چون کانفیگ‌ها با SHA-256 امن شدن و نسخه‌های قدیمی پشتیبانیش نمی‌کنن. از App Store آپدیت کن. Streisand، V2Box معمولی، Shadowrocket و بقیه وصل نمی‌شن (Failed می‌دن).\n"
        "۲. هر کانفیگ <b>۲ روز</b> اعتبار داره و بعدش پاک می‌شه. اگه تموم شده، قدیمی‌ها رو پاک کن و کانفیگ جدید بگیر.\n"
        "   💡 اگه توی مینی‌اپ نتونستی کانفیگ بگیری نگران نباش؛ همه رو یکجا از اینجا بگیر: https://t.me/freeappnfvpnbot?start=ios\n"
        "۳. اگه یکی وصل نشد، کانفیگ بعدی (آمریکا ۲، ۳، …) رو امتحان کن.\n"
        "۴. فیلترشکن‌های دیگه رو خاموش کن و یه بار حالت پرواز رو روشن و خاموش کن.\n"
        "۵. اگه پیام «حجم تموم شده» دیدی، فردا خودکار شارژ می‌شه.\n\n"
        "هنوز وصل نشد؟ دکمه‌ی «🎫 تیکت به پشتیبانی» رو بزن و اسکرین‌شات خطا رو بفرست 🙏"),
    "grp_unknown": (
        "😔 متأسفانه من جواب این سؤالت رو نمی‌دونم.\n\n"
        "می‌تونی از منوی من، بخش <b>«🎫 پشتیبانی»</b> تیکت بزنی و جوابت رو مستقیم از پشتیبانی بگیری 🙏"),
    "grp_and_install": (
        "🤖 <b>نصب روی اندروید</b>\n\n"
        "۱. دکمه‌ی «🤖 دانلود اپ» رو بزن و فایل رو نصب کن.\n"
        "۲. اگه هشدار «ناامن» اومد: «جزئیات بیشتر» ← «نصب در هر صورت».\n"
        "۳. اپ رو باز کن و دکمه‌ی وسط رو بزن؛ بار اول اجازه‌ی VPN رو تأیید کن ✅"),
    "grp_and_fail": (
        "🤖 <b>اندروید وصل نمی‌شه؟</b>\n\n"
        "۱. از منوی کشویی برنامه «بررسی به‌روزرسانی» رو بزن و آخرین نسخه رو نصب کن.\n"
        "۲. روی اسم لوکیشن بزن و یه سرور دیگه (آمریکا ۱ تا ۵) رو انتخاب کن.\n"
        "۳. از منو «دریافت سرور جدید» رو بزن.\n"
        "۴. فیلترشکن‌های دیگه رو کامل ببند.\n\n"
        "اگه درست نشد، از منوی برنامه «پشتیبانی» رو بزن و «گزارش اتصال» رو بفرست 🙏"),
    "grp_pc": (
        "💻 <b>کامپیوتر</b>\n\n"
        "۱. برنامه‌ی <b>v2rayN</b> (نسخه‌ی ۷٫۲۱٫۲ یا جدیدتر) یا <b>Happ</b> رو نصب کن.\n"
        "۲. دکمه‌ی «🌐 کانفیگ بدون نصب اپ» رو بزن، با تلگرام تأیید کن و کانفیگ رو کپی کن.\n"
        "۳. توی v2rayN: Ctrl+V ← کانفیگ رو انتخاب کن ← System proxy رو روشن کن ✅"),
    "grp_quota": (
        "📦 <b>حجم تموم شده؟</b>\n\n"
        "🤖 اندروید: حجم رایگان هر روز خودکار شارژ می‌شه.\n"
        "🍏 آیفون و مینی‌اپ: هر کانفیگ ۵ گیگ و ۲ روز اعتبار داره و شارژ نمی‌شه؛ بعد از ۲ روز پاک می‌شه و می‌تونی کانفیگ جدید بگیری 🙂"),
}
TITLES = {"grp_ios_install": "🍏 آموزش نصب آیفون", "grp_ios_fail": "🍏 آیفون وصل نمی‌شه",
          "grp_and_install": "🤖 نصب اندروید", "grp_and_fail": "🤖 اندروید وصل نمی‌شه",
          "grp_pc": "💻 کامپیوتر", "grp_quota": "📦 حجم تموم شده", "grp_unknown": "🤷 سؤال ناشناخته"}
ASK = "🙂 برای اینکه دقیق راهنماییت کنم، گوشیت چیه؟"

_last = {}      # (uid, key) -> ts
_plat = {}      # uid -> (platform, ts) from earlier messages
_group_ts = {}  # chat -> [ts...] global flood guard


def enabled():
    return db.get_setting("grp_on", "1") == "1"


def text_for(key):
    return db.get_setting(key, "") or DEFAULTS[key]


def norm(t):
    return re.sub(r"\s+", " ", (t or "").lower().translate(NORM))


def platform_of(t):
    for p, rx in PLAT.items():
        if re.search(rx, t):
            return p
    return None


QUESTION = (r"[?؟]|^(سلام\S* )?(چرا|چطور|چجوری|چگونه|کجا|ایا|میشه|میتونم|می ?تونم|چند|کدوم|کی |چی |چه ?جوری|راهی|کسی|اینو|این ?برنامه)"
            r"|(چیه|کجاست|چنده|چیکار ?کنم|چکار ?کنم|کنیم|بکنم)\s*$")


def classify(text, uid=0, directed=False):
    """-> answer key, "ask" (problem but unknown phone) or None."""
    t = norm(text)
    if len(t) < 3 or len(t) > 600 or t.startswith("/"):
        return None
    p = platform_of(t)
    now = time.time()
    if p:
        _plat[uid] = (p, now)
    elif uid in _plat and now - _plat[uid][1] < 3600:
        p = _plat[uid][0]
    fail, inst, quota = re.search(FAIL, t), re.search(INSTALL, t) or re.search(QUESTION, t), re.search(QUOTA, t)
    if quota and not fail:
        return "grp_quota"
    if p == "pc" and (fail or inst):
        return "grp_pc"
    if p in ("ios", "and"):
        if fail and not re.search(r"نصب ?نمی|نصب ?نش", t):
            return f"grp_{p}_fail"
        if inst or fail or platform_of(t):
            return f"grp_{p}_install" if (inst or fail) else None
    if fail and re.search(r"وصل|کانکت|فیلد|fail|اتصال|کانفیگ|فیلترشکن|vpn|برنامه|اپ", t):
        return "ask"
    if directed or re.search(QUESTION, t):
        return "grp_unknown"
    return None


def buttons(key, bot_user, web):
    from tg import kb
    me = f"https://t.me/{bot_user}" if bot_user else ""
    sup = db.get_setting("free_support_url", "") or C.SUPPORT_URL
    rows = []
    if key.startswith("grp_ios") or key == "grp_quota":
        if me:
            rows.append([("🍏 گرفتن کانفیگ آیفون", me + "?start=ios")])
        rows.append([("📲 Happ", "https://apps.apple.com/app/id6504287215"), ("📲 V2Box Pro", "https://apps.apple.com/app/id6756966178")])
        if web:
            rows.append([("🌐 کانفیگ از وب‌اپ", web + "/")])
    elif key.startswith("grp_and"):
        if me:
            rows.append([("🤖 دانلود اپ", me + "?start=apk"), ("🛡 هشدار نصب", me + "?start=safe")])
    elif key == "grp_pc":
        if web:
            rows.append([("🌐 کانفیگ بدون نصب اپ", web + "/")])
        rows.append([("💻 v2rayN", "https://github.com/2dust/v2rayN/releases/latest")])
    if key == "grp_unknown" and me:
        rows.append([("❓ سؤالات متداول", me + "?start=faq"), ("📚 آموزش‌ها", me + "?start=help")])
    if key.endswith("fail") or key == "grp_unknown":
        if me:
            rows.append([("🎫 تیکت به پشتیبانی", me + "?start=ticket")])
        elif sup:
            rows.append([("🙋 پشتیبانی", sup)])
    return kb(rows) if rows else None


def ask_kb(uid):
    from tg import kb
    return kb([[("🍏 آیفون", f"g:ios:{uid}"), ("🤖 اندروید", f"g:and:{uid}"), ("💻 کامپیوتر", f"g:pc:{uid}")]])


def should_answer(chat_id, uid, key):
    now = time.time()
    if now - _last.get((uid, key), 0) < 900:  # same person, same answer: once per 15 min
        return False
    ts = [x for x in _group_ts.get(chat_id, []) if now - x < 60]
    if len(ts) >= 12:  # at most 12 replies a minute per group
        return False
    ts.append(now)
    _group_ts[chat_id] = ts
    _last[(uid, key)] = now
    db.count_inc("grp_answers")
    return True
