"""Changelog mini app: entries (title, text, photos) managed from the bot, shown at /news (also as a Telegram mini app)."""
import os
import re
import time

import config as C
import db

IMG_DIR = os.path.join(C.DATA_DIR, "news")
SEED_DIR = os.path.join(C.HERE, "news_seed")
NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,80}$")

ANDROID5 = ("\n\n📱 پشتیبانی از گوشی‌های قدیمی‌تر: بعضی از شما موقع نصب خطای «There was a problem parsing the package» می‌گرفتید، "
            "چون برنامه فقط روی اندروید ۷ به بالا نصب می‌شد. حالا NF VPN روی اندروید ۵ و ۶ هم نصب می‌شه، "
            "آپدیت از داخل برنامه روی این گوشی‌ها هم کار می‌کنه و اتصال به سرور روی گوشی‌های قدیمی مطمئن‌تر شده.")

SEED = [
    {"title": "🚀 انتشار NF VPN",
     "body": "اپلیکیشن اختصاصی NF VPN منتشر شد!\n\n✅ فقط یه دکمه و وصلی، بدون کانفیگ\n🎁 هر روز ۵ گیگ رایگان که خودکار شارژ می‌شه\n"
             "🍏💻 کانفیگ رایگان روزانه برای آیفون و کامپیوتر از وب‌اپ",
     "images": [], "ago": 3 * 3600},
    {"title": "🛰 پروکسی تلگرام، پشتیبانی و سه زبان",
     "body": "🛰 پروکسی تلگرام داخل برنامه: همیشه ۸ تا ۹ پروکسی سالم، مرتب‌شده بر اساس پینگ روی گوشی خودت\n"
             "💬 پشتیبانی مستقیم از داخل برنامه\n🌐 فارسی، عربی و انگلیسی\n🔔 اعلان‌ها روی گوشی\n"
             "📍 انتخاب سرور (آمریکا ۱ تا ۵) با پینگ هر کدوم، یا اتصال خودکار به بهترین سرور\n⬆️ به‌روزرسانی از داخل خود برنامه",
     "images": [], "ago": 1800},
    {"title": "⚡️ باز شدن سریع‌تر، ۶ تم جدید و پشتیبانی از اندروید ۵",
     "body": "⚡️ چون بعضی از شما گفته بودید برنامه دیر باز می‌شه یا باز نمی‌شه، محیط برنامه رو سریع‌تر کردیم. حالا برنامه توی چند ثانیه باز می‌شه "
             "و همزمان سرورها رو به‌روز می‌کنه و سرعتشون رو می‌سنجه.\n\n"
             "🔘 اتصال خودکار برداشته شد؛ هر وقت خواستید خودتون دکمه‌ی اتصال رو بزنید و سرورتون رو انتخاب کنید.\n\n"
             "🎨 ۶ تم ترکیبی جدید: مشکی‌قرمز، سایبرپانک، شفق قطبی، آتش و یخ، مشکی‌طلایی، فیروزه‌ای\n\n"
             "🎲 هر تمی رو انتخاب کنید همون می‌مونه؛ با گزینه‌ی «رندوم» هر بار یه تم جدید می‌بینید."
             + ANDROID5,
     "images": ["seed_themes.jpg", "seed_theme-picker.jpg"], "ago": 0},
]


def seed():
    """First run: a few entries describing what was added so far."""
    if db.get_setting("news_seeded"):
        return
    os.makedirs(IMG_DIR, exist_ok=True)
    for f in os.listdir(SEED_DIR) if os.path.isdir(SEED_DIR) else []:
        try:
            with open(os.path.join(SEED_DIR, f), "rb") as src, open(os.path.join(IMG_DIR, "seed_" + f), "wb") as dst:
                dst.write(src.read())
        except OSError:
            pass
    now = time.time()
    for e in SEED:
        db.news_add(e["title"], e["body"], e["images"], now - e["ago"])
    db.set_setting("news_seeded", "1")
    db.set_setting("news_android5", "1")


