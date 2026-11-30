"""Builds the free VPN Android app on this server, without Gradle:
aapt2 -> javac -> d8 -> zip native libs -> zipalign -> apksigner.

Everything it needs is set up on first use: a JDK 17, the Android SDK (cmdline-tools, a platform, build-tools)
and the Xray core library (libv2ray.aar from 2dust/AndroidLibXrayLite)."""
import asyncio
import base64
import json
import os
import shutil
import urllib.request
import zipfile

import config as C
from icons import ICONS, LOGO, NOTIFY, SPLASH

WORK = os.path.join(C.DATA_DIR, "android_build")
AAR_TAGS = ["v26.11.9", "latest"]  # pinned version first; "latest" as a fallback
AAR_DIR = os.path.join(C.DATA_DIR, "xray_core")
CMDLINE_TOOLS = "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip"

MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="__PKG__">
    <uses-permission android:name="android.permission.INTERNET"/>
    <uses-permission android:name="android.permission.VIBRATE"/>
    <uses-permission android:name="android.permission.ACCESS_NETWORK_STATE"/>
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE"/>
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_SPECIAL_USE"/>
    <uses-permission android:name="android.permission.POST_NOTIFICATIONS"/>
    <queries>
        <intent><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent>
    </queries>
    <application android:label="@string/app_name" android:icon="@mipmap/ic_launcher" android:allowBackup="false"
        android:extractNativeLibs="true" android:theme="@android:style/Theme.Material.NoActionBar">
        <activity android:name=".MainActivity" android:exported="true" android:launchMode="singleTask"
            android:configChanges="orientation|screenSize|keyboardHidden|uiMode" android:screenOrientation="portrait">
            <intent-filter>
                <action android:name="android.intent.action.MAIN"/>
                <category android:name="android.intent.category.LAUNCHER"/>
            </intent-filter>
        </activity>
        <service android:name=".NotifyJob" android:permission="android.permission.BIND_JOB_SERVICE" android:exported="false"/>
        <activity android:name=".AutoLaunch" android:exported="true" android:excludeFromRecents="true" android:noHistory="true"
            android:taskAffinity="" android:theme="@android:style/Theme.Translucent.NoTitleBar"/>
        <service android:name=".QsTile" android:exported="true" android:label="@string/app_name" android:icon="@drawable/ic_notify"
            android:permission="android.permission.BIND_QUICK_SETTINGS_TILE">
            <intent-filter><action android:name="android.service.quicksettings.action.QS_TILE"/></intent-filter>
        </service>
        <service android:name=".VpnSvc" android:exported="false" android:stopWithTask="false" android:permission="android.permission.BIND_VPN_SERVICE"
            android:foregroundServiceType="specialUse">
            <property android:name="android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE" android:value="vpn"/>
            <intent-filter><action android:name="android.net.VpnService"/></intent-filter>
        </service>
    </application>
