package __PKG__;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.net.VpnService;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.Window;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URL;
import java.security.KeyStore;
import java.security.cert.Certificate;
import java.security.cert.CertificateException;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.UUID;

import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSession;
import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;

public class MainActivity extends Activity {
    private static final int REQ_VPN = 2001;
    private static final int REQ_PICK = 77;
    private android.webkit.ValueCallback<Uri[]> pickCb;
    static MainActivity current;
    private WebView web;
    private SSLContext pinned;
    private X509Certificate pin;
    private String base;
    private String configJson = "{}";
    private String pendingConfig, pendingName;
    private final Handler ui = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        current = this;
        NotifyJob.schedule(this);
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission("android.permission.POST_NOTIFICATIONS") != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            try {
                requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 7);
            } catch (Throwable ignored) {
            }
        }
        new Thread(new Runnable() {  // also check for announcements every time the app opens
            @Override
            public void run() {
                try {
                    NotifyJob.check(MainActivity.this);
                } catch (Throwable e) {
                    VpnSvc.log("notify: " + e);
                }
            }
        }).start();
        Window w = getWindow();
        w.setStatusBarColor(Color.parseColor("#0b1020"));
        w.setNavigationBarColor(Color.parseColor("#0b1020"));
        try {
            configJson = readAsset("config.json");
            JSONObject cfg = new JSONObject(configJson);
            base = "https://" + cfg.getString("host") + ":" + cfg.getInt("port");
            pinned = pinnedContext();
        } catch (Exception ignored) {
        }
        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#0b1020"));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setTextZoom(100);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.addJavascriptInterface(new Bridge(), "AppBridge");
        web.setWebChromeClient(new android.webkit.WebChromeClient() {
            @Override  // <input type=file>: lets the user pick a photo from the gallery (for the app background)
            public boolean onShowFileChooser(WebView v, android.webkit.ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (pickCb != null) pickCb.onReceiveValue(null);
                pickCb = cb;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("image/*");
                try {
                    startActivityForResult(Intent.createChooser(i, null), REQ_PICK);
                } catch (Exception e) {
                    pickCb = null;
                    return false;
                }
                return true;
            }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                if (url.startsWith("file:")) return false;
                open(url);
                return true;
            }
        });
        setContentView(web);
        web.loadUrl("file:///android_asset/index.html");
    }

    @Override
    protected void onResume() {
        super.onResume();
        current = this;
        try {
            web.onResume();
            web.resumeTimers();
        } catch (Throwable ignored) {
        }
        emit(VpnSvc.state);
    }

    @Override
    protected void onPause() {
        try {  // no UI timers while the app isn't visible (battery)
            web.onPause();
            web.pauseTimers();
        } catch (Throwable ignored) {
        }
        super.onPause();
    }

    /** Back: closes the open sheet / goes back to the home tab; only leaves the app from the home tab. */
    @Override
    public void onBackPressed() {
        try {
            web.evaluateJavascript("(window.__back && window.__back()) ? '1' : '0'", new android.webkit.ValueCallback<String>() {
                @Override
                public void onReceiveValue(String v) {
                    if (v == null || !v.contains("1")) moveTaskToBack(true);
                }
            });
        } catch (Throwable e) {
            moveTaskToBack(true);
        }
    }

    @Override
    protected void onDestroy() {
        if (current == this) current = null;
        super.onDestroy();
    }

    /** Called by the VPN service (any thread) whenever the connection state changes. */
    static void emit(final String state) {
        final MainActivity a = current;
        if (a == null) return;
        a.ui.post(new Runnable() {
            @Override
            public void run() {
                a.web.evaluateJavascript("window.__vpn && window.__vpn(" + JSONObject.quote(state) + ")", null);
            }
        });
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_PICK) {
            android.webkit.ValueCallback<Uri[]> cb = pickCb;
            pickCb = null;
            if (cb != null) cb.onReceiveValue(resultCode == RESULT_OK && data != null && data.getData() != null ? new Uri[]{data.getData()} : null);
            return;
        }
        if (requestCode == REQ_VPN) {
            VpnSvc.log("VPN permission " + (resultCode == RESULT_OK ? "granted" : "denied"));
            if (resultCode == RESULT_OK) startVpn();
            else emit("denied");
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    private void startVpn() {
        try {
            Intent i = new Intent(this, VpnSvc.class);
            i.setAction(VpnSvc.ACTION_CONNECT);
            i.putExtra("config", pendingConfig);
            i.putExtra("name", pendingName);
            if (Build.VERSION.SDK_INT >= 26) startForegroundService(i);
            else startService(i);
            VpnSvc.log("service started");
        } catch (Throwable t) {
            VpnSvc.log("start service: " + t);
            emit("error:" + t.getMessage());
        }
    }

    HttpsURLConnection openConn(String path) throws Exception {
        return openUrl(base + path, false);
    }

    /** viaVpn: go through the running VPN (Xray's local http proxy) — this app itself is outside the tunnel. */
    HttpsURLConnection openUrl(String full, boolean viaVpn) throws Exception {
        if (pinned == null) throw new Exception("config");
        URL u = new URL(full);
        HttpsURLConnection c = (HttpsURLConnection) (viaVpn
                ? u.openConnection(new java.net.Proxy(java.net.Proxy.Type.HTTP, new java.net.InetSocketAddress("127.0.0.1", 10809)))
                : u.openConnection());
        c.setSSLSocketFactory(pinned.getSocketFactory());
        c.setHostnameVerifier(new HostnameVerifier() {
            @Override
            public boolean verify(String h, SSLSession s) {
                try {
                    Certificate[] pc = s.getPeerCertificates();
                    if (pin != null && pc.length > 0 && pc[0].equals(pin)) return true;
                } catch (Exception ignored) {
                }
                return HttpsURLConnection.getDefaultHostnameVerifier().verify(h, s);
            }
        });
        c.setConnectTimeout(15000);
        c.setReadTimeout(30000);
        c.setRequestProperty("X-Device", bridgeDevice());
        c.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android " + Build.VERSION.RELEASE + ") AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36 NUFiLTER");
        c.setUseCaches(false);
        return c;
    }

    static void js(final String code) {
        final MainActivity a = current;
        if (a == null) return;
        a.ui.post(new Runnable() {
            @Override
            public void run() {
                a.web.evaluateJavascript(code, null);
            }
        });
    }

    static final java.util.concurrent.ExecutorService POOL = java.util.concurrent.Executors.newFixedThreadPool(12);
    private static boolean coreReady = false;

    synchronized void initCore() {
        if (coreReady) return;
        go.Seq.setContext(getApplicationContext());
        libv2ray.Libv2ray.initCoreEnv(getFilesDir().getAbsolutePath(), "");
        coreReady = true;
    }

    static long tcp(String host, int port, int timeout) {
        java.net.Socket s = new java.net.Socket();
        long t0 = System.nanoTime();
        try {
            s.connect(new java.net.InetSocketAddress(host, port), timeout);
            return Math.max(1, (System.nanoTime() - t0) / 1000000);
        } catch (Throwable e) {
            return -1;
        } finally {
            try {
                s.close();
            } catch (Throwable ignored) {
            }
        }
    }

    // (self-update by installing an APK was removed; updates now open in the browser — avoids Play Protect flags)

    /** The id the free quota is tied to. Built from Android's own per-app device id (ANDROID_ID), so clearing the
     *  app's data or reinstalling gives the same id (only a factory reset changes it). Starts with "h". */
    String bridgeDevice() {
        try {
            String a = android.provider.Settings.Secure.getString(getContentResolver(), android.provider.Settings.Secure.ANDROID_ID);
            if (a != null && a.length() >= 8 && !"9774d56d682e549c".equalsIgnoreCase(a) && !a.matches("0+")) {
                java.security.MessageDigest md = java.security.MessageDigest.getInstance("SHA-256");
                byte[] h = md.digest(("NFVPN:" + a.toLowerCase(java.util.Locale.ROOT) + ":" + getPackageName()).getBytes("UTF-8"));
                StringBuilder sb = new StringBuilder("h");
                for (int i = 0; i < 20; i++) sb.append(String.format(java.util.Locale.ROOT, "%02x", h[i] & 0xff));
                return sb.toString();
            }
        } catch (Throwable e) {
            VpnSvc.log("device id: " + e);
        }
        SharedPreferences p = getSharedPreferences("app", Context.MODE_PRIVATE);  // very rare: no usable ANDROID_ID
        String d = p.getString("device_h", null);
        if (d == null) {
            d = "hr" + UUID.randomUUID().toString().replace("-", "");
            p.edit().putString("device_h", d).apply();
        }
        return d;
    }

    /** The random id older versions used (kept so the server can move that phone's quota and tickets to the new id). */
    String legacyDevice() {
        return getSharedPreferences("app", Context.MODE_PRIVATE).getString("device", "");
    }

    private String readAsset(String name) throws Exception {
        InputStream in = getAssets().open(name);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        in.close();
        return out.toString("UTF-8");
    }

    static void copyFile(File from, File to) throws java.io.IOException {
        java.io.FileInputStream in = new java.io.FileInputStream(from);
        java.io.FileOutputStream out = new java.io.FileOutputStream(to);
        try {
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        } finally {
            in.close();
            out.close();
        }
    }

    /** Trusts our own server certificate (direct connection) or any normal certificate (through Cloudflare). */
    private SSLContext pinnedContext() throws Exception {
        CertificateFactory cf = CertificateFactory.getInstance("X.509");
        InputStream in = getAssets().open("server.pem");
        pin = (X509Certificate) cf.generateCertificate(in);
        in.close();
        TrustManagerFactory tmf = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        tmf.init((KeyStore) null);
        X509TrustManager sys = null;
        for (TrustManager t : tmf.getTrustManagers()) {
            if (t instanceof X509TrustManager) sys = (X509TrustManager) t;
        }
        final X509TrustManager system = sys;
        final X509Certificate mine = pin;
        TrustManager tm = new X509TrustManager() {
            @Override
            public void checkClientTrusted(X509Certificate[] chain, String authType) throws CertificateException {
                throw new CertificateException("client certs not used");
            }

            @Override
            public void checkServerTrusted(X509Certificate[] chain, String authType) throws CertificateException {
                if (chain != null && chain.length > 0 && chain[0].equals(mine)) return;
                NotifyJob.checkWithExtra(MainActivity.this, system, chain, authType);
            }

            @Override
            public X509Certificate[] getAcceptedIssuers() {
                return system != null ? system.getAcceptedIssuers() : new X509Certificate[0];
            }
        };
        SSLContext ctx = SSLContext.getInstance("TLS");
        ctx.init(null, new TrustManager[]{tm}, null);
        return ctx;
    }

    private byte[] download(String url, boolean viaVpn) throws Exception {
        HttpsURLConnection c = openUrl(url, viaVpn);
        try {
            int code = c.getResponseCode();
            if (code != 200) throw new Exception("http " + code);
            byte[] d = readAll(c.getInputStream());
            if (d.length < 64) throw new Exception("empty");
            return d;
        } finally {
            c.disconnect();
        }
    }

    private static byte[] readAll(InputStream in) throws java.io.IOException {
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[16384];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            return out.toByteArray();
        } finally {
            in.close();
        }
    }

    private void open(String url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception ignored) {
        }
    }

    private void respond(final String id, final int code, final String text) {
        ui.post(new Runnable() {
            @Override
            public void run() {
                web.evaluateJavascript("window.__bridgeResp(" + JSONObject.quote(id) + "," + code + "," + JSONObject.quote(text) + ")", null);
            }
        });
    }

    private class Bridge {
        @JavascriptInterface
        public String getConfig() {
            return configJson;
        }

        @JavascriptInterface
        public String getDevice() {
            return bridgeDevice();
        }

        @JavascriptInterface
        public String getLegacyDevice() {
            return legacyDevice();
        }

        @JavascriptInterface
        public String getTraffic() {
            if (!VpnSvc.state.startsWith("connected")) return "0,0";
            long[] t = VpnSvc.traffic();
            return Math.max(0, t[0] - VpnSvc.rx0) + "," + Math.max(0, t[1] - VpnSvc.tx0);
        }

        /** Real delay of one Xray config (a temporary core, outside the tunnel); falls back to a TCP connect time. */
        @JavascriptInterface
        public void pingConfig(final String id, final String config, final String host, final int port) {
            POOL.execute(new Runnable() {
                @Override
                public void run() {
                    long ms = -1;
                    try {
                        initCore();
                        java.lang.reflect.Method m = Class.forName("libv2ray.Libv2ray").getMethod("measureOutboundDelay", String.class, String.class);
                        try {
                            Object r = m.invoke(null, config, "https://www.gstatic.com/generate_204");
                            ms = ((Number) r).longValue();
                            if (ms <= 0) ms = -1;  // the real delay test ran but the config is dead
                        } catch (java.lang.reflect.InvocationTargetException ite) {
                            // the config could not actually pass traffic -> dead (show red, like v2rayN)
                            VpnSvc.log("ping dead " + id + ": " + (ite.getCause() != null ? ite.getCause().getMessage() : ite));
                            ms = -1;
                        }
                    } catch (Throwable e) {
                        // measureOutboundDelay isn't available in this core build -> fall back to a plain reachability check
                        VpnSvc.log("ping fallback " + id + ": " + e.getClass().getSimpleName() + " " + e.getMessage());
                        ms = tcp(host, port, 3000);
                    }
                    js("window.__ping && window.__ping(" + JSONObject.quote(id) + "," + ms + ")");
                }
            });
        }

        @JavascriptInterface
        public void tcpPing(final String id, final String host, final int port) {
            POOL.execute(new Runnable() {
                @Override
                public void run() {
                    long ms = tcp(host, port, 3000);
                    js("window.__tping && window.__tping(" + JSONObject.quote(id) + "," + ms + ")");
                }
            });
        }

        @JavascriptInterface
        public void update(String path) {
            open(path != null && path.startsWith("http") ? path : base + (path == null ? "/download" : path));
        }

        @JavascriptInterface
        public void share(final String text) {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    try {
                        Intent i = new Intent(Intent.ACTION_SEND);
                        i.setType("text/plain");
                        i.putExtra(Intent.EXTRA_TEXT, text);
                        startActivity(Intent.createChooser(i, "ارسال برنامه"));
                    } catch (Throwable e) {
                        VpnSvc.log("share: " + e);
                    }
                }
            });
        }

        @JavascriptInterface
        public String getLog() {
            synchronized (VpnSvc.LOG) {
                return VpnSvc.LOG.toString();
            }
        }

        @JavascriptInterface
        public void log(String s) {
            VpnSvc.log(s);
        }

        @JavascriptInterface
        public void setBars(final String color, final boolean light) {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    try {
                        int c = Color.parseColor(color);
                        Window w = getWindow();
                        w.setStatusBarColor(c);
                        w.setNavigationBarColor(c);
                        web.setBackgroundColor(c);
                        if (Build.VERSION.SDK_INT >= 23) {
                            int f = w.getDecorView().getSystemUiVisibility();
                            f = light ? (f | View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR) : (f & ~View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
                            w.getDecorView().setSystemUiVisibility(f);
                        }
                    } catch (Exception ignored) {
                    }
                }
            });
        }

        @JavascriptInterface
        public String getState() {
            return VpnSvc.state;
        }

        /** Images from our own server (backgrounds, start-up picture). The WebView can't open them directly because
         *  the server's certificate is pinned here; we download them with the pinned connection, keep a copy in the
         *  cache folder and hand them to the page as a data: URL. Only URLs on our server are accepted. */
        @JavascriptInterface
        public void loadImg(final String id, final String url) {
            new Thread(new Runnable() {
                @Override
                public void run() {
                    String out = "";
                    try {
                        if (base == null || url == null || !url.startsWith(base + "/")) throw new Exception("not our server");
                        File dir = new File(getCacheDir(), "img");
                        if (!dir.isDirectory() && !dir.mkdirs()) throw new Exception("cache dir");
                        java.security.MessageDigest md = java.security.MessageDigest.getInstance("SHA-1");
                        byte[] h = md.digest(url.getBytes("UTF-8"));
                        StringBuilder sb = new StringBuilder();
                        for (byte x : h) sb.append(String.format(java.util.Locale.ROOT, "%02x", x & 0xff));
                        File f = new File(dir, sb.toString());
                        byte[] data = null;
                        if (f.isFile() && f.length() > 0) data = readAll(new java.io.FileInputStream(f));
                        if (data == null) {
                            try {
                                data = download(url, false);
                            } catch (Exception direct) {
                                if (!VpnSvc.state.startsWith("connected")) throw direct;
                                data = download(url, true);  // server unreachable directly: try through the VPN
                            }
                            java.io.FileOutputStream fo = new java.io.FileOutputStream(f);
                            fo.write(data);
                            fo.close();
                        }
                        String mime = data.length > 3 && data[0] == (byte) 0x89 ? "image/png"
                                : data.length > 12 && data[8] == 'W' && data[9] == 'E' ? "image/webp" : "image/jpeg";
                        out = "data:" + mime + ";base64," + android.util.Base64.encodeToString(data, android.util.Base64.NO_WRAP);
                    } catch (Throwable e) {
                        VpnSvc.log("image: " + e);
                    }
                    final String res = out;
                    ui.post(new Runnable() {
                        @Override
                        public void run() {
                            web.evaluateJavascript("window.__imgResp && window.__imgResp(" + JSONObject.quote(id) + "," + JSONObject.quote(res) + ")", null);
                        }
                    });
                }
            }).start();
        }

        @JavascriptInterface
        public void request(final String id, final String method, final String path, final String body) {
            new Thread(new Runnable() {
                @Override
                public void run() {
                    HttpsURLConnection c = null;
                    try {
                        c = openConn(path);
                        c.setRequestMethod(method);
                        c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                        if (body != null && body.length() > 0) {
                            byte[] data = body.getBytes("UTF-8");
                            c.setDoOutput(true);
                            c.setFixedLengthStreamingMode(data.length);
                            OutputStream os = c.getOutputStream();
                            os.write(data);
                            os.close();
                        }
                        int code = c.getResponseCode();
                        InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
                        String text = "{}";
                        if (in != null) {
                            ByteArrayOutputStream out = new ByteArrayOutputStream();
                            byte[] buf = new byte[8192];
                            int n;
                            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                            in.close();
                            text = out.toString("UTF-8");
                        }
                        respond(id, code, text);
                    } catch (Throwable e) {
                        VpnSvc.log("request " + path + " failed: " + e);
                        try {
                            JSONObject o = new JSONObject();
                            o.put("error", "ارتباط با سرور برقرار نشد");
                            o.put("detail", String.valueOf(e));
                            respond(id, 0, o.toString());
                        } catch (Throwable t) {
                            respond(id, 0, "{\"error\":\"ارتباط با سرور برقرار نشد\"}");
                        }
                    } finally {
                        if (c != null) c.disconnect();
                    }
                }
            }).start();
        }

        @JavascriptInterface
        public void connect(final String config, final String name) {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    pendingConfig = config;
                    pendingName = name;
                    try {
                        Intent prep = VpnService.prepare(MainActivity.this);
                        if (prep != null) {
                            VpnSvc.log("asking VPN permission");
                            startActivityForResult(prep, REQ_VPN);
                        } else startVpn();
                    } catch (Throwable t) {
                        VpnSvc.log("connect: " + t);
                        emit("error:" + t.getMessage());
                    }
                }
            });
        }

        @JavascriptInterface
        public void disconnect() {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    Intent i = new Intent(MainActivity.this, VpnSvc.class);
                    i.setAction(VpnSvc.ACTION_STOP);
                    startService(i);
                }
            });
        }

        @JavascriptInterface
        public void openUrl(final String url) {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    open(url);
                }
            });
        }

        @JavascriptInterface
        public void copy(String text) {
            ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm != null) cm.setPrimaryClip(ClipData.newPlainText("text", text));
        }

        /** Apps that go around the VPN (split tunnelling), comma separated package names. */
        @JavascriptInterface
        public void setLang(String l) {
            getSharedPreferences("app", Context.MODE_PRIVATE).edit().putString("lang", l == null ? "fa" : l).apply();
        }

        @JavascriptInterface
        public String getBypass() {
            return getSharedPreferences("app", Context.MODE_PRIVATE).getString("bypass", "");
        }

        @JavascriptInterface
        public void setBypass(String csv) {
            getSharedPreferences("app", Context.MODE_PRIVATE).edit().putString("bypass", csv == null ? "" : csv).apply();
            VpnSvc.log("bypass apps: " + csv);
        }

        @JavascriptInterface
        public String getClip() {
            try {
                ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                if (cm != null && cm.hasPrimaryClip() && cm.getPrimaryClip().getItemCount() > 0) {
                    CharSequence t = cm.getPrimaryClip().getItemAt(0).coerceToText(MainActivity.this);
                    return t == null ? "" : t.toString();
                }
            } catch (Throwable ignored) {
            }
            return "";
        }

        /** Downloads a subscription link (any panel) -> window.__subres(id, json{code, body, info, title, via, err}).
         *  Tries directly first, then through the running VPN (local proxy) if the direct request fails. */
        @JavascriptInterface
        public void fetchSub(final String id, final String url) {
            new Thread(new Runnable() {
                @Override
                public void run() {
                    JSONObject out = new JSONObject();
                    String err = "";
                    boolean vpn = VpnSvc.state != null && VpnSvc.state.startsWith("connected");
                    for (int attempt = 0; attempt < 2; attempt++) {
                        boolean viaProxy = attempt == 1;
                        if (viaProxy && !vpn) break;
                        java.net.HttpURLConnection c = null;
                        try {
                            URL u = new URL(url);
                            c = (java.net.HttpURLConnection) (viaProxy
                                    ? u.openConnection(new java.net.Proxy(java.net.Proxy.Type.HTTP, new java.net.InetSocketAddress("127.0.0.1", 10809)))
                                    : u.openConnection());
                            if (c instanceof javax.net.ssl.HttpsURLConnection)
                                ((javax.net.ssl.HttpsURLConnection) c).setSSLSocketFactory(NotifyJob.ssl(MainActivity.this).getSocketFactory());
                            c.setConnectTimeout(12000);
                            c.setReadTimeout(20000);
                            c.setInstanceFollowRedirects(true);
                            c.setRequestProperty("User-Agent", "v2rayNG/1.8.5");  // panels answer plain links to this client
                            c.setRequestProperty("Accept", "*/*");
                            int code = c.getResponseCode();
                            java.io.InputStream in = code < 400 ? c.getInputStream() : c.getErrorStream();
                            ByteArrayOutputStream bo = new ByteArrayOutputStream();
                            if (in != null) {
                                byte[] buf = new byte[16384];
                                int n;
                                while ((n = in.read(buf)) > 0 && bo.size() < 4 * 1024 * 1024) bo.write(buf, 0, n);
                                in.close();
                            }
                            out.put("code", code);
                            out.put("body", new String(bo.toByteArray(), "UTF-8"));
                            String ui = c.getHeaderField("subscription-userinfo");
                            out.put("info", ui == null ? "" : ui);
                            String t = c.getHeaderField("profile-title");
                            out.put("title", t == null ? "" : t);
                            out.put("via", viaProxy ? "vpn" : "direct");
                            if (code < 400) break;
                        } catch (Throwable e) {
                            err = e.getClass().getSimpleName() + ": " + e.getMessage();
                        } finally {
                            if (c != null) c.disconnect();
                        }
                    }
                    try {
                        if (!out.has("code")) out.put("code", 0);
                        out.put("err", err);
                    } catch (Throwable ignored) {
                    }
                    VpnSvc.log("sub fetch: " + out.optInt("code") + " " + out.optString("via") + " " + err);
                    js("window.__subres && window.__subres(" + JSONObject.quote(id) + "," + JSONObject.quote(out.toString()) + ")");
                }
            }).start();
        }

        /** This phone's local IPv4 addresses (Wi-Fi, hotspot, USB tethering) for sharing the VPN with a computer. */
        @JavascriptInterface
        public String getIps() {
            org.json.JSONArray out = new org.json.JSONArray();
            try {
                for (java.net.NetworkInterface ni : java.util.Collections.list(java.net.NetworkInterface.getNetworkInterfaces())) {
                    if (!ni.isUp() || ni.isLoopback()) continue;
                    String n = ni.getName();
                    if (n.startsWith("tun") || n.startsWith("rmnet") || n.startsWith("ccmni") || n.startsWith("xray") || n.startsWith("dummy")) continue;
                    for (java.net.InetAddress a : java.util.Collections.list(ni.getInetAddresses())) {
                        if (!(a instanceof java.net.Inet4Address) || !a.isSiteLocalAddress()) continue;
                        String ip = a.getHostAddress();
                        if (ip.startsWith("10.111.222.")) continue;  // our own tunnel address
                        JSONObject o = new JSONObject();
                        o.put("if", n);
                        o.put("ip", ip);
                        out.put(o);
                    }
                }
            } catch (Throwable e) {
                VpnSvc.log("ips: " + e);
            }
            return out.toString();
        }

        /** Installed apps (with a launcher icon) -> window.__apps(json) */
        @JavascriptInterface
        public void listApps() {
            new Thread(new Runnable() {
                @Override
                public void run() {
                    org.json.JSONArray out = new org.json.JSONArray();
                    try {
                        android.content.pm.PackageManager pm = getPackageManager();
                        Intent main = new Intent(Intent.ACTION_MAIN);
                        main.addCategory(Intent.CATEGORY_LAUNCHER);
                        java.util.HashSet<String> seen = new java.util.HashSet<String>();
                        for (android.content.pm.ResolveInfo ri : pm.queryIntentActivities(main, 0)) {
                            String pkg = ri.activityInfo.packageName;
                            if (pkg.equals(getPackageName()) || !seen.add(pkg)) continue;
                            JSONObject o = new JSONObject();
                            o.put("pkg", pkg);
                            o.put("name", String.valueOf(ri.loadLabel(pm)));
                            try {
                                o.put("icon", iconPng(ri.loadIcon(pm)));
                            } catch (Throwable ignored) {
                            }
                            out.put(o);
                        }
                    } catch (Throwable e) {
                        VpnSvc.log("list apps: " + e);
                    }
                    js("window.__apps && window.__apps(" + JSONObject.quote(out.toString()) + ")");
                }
            }).start();
        }
    }

    static String iconPng(android.graphics.drawable.Drawable d) {
        android.graphics.Bitmap bm = android.graphics.Bitmap.createBitmap(64, 64, android.graphics.Bitmap.Config.ARGB_8888);
        android.graphics.Canvas cv = new android.graphics.Canvas(bm);
        d.setBounds(0, 0, 64, 64);
        d.draw(cv);
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        bm.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, bo);
        bm.recycle();
        return android.util.Base64.encodeToString(bo.toByteArray(), android.util.Base64.NO_WRAP);
    }
}
