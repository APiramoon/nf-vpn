# NF VPN — نسخه‌ی آرچ لینوکس (Arch Linux)

کلاینت دسکتاپ NF VPN برای آرچ لینوکس (و توزیع‌های مبتنی بر آرچ مثل Manjaro و EndeavourOS) بر پایه‌ی هسته‌ی رسمی `xray` از مخزن `[extra]`.

## نصب سریع · Quick Install

```bash
git clone https://github.com/nufilter/nf-vpn.git
cd nf-vpn/arch
bash install-arch.sh
```

یا ساخت پکیج با `makepkg`:
```bash
cd arch
makepkg -si
```

## اجرا · Running

```bash
nf-vpn
```

یا از منوی برنامه‌ها **NF VPN** را باز کنید.

برای اجرای بدون پنجره (حالت سرویس/هدلس):
```bash
nf-vpn --headless --port 18080
```

## پیش‌نیازها · Dependencies
- `python`, `xray`, `iproute2`, `nftables`
- اختیاری (برای پنجره‌ی نیتیو GTK/WebKit2): `python-gobject`, `webkit2gtk-4.1`, `gtk3`
- اختیاری (برای TUN و Kill Switch): `polkit`