BYPASS_TITLE = "💳 کارت‌به‌کارت با VPN روشن؟ حله!"
BYPASS_BODY = ("تا حالا شده بخوای یه کارت‌به‌کارت بزنی ولی همزمان VPN هم لازم داشته باشی؟ 😅\n"
               "هی VPN رو خاموش کن، برو همراه‌بانک، دوباره روشنش کن… خسته‌کننده‌ست، نه؟\n\n"
               "🎉 خبر خوب: NF VPN این مشکل رو هم حل کرد!\n\n"
               "🔀 از منوی کشویی برو توی «برنامه‌های خارج از VPN» و برنامه‌هایی که نمی‌خوای از VPN رد بشن رو تیک بزن؛ "
               "مثل همراه‌بانک، درگاه پرداخت، اسنپ یا دیوار. اون‌ها با اینترنت معمولی و آی‌پی ایران وصل می‌شن و بقیه‌ی برنامه‌ها با VPN 😎\n\n"
               "😴 حوصله نداری یکی‌یکی پیداشون کنی؟ دکمه‌ی «✨ انتخاب خودکار» رو بزن، خودمون بانک‌ها و برنامه‌های ایرانی رو برات پیدا و اوکی می‌کنیم. "
               "فقط «ذخیره» رو بزن و تمام!\n\n"
               "حالا هم کارت‌به‌کارتت رو بزن، هم تلگرام و اینستات وصل بمونه 💜")


UI2_TITLE = "✨ NF VPN با ظاهر کاملاً جدید + «اشتراک من»"
UI2_BODY = ("NF VPN از سر تا پا عوض شد! 😍\n\n"
            "🌌 ظاهر جدید و حرفه‌ای: تم سرمه‌ای «کیهانی» با ستاره‌ها، دکمه‌ی اتصال وسط مدار که موقع اتصال می‌چرخه و وقتی وصل شدی سبز می‌شه، "
            "تایمر بزرگ و نمودار زنده‌ی سرعت دانلود و آپلود.\n\n"
            "🧭 دیگه لازم نیست دنبال چیزی بگردی؛ همه‌چی توی ۵ تب پایین صفحه‌ست: خانه، سرورها، پروکسی تلگرام، ابزارها و تنظیمات.\n\n"
            "📍 صفحه‌ی سرورها: همه‌ی سرورها مرتب بر اساس پینگ، با پرچم، نوع اتصال و قدرت سیگنال.\n\n"
            "👑 اشتراک من: از ما یا هر جای دیگه اشتراک خریدی؟ لینک سابت رو توی برنامه بذار؛ همه‌ی کانفیگ‌هات با همون اسم و پرچم میان، "
            "حجم و روزهای باقی‌مونده‌ت رو می‌بینی و خط‌های اطلاعاتی بی‌خود (حجم، روز، «هر روز آپدیت کنید») حذف می‌شن. اشتراکت هم خودکار به‌روز می‌شه 🔄\n\n"
            "🎨 تم‌های قبلی و حالت رندوم هم هنوز هستن؛ از تب تنظیمات عوضشون کن.\n\n"
            "⬆️ برای گرفتن نسخه‌ی جدید، از منوی کشویی برنامه «بررسی به‌روزرسانی» رو بزن 💜")


