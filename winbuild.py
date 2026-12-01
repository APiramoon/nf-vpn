"""Makes the Windows version of the app: a zip with NF VPN.exe (prebuilt, windows/NF-VPN.exe), the same app page
as the phone app, this server's address + certificate, and the official Xray core for Windows (downloaded once from
github.com/XTLS/Xray-core and kept for two weeks)."""
import asyncio
import base64
import json
import os
import shutil
import time
import urllib.request
import zipfile

import config as C
from icons import LOGO

HERE = os.path.dirname(os.path.abspath(__file__))
WIN = os.path.join(HERE, "windows")
CORE_DIR = os.path.join(C.DATA_DIR, "win_core")
CORE_FILES = ("xray.exe", "geoip.dat", "geosite.dat", "wintun.dll")
MAGIC = b"NFVPN-PAYLOAD-v1"
# the two Windows builds: (setup name, program exe, setup stub, Xray zip)
TARGETS = {
    "win": ("NF-VPN-Setup", "NF-VPN.exe", "NF-VPN-Setup-stub.exe", "Xray-windows-64.zip"),        # Windows 10 / 11
    "win7": ("NF-VPN-Setup-Win7", "NF-VPN-win7.exe", "NF-VPN-Setup-win7-stub.exe", "Xray-win7-32.zip"),  # 7 / 8 / 8.1
}
EXE = os.path.join(WIN, "NF-VPN.exe")
TOP = "NF VPN"

README = """NF VPN برای ویندوز
==================

۱. همه‌ی فایل‌های این zip را در یک پوشه استخراج کنید (Extract All).
   از داخل خود zip اجرا نکنید.
۲. فایل «NF VPN.exe» را اجرا کنید.
   اگر ویندوز پیام «Windows protected your PC» داد:
   روی More info و بعد Run anyway بزنید.
۳. پنجره‌ی برنامه باز می‌شود؛ دقیقاً مثل برنامه‌ی گوشی، دکمه‌ی وسط را بزنید.

• برنامه پروکسی ویندوز را تنظیم می‌کند؛ مرورگرها، تلگرام دسکتاپ و بیشتر برنامه‌ها از VPN رد می‌شوند.
• با بستن پنجره، اتصال قطع می‌شود و تنظیمات اینترنت ویندوز به حالت قبل برمی‌گردد.
• برای ارسال به گوشی یا کامپیوتر دیگر در همان وای‌فای، از بخش «اشتراک با کامپیوتر و گوشی» استفاده کنید.
• هسته‌ی اتصال: Xray-core (github.com/XTLS/Xray-core)
• کد برنامه: github.com/nufilter/nf-vpn

کانال ما: t.me/NUFiLTER
"""


def _core_ok(path):
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
        return all(n in names for n in CORE_FILES)
    except (zipfile.BadZipFile, OSError):
        return False


def get_core(log, name="Xray-windows-64.zip"):
    """Path of an official Xray zip for Windows (downloaded again when older than 14 days)."""
    os.makedirs(CORE_DIR, exist_ok=True)
    CORE_ZIP = os.path.join(CORE_DIR, name)
    have = _core_ok(CORE_ZIP)
    if have and time.time() - os.path.getmtime(CORE_ZIP) < 14 * 86400:
        return CORE_ZIP
    part = CORE_ZIP + ".part"
    try:
        log.append("== downloading " + name)
        req = urllib.request.Request("https://github.com/XTLS/Xray-core/releases/latest/download/" + name, headers={"User-Agent": "NFVPN-builder"})
        with urllib.request.urlopen(req, timeout=300) as r, open(part, "wb") as f:
            shutil.copyfileobj(r, f)
        if _core_ok(part):
            os.replace(part, CORE_ZIP)
            log.append(f"core: {os.path.getsize(CORE_ZIP) // 1048576} MB")
            return CORE_ZIP
        log.append("core: downloaded file is not a valid Xray zip")
    except Exception as e:
        log.append(f"core download: {e!r}")
    try:
        os.remove(part)
    except OSError:
        pass
    return CORE_ZIP if have else None  # an older copy still works


