# NF VPN

فیلترشکن رایگان و متن‌باز کانال [@NUFiLTER](https://t.me/NUFiLTER): یک برنامه‌ی اندروید بر پایه‌ی هسته‌ی Xray، یک وب‌اپ برای آیفون و کامپیوتر، و یک ربات تلگرام که همه‌چیز رو مدیریت می‌کنه.

A free, open-source VPN: an Android app built on the Xray core, a web app for iPhone/PC, and a Telegram bot that runs it all on top of a [Marzban](https://github.com/Gozargah/Marzban) panel.

## دانلود · Download
📲 **[دانلود NF VPN نسخه‌ی 1.24 (اندروید ۵ به بالا)](https://github.com/nufilter/nf-vpn/raw/main/releases/NF-VPN-1.24.apk)**

برای اطمینان از اصل بودن فایل، هش SHA-256 رو مقایسه کن:
```
1418413858a3941b76b5f2840ab7363294e820cd819ba69fe3c29e48e88781fa
```
آخرین نسخه همیشه از ربات [@freeappnfvpnbot](https://t.me/freeappnfvpnbot) هم در دسترسه.

## امکانات · Features
- **اپ اندروید** (اندروید ۵ به بالا): اتصال با یک دکمه، سرعت لحظه‌ای در نوار اعلان و قطع اتصال از همون‌جا، انتخاب سرور، تست پینگ واقعی
- **اشتراک من**: لینک ساب هر پنلی رو وارد کن (base64، متنی یا JSON)؛ کانفیگ‌های اطلاعاتی (حجم/زمان) خودکار حذف می‌شن
- **اسپلیت تانل**: برنامه‌های بانکی و ایرانی بیرون از VPN
- **اشتراک‌گذاری اینترنت** VPN با کامپیوتر و آیفون از طریق شبکه‌ی محلی
- **۱۰ پروکسی تلگرام** فعال، یکی برای هر IP، مرتب‌شده بر اساس پینگ
- سه زبان (فارسی، عربی، انگلیسی)، تم‌ها، فونت‌ها و پس‌زمینه‌ی دلخواه
- **ربات تلگرام**: کانفیگ رایگان روزانه، کانفیگ آیفون، پشتیبانی تیکتی، آموزش و سوالات متداول، اخبار تغییرات، ارسال اعلان به گوشی کاربرها، ساخت خودکار APK

## نصب سرور · Server setup
روی یک سرور لینوکس (اوبونتو/دبیان) با پایتون ۳.۸ به بالا:
```bash
git clone https://github.com/nufilter/nf-vpn.git
cd nf-vpn
sudo bash install.sh
```
`install.sh` اطلاعات ربات و پنل رو می‌پرسه و فایل `.env` رو می‌سازه (نمونه: [`.env.example`](.env.example)). ربات فقط از کتابخونه‌ی استاندارد پایتون استفاده می‌کنه.

## ساخت اپ اندروید · Building the APK
`vpn_build.py` بدون Gradle، با ابزارهای خود Android SDK (aapt2، javac، d8، apksigner) اپ رو می‌سازه. هسته‌ی Xray (`libv2ray.aar` از [AndroidLibXrayLite](https://github.com/2dust/AndroidLibXrayLite)) موقع ساخت دانلود می‌شه. ساخت از داخل پنل ادمین ربات انجام می‌شه.

> ⚠️ کلید امضا (`data/release.keystore`) بار اول ساخته می‌شه. ازش نسخه‌ی پشتیبان بگیر و هیچ‌وقت منتشرش نکن؛ بدون اون کاربرها نمی‌تونن آپدیت کنن.

## فونت‌ها · Fonts
فونت‌های IBM Plex، Sora و JetBrains Mono تحت مجوز SIL OFL 1.1 همراه پروژه هستن ([`appfonts/LICENSES.txt`](appfonts/LICENSES.txt)). فونت‌های فارسی دیگه (`appfonts/f-*.woff`) همراه مخزن نیستن؛ اگه مجوز استفاده‌شون رو داری، داخل `appfonts/` بذارشون.

## امنیت · Security
فایل‌های `.env` و پوشه‌ی `data/` (پایگاه داده و کلید امضا) هرگز نباید وارد گیت بشن؛ `.gitignore` جلوشون رو می‌گیره.

## مجوز · License
[GPL-3.0](LICENSE): آزادی که کد رو بخونی، تغییر بدی و منتشر کنی، به شرط اینکه نسخه‌ی تغییریافته هم متن‌باز بمونه.