B6_TITLE = '⚡ وصل شدن از منوی بالای گوشی + VPN خودکار با برنامه\u200cها'
B6_BODY = 'یه آپدیت پر از چیزای باحال 😍\n\n📲 <b>دکمه\u200cی NF VPN توی منوی بالای گوشی</b>\nمنوی کرکره\u200cای رو بکش پایین، روی ✏️ (ویرایش) بزن و دکمه\u200cی NF VPN رو اضافه کن. از اون به بعد <b>با یه لمس وصل</b> می\u200cشی و با یه لمس دیگه قطع، بدون اینکه برنامه رو باز کنی.\n\n🔀 <b>دکمه\u200cی «سوییچ» توی اعلان</b>\nسرعتت افت کرد؟ توی اعلان بالای گوشی «⚡ سوییچ» رو بزن تا خودش همه\u200cی سرورها رو تست کنه و به <b>سریع\u200cترین</b> وصل بشه.\n\n⚡ <b>VPN خودکار با برنامه\u200cها</b>\nاز «ابزارها» هر برنامه\u200cای که می\u200cخوای (اینستاگرام، تلگرام، یوتیوب…) رو انتخاب کن. یه آیکون ⚡ مخصوص روی صفحه\u200cی گوشیت ساخته می\u200cشه که <b>اول VPN رو روشن می\u200cکنه، بعد برنامه رو باز می\u200cکنه</b>. نه دسترسی اضافه\u200cای می\u200cخواد، نه باتری مصرف می\u200cکنه 🔋\n\n🔗 <b>کانفیگ تکی هم قبوله</b>\nتوی «اشتراک من» حالا علاوه بر لینک ساب، می\u200cتونی کانفیگ تکی (vless، vmess، trojan، ss) هم بذاری، حتی چند تا با هم.\n\n👑 <b>طرح جدید «اشتراک من»</b>\nیه حلقه\u200cی جدید و تمیز برای حجم باقی\u200cمونده، به\u200cعلاوه\u200cی دکمه\u200cهای «خرید کانفیگ اختصاصی» و «مزایای اشتراک پولی».\n\n🔒 <b>VPN با بستن برنامه قطع نمی\u200cشه</b>\nاگه برنامه رو از لیست برنامه\u200cهای باز بکشی و ببندی، VPN وصل می\u200cمونه.\n\n🛠 <b>رفع مشکل</b>\nروی بعضی گوشی\u200cهای قدیمی\u200cتر دکمه\u200cی وسط صفحه دیده نمی\u200cشد؛ درست شد. مشکل «عضو کانال شدم ولی باز می\u200cگه عضو شو» هم برطرف شد.'
B5_TITLE = '📡 اسکنر حرفه\u200cای IP تمیز اومد!'
B5_BODY = 'رفیق، اگه اینترنتت اذیت می\u200cکنه و وصل نمی\u200cشی، این آپدیت مال توئه 💪\n\n📡 <b>اسکنر IP تمیز</b> (تب جدید پایین صفحه)\nخود برنامه همه\u200cی رنج\u200cهای <b>فستلی</b> و <b>کلودفلر</b> رو اسکن می\u200cکنه و بهترین IP رو مخصوص <b>اینترنت خودت</b> پیدا می\u200cکنه. ایرانسل، همراه اول، مخابرات یا هرچی که باشه، خودش تشخیص می\u200cده 📶\n\n🔬 <b>تست واقعی، نه فقط پینگ</b>\nهر IP سه بار با کانفیگ واقعی تست می\u200cشه و پینگ، نوسان و افت بسته\u200cش اندازه\u200cگیری می\u200cشه. بعد با برچسب «عالی / خوب / متوسط» مرتب می\u200cشن.\n\n⚡ <b>سریع یا کامل</b>\nحالت سریع حدود یه دقیقه طول می\u200cکشه و حالت کامل دقیق\u200cتره.\n\n✅ <b>یه دکمه، همه\u200cی کانفیگ\u200cها</b>\nبا «جایگزینی در کانفیگ\u200cهای NF VPN» بهترین IPها روی همه\u200cی سرورها، چه رایگان چه اشتراک خودت، قرار می\u200cگیرن. هر وقت هم خواستی با یه دکمه برمی\u200cگرده به حالت قبل.\n\n👥 <b>IPهای پیشنهادی کاربرها</b>\nIPهایی که بقیه با <b>همون اینترنت تو</b> تمیز پیدا کردن، اول از همه برات تست می\u200cشن. اگه IP تمیزت یه روز جواب نداد، برنامه خودش پیشنهاد جدید می\u200cده.\n\n⏻ <b>دکمه\u200cی پاور جدید</b> وسط صفحه\u200cی اصلی، با همون حالت پر شدن آب 🌊\n🖼 <b>پس\u200cزمینه\u200cها</b> هم درست شدن و حالا بدون مشکل عوض می\u200cشن.\n\nاسکنر رو امتحان کن و بگو چند تا IP تمیز پیدا کردی 😎'
B4_TITLE = '💧 دایره\u200cی NF مثل لیوان آب پر می\u200cشه + قطع اتصال از نوار اعلان'
B4_BODY = 'سلام رفیق 👋 یه آپدیت تمیز و کاربردی:\n\n💧 <b>طراحی جدید دکمه\u200cی اتصال</b>\nبیضی\u200cها رفتن؛ حالا وسط صفحه یه دایره با «NF» هست. قطعی خالیه، موقع وصل شدن آب توش بالا میاد و وقتی وصل شدی پر و سبز می\u200cشه 🌊\n\n⏹ <b>قطع اتصال از نوار اعلان</b>\nمنوی بالای گوشی رو بکش پایین و دکمه\u200cی «قطع اتصال» رو بزن؛ لازم نیست برنامه رو باز کنی.\n\n↩️ <b>دکمه\u200cی برگشت درست شد</b>\nدیگه از برنامه پرت نمی\u200cشی بیرون؛ اول صفحه\u200cی باز بسته می\u200cشه، بعد میای صفحه\u200cی اصلی.\n\n🔁 <b>عوض کردن «رایگان» و «اشتراک من» بدون قطعی</b>\nوسط اتصال بین دو بخش جابه\u200cجا شو؛ VPN وصل می\u200cمونه.\n\n🔋 <b>مصرف باتری کمتر</b>\nوقتی صفحه خاموشه، سرعت\u200cسنج اعلان استراحت می\u200cکنه و برنامه پشت صحنه کار اضافه نمی\u200cکنه.\n\n🌐 <b>ترجمه\u200cی کامل انگلیسی و عربی</b>\nدانلود/آپلود، مشخصات پروکسی و اسم فونت\u200cها هم ترجمه شدن و عددها توی انگلیسی لاتین نشون داده می\u200cشن.'
B3_TITLE = "🎯 اتصال به همون سروری که می‌خوای + سرعت زنده توی اعلان + ۲۰ فونت جدید"
B3_BODY = ("کلی چیز تازه آوردیم، بریم ببینیم 👇\n\n"
           "🎯 حالا هر سروری رو انتخاب کنی، دقیقاً به همون وصل می‌شی. دیگه برنامه خودش سرت رو نمی‌گردونه و نمی‌پره روی یه سرور دیگه؛ "
           "اگه اون سرور جواب نداد بهت می‌گه تا خودت یکی دیگه انتخاب کنی. (اگه «اتصال خودکار» رو بزنی، مثل قبل خودش بهترینو پیدا می‌کنه ⚡)\n\n"
           "📶 سرعت لحظه‌ای دانلود و آپلود رو توی نوار اعلان بالای گوشیت ببین؛ هر ثانیه به‌روز می‌شه، بدون اینکه برنامه رو باز کنی.\n\n"
           "🔤 ۲۰ تا فونت فارسی خوشگل! پیش‌فرض یه ترکیب دلبره (تیترها بردیا، متن‌ها باران) و از «تنظیمات ← فونت برنامه» می‌تونی هر کدوم رو خواستی انتخاب کنی: "
           "کامران، حمید، دعوت، الهام، علم، هلال، آسمان، اصفهان و…\n\n"
           "🧹 صفحه‌ی اصلی مرتب‌تر شد: نوشته‌ی «متصل» و تایمر کوچیک‌تر شدن و به جای نمودار، حجم دانلود و آپلود همین اتصال رو ساده می‌بینی.\n\n"
           "🛰 پروکسی تلگرام (توی برنامه و مینی‌اپ): همیشه ۱۰ تا پروکسی سالم، مرتب از کمترین پینگ به بیشترین، بدون تکرار؛ "
           "هیچ دو تا پروکسی‌ای روی یه آی‌پی نیستن. هر کدوم هم دو تا دکمه داره: «مشخصات» (سرور، پورت، سکرت و لینک با دکمه‌ی کپی) و «اتصال».\n\n"
           "🆕 تازه‌ها توی خود تلگرام: توی ربات دکمه‌ی «🆕 تازه‌های برنامه» رو بزن تا تغییرات با عکس‌هاش همون‌جا برات بیاد؛ با «خبر قبلی/بعدی» هم بین خبرها جابه‌جا شو.\n\n"
           "❤️ به مناسبت روز مادر، موقع باز شدن برنامه یه تبریک کوچیک هم می‌بینید. روز همه‌ی مادرهای مهربون مبارک 🌹\n\n"
           "⬆️ برای گرفتن نسخه‌ی جدید، از برنامه «بررسی به‌روزرسانی» رو بزن 💜")