def make_zip(out, core_zip, name, host, port, cert_pem, ui_html, version="", version_code=0, exe=None, top=TOP + "/"):
    """The program folder as a zip (top = folder inside the zip; "" for the setup's payload)."""
    fonts = os.path.join(HERE, "appfonts")
    TOPD = top.rstrip("/")
    with zipfile.ZipFile(out + ".part", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(exe or EXE, f"{top}{TOP}.exe")
        with zipfile.ZipFile(core_zip) as cz:
            for n in cz.namelist():
                if n in CORE_FILES or n.upper() in ("LICENSE", "LICENSE-WINTUN", "README.MD"):
                    z.writestr(f"{top}core/{n}", cz.read(n))
        z.writestr(f"{top}app/index.html", ui_html)
        if cert_pem:
            z.writestr(f"{top}app/server.pem", cert_pem)
        with open(os.path.join(HERE, "extra_roots.pem"), encoding="utf-8") as f:
            z.writestr(f"{top}app/extra_roots.pem", f.read())
        z.writestr(f"{top}app/config.json", json.dumps({"host": host, "port": port, "name": name, "version": version,
                                                      "vc": int(version_code), "platform": "windows"}, ensure_ascii=False))
        z.writestr(f"{top}app/logo.png", base64.b64decode(LOGO))
        if os.path.isdir(fonts):
            for fn in sorted(os.listdir(fonts)):
                z.write(os.path.join(fonts, fn), f"{top}app/fonts/{fn}")
        if top:
            z.writestr(f"{top}README-FA.txt", README.replace("\n", "\r\n").encode("utf-8-sig"))
    os.replace(out + ".part", out)
    return out


def make_setup(out, stub, payload_zip):
    """setup exe = setup program + payload zip + footer (magic, offset, size)."""
    import struct
    with open(out + ".part", "wb") as o:
        with open(stub, "rb") as f:
            shutil.copyfileobj(f, o)
        off = o.tell()
        with open(payload_zip, "rb") as f:
            shutil.copyfileobj(f, o)
        size = o.tell() - off
        o.write(MAGIC + struct.pack("<QQ", off, size))
    os.replace(out + ".part", out)
    return out


def build_setup(target, out_dir, core_zip, name, host, port, cert_pem, ui_html, version, version_code):
    sname, exe, stub, _ = TARGETS[target]
    pz = os.path.join(out_dir, f".payload-{target}.zip")
    make_zip(pz, core_zip, name, host, port, cert_pem, ui_html, version, version_code, exe=os.path.join(WIN, exe), top="")
    out = make_setup(os.path.join(out_dir, f"{sname}-{version}.exe"), os.path.join(WIN, stub), pz)
    os.remove(pz)
    return out


async def build(name, host, port, cert_path, ui_html, version_code, version_name):
    """Returns ({target: setup exe path}, log). Targets: "win" (Windows 10/11, 64-bit), "win7" (7/8/8.1)."""
    log = []
    loop = asyncio.get_running_loop()
    with open(cert_path, encoding="utf-8") as f:
        cert = f.read()
    out = {}
    for target, (sname, exe, stub, corename) in TARGETS.items():
        if not (os.path.exists(os.path.join(WIN, exe)) and os.path.exists(os.path.join(WIN, stub))):
            log.append(f"{target}: windows/{exe} or {stub} missing")
            continue
        core = await loop.run_in_executor(None, get_core, log, corename)
        if not core:
            log.append(f"{target}: Xray core ({corename}) could not be downloaded")
            continue
        try:
            p = await loop.run_in_executor(None, build_setup, target, C.DATA_DIR, core, name, host, port, cert, ui_html,
                                           version_name, version_code)
            out[target] = p
            log.append(f"{target}: {os.path.basename(p)} {os.path.getsize(p) // 1048576} MB")
        except Exception as e:
            log.append(f"{target}: {e!r}")
    return out, "\n".join(log)