</manifest>
"""

STRINGS = """<?xml version="1.0" encoding="utf-8"?>
<resources><string name="app_name">__NAME__</string></resources>
"""

BUILD_SH = r'''
set -e
export DEBIAN_FRONTEND=noninteractive
SDK="$ANDROID_SDK"
mkdir -p "$SDK"
apt_install() { (apt-get update -qq >/dev/null 2>&1 || true); apt-get install -y -qq "$@" >/dev/null; }

echo "== checking tools"
for t in unzip zip; do command -v $t >/dev/null || apt_install $t; done
JV=$(javac -version 2>&1 | grep -E '^javac ' | grep -oE '[0-9]+' | head -1 || true)
if [ -z "$JV" ] || [ "$JV" -lt 17 ]; then
  echo "== installing JDK 17 (found: ${JV:-none})"
  apt_install openjdk-17-jdk-headless
  J17=$(ls -d /usr/lib/jvm/java-17-openjdk-* 2>/dev/null | head -1)
  [ -n "$J17" ] && export JAVA_HOME="$J17" && export PATH="$J17/bin:$PATH"
fi
javac -version 2>&1 | grep -E '^javac ' || true

pick_bt()   { ls -1 "$SDK/build-tools" 2>/dev/null | sort -V | while read v; do [ -x "$SDK/build-tools/$v/aapt2" ] && [ -f "$SDK/build-tools/$v/lib/d8.jar" ] && echo "$v"; done | tail -1; }
pick_plat() { ls -1 "$SDK/platforms" 2>/dev/null | grep -E '^android-[0-9]+$' | sort -V | while read v; do [ -f "$SDK/platforms/$v/android.jar" ] && echo "$v"; done | tail -1; }
BTV=$(pick_bt); PLV=$(pick_plat)
if [ -z "$BTV" ] || [ -z "$PLV" ]; then
  echo "== installing Android SDK (one time)"
  SM=$(ls "$SDK"/cmdline-tools/*/bin/sdkmanager 2>/dev/null | head -1 || true)
  if [ -z "$SM" ]; then
    rm -rf "$SDK/cmdline-tools/latest" "$SDK/clt.zip" "$SDK/clt"
    python3 -c "import urllib.request,sys; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])" "$CMDLINE_TOOLS" "$SDK/clt.zip"
    unzip -q "$SDK/clt.zip" -d "$SDK/clt" && mkdir -p "$SDK/cmdline-tools" && mv "$SDK/clt/cmdline-tools" "$SDK/cmdline-tools/latest"
    rm -rf "$SDK/clt.zip" "$SDK/clt"
    SM="$SDK/cmdline-tools/latest/bin/sdkmanager"
  fi
  yes | "$SM" --sdk_root="$SDK" --licenses >/dev/null 2>&1 || true
  "$SM" --sdk_root="$SDK" "platforms;android-34" "build-tools;34.0.0" | tail -3
  BTV=$(pick_bt); PLV=$(pick_plat)
  [ -n "$BTV" ] && [ -n "$PLV" ] || { echo "SDK install failed"; exit 1; }
fi
# old d8 (build-tools 34 = R8 8.2) crashes on the Xray core; make sure newer build-tools are there
BTMAJ=$(echo "$BTV" | cut -d. -f1)
if [ "${BTMAJ:-0}" -lt 35 ]; then
  echo "== installing newer build-tools (current: $BTV)"
  SM=$(ls "$SDK"/cmdline-tools/*/bin/sdkmanager 2>/dev/null | sort -V | tail -1 || true)
  if [ -z "$SM" ]; then
    rm -rf "$SDK/clt.zip" "$SDK/clt"
    python3 -c "import urllib.request,sys; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])" "$CMDLINE_TOOLS" "$SDK/clt.zip" \
      && unzip -q "$SDK/clt.zip" -d "$SDK/clt" && mkdir -p "$SDK/cmdline-tools" && rm -rf "$SDK/cmdline-tools/latest" \
      && mv "$SDK/clt/cmdline-tools" "$SDK/cmdline-tools/latest" && SM="$SDK/cmdline-tools/latest/bin/sdkmanager" || true
    rm -rf "$SDK/clt.zip" "$SDK/clt"
  fi
  if [ -n "$SM" ]; then
    yes | "$SM" --sdk_root="$SDK" --licenses >/dev/null 2>&1 || true
    for v in 36.0.0 35.0.0; do "$SM" --sdk_root="$SDK" "build-tools;$v" >/dev/null 2>&1 && break; done
    BTV=$(pick_bt)
  fi
fi
BT="$SDK/build-tools/$BTV"; PLAT="$SDK/platforms/$PLV/android.jar"
echo "== build-tools $BTV, $PLV"

cd "$PROJ"
rm -rf build && mkdir -p build/gen build/classes build/dex build/aar build/root/lib
unzip -q -o "$AAR" -d build/aar
[ -f build/aar/classes.jar ] || { echo "core has no classes.jar"; exit 1; }

echo "== resources"
"$BT/aapt2" compile --dir res -o build/res.zip
"$BT/aapt2" link -o build/app.unaligned.apk -I "$PLAT" --manifest AndroidManifest.xml --java build/gen -A assets \
  --min-sdk-version 21 --target-sdk-version 34 --version-code "$VC" --version-name "$VN" build/res.zip

echo "== compile"
set +e
javac -nowarn -Xlint:-options -source 8 -target 8 -encoding UTF-8 -classpath "$PLAT:build/aar/classes.jar" \
  -d build/classes $(find src build/gen -name '*.java') > build/javac.log 2>&1
JRC=$?
set -e
grep -v -i "^Picked up\|^Note:" build/javac.log | head -60 || true
[ $JRC -eq 0 ] && [ -f "build/classes/$PKGPATH/VpnSvc.class" ] || { echo "javac failed (exit $JRC)"; exit 1; }
(cd build/classes && jar cf ../app-classes.jar .)

echo "== dex"
dex_ok=0
for mode in "--release" "--debug"; do
  rm -rf build/dex && mkdir -p build/dex
  if "$BT/d8" $mode --min-api 21 --lib "$PLAT" --output build/dex build/app-classes.jar build/aar/classes.jar > build/d8.log 2>&1; then
    dex_ok=1; echo "d8 ok ($mode)"; break
  fi
  echo "d8 $mode failed:"; grep -v "^\s*at \|Picked up\|^\s*\.\.\." build/d8.log | head -8
done
if [ $dex_ok = 0 ]; then
  echo "== dex: trying each part on its own"
  rm -rf build/dex build/dexa build/dexb && mkdir -p build/dex build/dexa build/dexb
  "$BT/d8" --debug --min-api 21 --lib "$PLAT" --output build/dexa build/app-classes.jar > build/d8a.log 2>&1 \
    || { echo "d8 failed on the APP classes:"; grep -v "^\s*at " build/d8a.log | head -15; exit 1; }
  "$BT/d8" --debug --min-api 21 --lib "$PLAT" --no-desugaring --output build/dexb build/aar/classes.jar > build/d8b.log 2>&1 \
    || { echo "d8 failed on the XRAY CORE classes:"; grep -v "^\s*at " build/d8b.log | head -15; exit 1; }
  "$BT/d8" --debug --min-api 21 --output build/dex build/dexa/classes.dex build/dexb/classes.dex > build/d8m.log 2>&1 \
    || { echo "d8 merge failed:"; grep -v "^\s*at " build/d8m.log | head -15; exit 1; }
  echo "d8 ok (separately)"
fi
(cd build/dex && zip -q -j ../app.unaligned.apk *.dex)

echo "== native libs"
for abi in arm64-v8a armeabi-v7a; do  # phones only; x86 builds just make the APK bigger
  if [ -d "build/aar/jni/$abi" ]; then mkdir -p "build/root/lib/$abi" && cp build/aar/jni/$abi/*.so "build/root/lib/$abi/"; fi
done
[ -n "$(ls build/root/lib)" ] || { echo "no native libs in core"; exit 1; }
(cd build/root && zip -q -r -D ../app.unaligned.apk lib)

echo "== sign"
"$BT/zipalign" -f -p 4 build/app.unaligned.apk build/app.aligned.apk
if [ ! -f "$KS" ]; then
  keytool -genkeypair -keystore "$KS" -storetype PKCS12 -storepass "$KP" -keypass "$KP" -alias app -keyalg RSA -keysize 2048 \
    -validity 10000 -dname "CN=NUFiLTER" >/dev/null 2>&1
fi
"$BT/apksigner" sign --ks "$KS" --ks-pass env:KP --key-pass env:KP --ks-key-alias app --min-sdk-version 21 \
  --out build/app.apk build/app.aligned.apk
"$BT/apksigner" verify build/app.apk
ls -l build/app.apk
echo "== done"
'''


def _aar_ok(path):
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
        return "classes.jar" in names and any(n.startswith("jni/arm64-v8a/") and n.endswith(".so") for n in names)
    except (zipfile.BadZipFile, OSError):
        return False


def get_core(log):
    """Path of a valid libv2ray.aar (downloaded once)."""
    os.makedirs(AAR_DIR, exist_ok=True)
    for tag in AAR_TAGS:
        path = os.path.join(AAR_DIR, f"libv2ray-{tag}.aar")
        if os.path.exists(path) and _aar_ok(path):
            return path
    for tag in AAR_TAGS:
        url = ("https://github.com/2dust/AndroidLibXrayLite/releases/latest/download/libv2ray.aar" if tag == "latest"
               else f"https://github.com/2dust/AndroidLibXrayLite/releases/download/{tag}/libv2ray.aar")
        path = os.path.join(AAR_DIR, f"libv2ray-{tag}.aar")
        try:
            log.append(f"== downloading Xray core {tag}")
            urllib.request.urlretrieve(url, path + ".part")
            if _aar_ok(path + ".part"):
                os.replace(path + ".part", path)
                log.append(f"core {tag}: {os.path.getsize(path) // 1048576} MB")
                return path
            log.append(f"core {tag}: downloaded file is not a valid aar")
        except Exception as e:
            log.append(f"core {tag}: {e!r}")
        try:
            os.remove(path + ".part")
        except OSError:
            pass
    return None


def write_project(package, name, host, port, cert_pem, ui_html, version="", version_code=0):
    shutil.rmtree(WORK, ignore_errors=True)
    pkg_path = package.replace(".", "/")
    here = os.path.dirname(os.path.abspath(__file__))
    java = {}
    for fn in sorted(os.listdir(os.path.join(here, "android"))):
        if fn.endswith(".java"):
            with open(os.path.join(here, "android", fn), encoding="utf-8") as f:
                java[fn] = f.read().replace("__PKG__", package)
    safe = name.replace("&", "&amp;").replace("<", "&lt;").replace("'", "\\'").replace('"', '\\"')
    files = {
        "AndroidManifest.xml": MANIFEST.replace("__PKG__", package),
        "res/values/strings.xml": STRINGS.replace("__NAME__", safe),
        "assets/index.html": ui_html,
        "assets/server.pem": cert_pem,
        "assets/extra_roots.pem": open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "extra_roots.pem")).read(),
        "assets/config.json": json.dumps({"host": host, "port": port, "name": name, "version": version, "vc": int(version_code)}, ensure_ascii=False),
        "build.sh": BUILD_SH,
    }
    for fn, src in java.items():
        files[f"src/{pkg_path}/{fn}"] = src
    for path, content in files.items():
        full = os.path.join(WORK, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(content)
    with open(os.path.join(WORK, "assets", "logo.png"), "wb") as f:
        f.write(base64.b64decode(LOGO))
    with open(os.path.join(WORK, "assets", "nf_splash.png"), "wb") as f:
        f.write(base64.b64decode(SPLASH))
    fonts = os.path.join(here, "appfonts")  # OFL fonts used by the UI (license file included)
    if os.path.isdir(fonts):
        os.makedirs(os.path.join(WORK, "assets", "fonts"), exist_ok=True)
        for fn in os.listdir(fonts):
            shutil.copy(os.path.join(fonts, fn), os.path.join(WORK, "assets", "fonts", fn))
    for dens, b64 in NOTIFY.items():
        d = os.path.join(WORK, f"res/drawable-{dens}")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "ic_notify.png"), "wb") as f:
            f.write(base64.b64decode(b64))
    for dens, b64 in ICONS.items():
        d = os.path.join(WORK, f"res/mipmap-{dens}")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "ic_launcher.png"), "wb") as f:
            f.write(base64.b64decode(b64))
    return pkg_path


async def build(package, name, host, port, cert_path, ui_html, version_code, version_name, ks_pass, timeout=3600):
    """Returns (apk_path or None, log)."""
    log = []
    with open(cert_path) as f:
        cert = f.read()
    loop = asyncio.get_running_loop()
    aar = await loop.run_in_executor(None, get_core, log)
    if not aar:
        return None, "\n".join(log + ["Xray core download failed (github.com unreachable from this server?)"])
    pkg_path = write_project(package, name, host, port, cert, ui_html, version_name, version_code)
    env = dict(os.environ, PROJ=WORK, VC=str(version_code), VN=version_name, KS=C.KEYSTORE, KP=ks_pass, PKGPATH=pkg_path,
               AAR=aar, ANDROID_SDK=C.ANDROID_SDK, CMDLINE_TOOLS=CMDLINE_TOOLS)
    proc = await asyncio.create_subprocess_exec("bash", os.path.join(WORK, "build.sh"), cwd=WORK, env=env,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return None, "\n".join(log + ["timeout"])
    text = "\n".join(log) + "\n" + out.decode(errors="ignore")
    apk = os.path.join(WORK, "build", "app.apk")
    if proc.returncode == 0 and os.path.exists(apk):
        return apk, text
    return None, text