def migrate():
    """Adds later notes to the already-published seed entry (servers that seeded before them)."""
    if not db.get_setting("news_android5"):
        db.set_setting("news_android5", "1")
        for it in db.news_list(200):
            if it["title"].startswith("⚡️ باز شدن سریع") and "اندروید ۵" not in (it["body"] or ""):
                db.news_update(it["id"], "⚡️ باز شدن سریع‌تر، ۶ تم جدید و پشتیبانی از اندروید ۵", (it["body"] or "") + ANDROID5)
                break
    if not db.get_setting("news_bypass"):
        db.set_setting("news_bypass", "1")
        img = []
        try:
            os.makedirs(IMG_DIR, exist_ok=True)
            with open(os.path.join(SEED_DIR, "bypass.jpg"), "rb") as src, open(os.path.join(IMG_DIR, "seed_bypass.jpg"), "wb") as dst:
                dst.write(src.read())
            img = ["seed_bypass.jpg"]
        except OSError:
            pass
        db.news_add(BYPASS_TITLE, BYPASS_BODY, img)
    if not db.get_setting("news_ui2"):
        db.set_setting("news_ui2", "1")
        imgs = []
        for f in ("ui2_home.jpg", "ui2_sub.jpg", "ui2_servers.jpg", "ui2_tools.jpg"):
            try:
                os.makedirs(IMG_DIR, exist_ok=True)
                with open(os.path.join(SEED_DIR, f), "rb") as src, open(os.path.join(IMG_DIR, "seed_" + f), "wb") as dst:
                    dst.write(src.read())
                imgs.append("seed_" + f)
            except OSError:
                pass
        db.news_add(UI2_TITLE, UI2_BODY, imgs)
    if not db.get_setting("news_b3"):
        db.set_setting("news_b3", "1")
        imgs = []
        for f in ("b3_conn.jpg", "b3_fonts.jpg", "b3_proxy.jpg", "b3_mother.jpg"):
            try:
                os.makedirs(IMG_DIR, exist_ok=True)
                with open(os.path.join(SEED_DIR, f), "rb") as src, open(os.path.join(IMG_DIR, "seed_" + f), "wb") as dst:
                    dst.write(src.read())
                imgs.append("seed_" + f)
            except OSError:
                pass
        db.news_add(B3_TITLE, B3_BODY, imgs)
    if not db.get_setting("news_b4"):
        db.set_setting("news_b4", "1")
        imgs = []
        for f in ("b4_off.jpg", "b4_busy.jpg", "b4_on.jpg"):
            try:
                os.makedirs(IMG_DIR, exist_ok=True)
                with open(os.path.join(SEED_DIR, f), "rb") as src, open(os.path.join(IMG_DIR, "seed_" + f), "wb") as dst:
                    dst.write(src.read())
                imgs.append("seed_" + f)
            except OSError:
                pass
        db.news_add(B4_TITLE, B4_BODY, imgs)
    if not db.get_setting("news_b5"):
        db.set_setting("news_b5", "1")
        imgs = []
        for f in ("b5_scan.jpg", "b5_result.jpg", "b5_power.jpg"):
            try:
                os.makedirs(IMG_DIR, exist_ok=True)
                with open(os.path.join(SEED_DIR, f), "rb") as src, open(os.path.join(IMG_DIR, "seed_" + f), "wb") as dst:
                    dst.write(src.read())
                imgs.append("seed_" + f)
            except OSError:
                pass
        db.news_add(B5_TITLE, B5_BODY, imgs)
    if not db.get_setting("news_b6"):
        db.set_setting("news_b6", "1")
        imgs = []
        for f in ("b6_sub.jpg", "b6_auto.jpg", "b6_vip.jpg"):
            try:
                os.makedirs(IMG_DIR, exist_ok=True)
                with open(os.path.join(SEED_DIR, f), "rb") as src, open(os.path.join(IMG_DIR, "seed_" + f), "wb") as dst:
                    dst.write(src.read())
                imgs.append("seed_" + f)
            except OSError:
                pass
        db.news_add(B6_TITLE, B6_BODY, imgs)


def image_path(name):
    if not NAME_RE.match(name or ""):
        return None
    p = os.path.join(IMG_DIR, name)
    return p if os.path.isfile(p) else None


def save_image(data, nid, n, ext="jpg"):
    os.makedirs(IMG_DIR, exist_ok=True)
    name = f"n{nid}_{n}_{int(time.time())}.{ext}"
    with open(os.path.join(IMG_DIR, name), "wb") as f:
        f.write(data)
    return name


def items():
    return [{"id": i["id"], "title": i["title"], "body": i["body"] or "", "images": ["/news/img/" + x for x in i["images"]],
             "ts": i["created_at"]} for i in db.news_list()]
