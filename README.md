# NF VPN

فیلترشکن رایگان و متن‌باز کانال [@NUFiLTER](https://t.me/NUFiLTER): برنامه‌ی اندروید و ویندوز بر پایه‌ی هسته‌ی Xray، یک وب‌اپ برای آیفون، و یک ربات تلگرام که همه‌چیز رو مدیریت می‌کنه.

A free, open-source VPN: an Android app and a Windows app built on the Xray core, a web app for iPhone, and a Telegram bot that runs it all on top of a [Marzban](https://github.com/Gozargah/Marzban) panel.

## دانلود · Download
📲 **[دانلود NF VPN نسخه‌ی 1.26 (اندروید ۵ به بالا)](https://github.com/nufilter/nf-vpn/raw/main/releases/NF-VPN-1.26.apk)**

💻 **[دانلود NF VPN ویندوز ۱۰ و ۱۱ (فایل نصبی ۶۴ بیتی)](https://github.com/nufilter/nf-vpn/raw/main/releases/NF-VPN-Setup-1.26.exe)**

💻 **[دانلود NF VPN ویندوز ۷، ۸ و ۸.۱ (فایل نصبی، ۳۲ و ۶۴ بیتی)](https://github.com/nufilter/nf-vpn/raw/main/releases/NF-VPN-Setup-Win7-1.26.exe)**

> فایل‌های ویندوز امضای دیجیتال ندارن؛ اگه ویندوز پیام «Windows protected your PC» داد، روی **More info** و بعد **Run anyway** بزن.

برای اطمینان از اصل بودن فایل‌ها، هش SHA-256 رو مقایسه کن:
```
dbea5f3252e9dc518b63d2c76ac771ef5c8188dd53fdab29db1345866964d965  NF-VPN-1.26.apk
965e1d6ed94a1646b60a44a6c8647ed4ec36e22587e84d794bcbd0dffe42c642  NF-VPN-Setup-1.26.exe
8f286131302989f06b9a18ecb3461c7602dff6d087dc185f62eebcf94d23d952  NF-VPN-Setup-Win7-1.26.exe
```
آخرین نسخه همیشه از ربات [@freeappnfvpnbot](https://t.me/freeappnfvpnbot) هم در دسترسه.

## امکانات · Features
- **اپ اندروید** (اندروید ۵ به بالا): اتصال با یک دکمه، سرعت لحظه‌ای در نوار اعلان با دکمه‌های «قطع اتصال» و «سوییچ به سریع‌ترین سرور»، انتخاب سرور، تست پینگ واقعی
- **دکمه‌ی منوی کرکره‌ای** (Quick Settings Tile): وصل و قطع با یه لمس بدون باز کردن برنامه
- **VPN خودکار با برنامه‌ها**: میانبر «برنامه + VPN» روی صفحه‌ی گوشی که اول وصل می‌شه بعد برنامه رو باز می‌کنه (بدون هیچ دسترسی اضافه)
- **وصل موندن بعد از بستن برنامه**: اگه سیستم سرویس رو ببنده، خودکار دوباره وصل می‌شه
- **اشتراک من**: لینک ساب هر پنلی (base64، متنی یا JSON) یا **کانفیگ تکی** (vless، vmess، trojan، ss)؛ کانفیگ‌های اطلاعاتی (حجم/زمان) خودکار حذف می‌شن
- **اسپلیت تانل**: برنامه‌های بانکی و ایرانی بیرون از VPN
- **اشتراک‌گذاری اینترنت** VPN با کامپیوتر و آیفون از طریق شبکه‌ی محلی
- **📡 اسکنر IP تمیز حرفه‌ای** برای فستلی و کلودفلر: اسکن همه‌ی رنج‌های رسمی، تست واقعی با Xray (پینگ، نوسان و افت بسته در ۳ نوبت)، تشخیص خودکار اپراتور، IPهای پیشنهادی کاربرهای همون اپراتور، و جایگزینی IP تمیز در همه‌ی کانفیگ‌ها با یه دکمه
- **۱۰ پروکسی تلگرام** فعال، یکی برای هر IP، مرتب‌شده بر اساس پینگ
- سه زبان (فارسی، عربی، انگلیسی)، تم‌ها، فونت‌ها و پس‌زمینه‌ی دلخواه
- **💻 برنامه‌ی ویندوز** (۷ تا ۱۱): همون ظاهر و امکانات اپ اندروید، با فایل نصبی اختصاصی (نصب، به‌روزرسانی و حذف با صفحه‌ی متحرک، میانبر منوی استارت و دسکتاپ، ثبت در Apps & features)
  - **اتصال کل سیستم (TUN)**: همه‌ی برنامه‌ها و بازی‌ها از VPN رد می‌شن؛ با یک سرویس ویندوز، بدون نیاز به اجرای برنامه با دسترسی ادمین
  - **قفل ضد نشت (Kill Switch)** با فیلترهای Windows Filtering Platform خود Xray: وقتی وصلی هیچ برنامه‌ای جز از داخل تونل به اینترنت راه نداره؛ DNS و IPv6 هم بسته‌ان
  - نمایش آی‌پی، کشور و ISPای که سایت‌ها می‌بینن، و **تست نشت آی‌پی و DNS** داخل برنامه
  - حالت پروکسی سیستم به‌عنوان جایگزین، اجرا با روشن شدن ویندوز
- **🍏 برنامه‌ی آیفون** (وب‌اپ روی صفحه‌ی اصلی): ورود با تلگرام و افزودن همه‌ی سرورها با یه لمس به Happ، V2Box یا Streisand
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

## ساخت نسخه‌ی ویندوز · Building for Windows
کد برنامه‌ی ویندوز در [`windows/src`](windows/src) و فایل نصبی در [`windows/setup`](windows/setup) هست (Go، فقط کتابخونه‌ی استاندارد و `golang.org/x/sys`). برنامه همون صفحه‌ی اپ اندروید رو توی یه پنجره‌ی Edge نشون می‌ده و هسته‌ی رسمی [Xray-core](https://github.com/XTLS/Xray-core) رو اجرا می‌کنه. ربات موقع ساخت، Xray و Wintun رو از گیتهاب می‌گیره و برنامه رو به فایل نصبی اضافه می‌کنه (`winbuild.py`).

```bash
cd windows/src   && GOOS=windows GOARCH=amd64 go build -ldflags "-s -w -H windowsgui" -o ../NF-VPN.exe .
cd windows/setup && GOOS=windows GOARCH=amd64 go build -ldflags "-s -w -H windowsgui" -o ../NF-VPN-Setup-stub.exe .
```
برای ویندوز ۷ و ۸ (`GOARCH=386`) باید با Go ۱.۲۴ وصله‌شده ساخته بشه (جایگزین `ProcessPrng` با `RtlGenRandom` و `LoadLibraryW`)، چون Go از ۱.۲۱ به بعد ویندوز ۷ رو پشتیبانی نمی‌کنه.

## فونت‌ها · Fonts
فونت‌های IBM Plex، Sora و JetBrains Mono تحت مجوز SIL OFL 1.1 همراه پروژه هستن ([`appfonts/LICENSES.txt`](appfonts/LICENSES.txt)). فونت‌های فارسی دیگه (`appfonts/f-*.woff`) همراه مخزن نیستن؛ اگه مجوز استفاده‌شون رو داری، داخل `appfonts/` بذارشون.

## امنیت · Security
فایل‌های `.env` و پوشه‌ی `data/` (پایگاه داده و کلید امضا) هرگز نباید وارد گیت بشن؛ `.gitignore` جلوشون رو می‌گیره.

## مجوز · License
[GPL-3.0](LICENSE): آزادی که کد رو بخونی، تغییر بدی و منتشر کنی، به شرط اینکه نسخه‌ی تغییریافته هم متن‌باز بمونه.
