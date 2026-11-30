package __PKG__;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Intent;
import android.net.VpnService;
import android.os.Build;
import android.os.ParcelFileDescriptor;

import libv2ray.CoreCallbackHandler;
import libv2ray.CoreController;
import libv2ray.Libv2ray;

/** Tunnels all traffic through Xray: Android VpnService gives a TUN fd, Xray's own tun inbound reads it. */
public class VpnSvc extends VpnService implements CoreCallbackHandler {
    static final String ACTION_CONNECT = "connect";
    static final String ACTION_STOP = "stop";
    static final String ACTION_SWITCH = "switch";
    static volatile android.content.Context appCtx;
    static volatile String state = "disconnected";
    private static final String CHANNEL = "vpn";
    private ParcelFileDescriptor tun;
    private CoreController core;
    private volatile int session = 0;

    static final StringBuilder LOG = new StringBuilder();

    static void log(String s) {
        synchronized (LOG) {
            java.text.SimpleDateFormat f = new java.text.SimpleDateFormat("HH:mm:ss", java.util.Locale.US);
            LOG.append(f.format(new java.util.Date())).append("  ").append(s).append('\n');
            if (LOG.length() > 8000) LOG.delete(0, LOG.length() - 6000);
        }
    }

    static long rx0 = 0, tx0 = 0;

    static long[] traffic() {
        int uid = android.os.Process.myUid();
        long rx = android.net.TrafficStats.getUidRxBytes(uid), tx = android.net.TrafficStats.getUidTxBytes(uid);
        return new long[]{rx < 0 ? 0 : rx, tx < 0 ? 0 : tx};
    }

    private static void setState(String s) {
        tileRefresh();
        if (s.startsWith("connected") && !state.startsWith("connected")) {
            long[] t = traffic();
            rx0 = t[0];
            tx0 = t[1];
        }
        state = s;
        log("state: " + s);
        MainActivity.emit(s);
    }

    /** Keeps the quick-settings tile in step with the VPN state. */
    static void tileRefresh() {
        android.content.Context c = appCtx;
        if (c == null || Build.VERSION.SDK_INT < 24) return;
        try {
            android.service.quicksettings.TileService.requestListeningState(c, new android.content.ComponentName(c, QsTile.class));
        } catch (Throwable ignored) {
        }
    }

    private android.content.SharedPreferences prefs() {
        return getSharedPreferences("app", MODE_PRIVATE);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        appCtx = getApplicationContext();
        String action = intent != null ? intent.getAction() : null;
        // Restarted by Android after the app was killed (sticky), or by "Always-on VPN": reconnect if the user had it on.
        if (intent == null || "android.net.VpnService".equals(action)) {
            android.content.SharedPreferences p = prefs();
            if (p.getBoolean("want_on", false) && p.getString("last_cfg", "").length() > 0 && core == null) {
                log("restarted by the system: reconnecting");
                intent = new Intent(this, VpnSvc.class).setAction(ACTION_CONNECT)
                        .putExtra("config", p.getString("last_cfg", "")).putExtra("name", p.getString("last_name", ""));
                action = ACTION_CONNECT;
            } else if (core == null) {
                stopSelf();
                return START_NOT_STICKY;
            }
        }
        if (ACTION_SWITCH.equals(action)) {
            new Thread(new Runnable() {
                @Override
                public void run() {
                    switchBest();
                }
            }).start();
            return START_STICKY;
        }
        if (ACTION_CONNECT.equals(action)) {
            final String config = intent.getStringExtra("config");
            final String name = intent.getStringExtra("name");
            prefs().edit().putString("last_cfg", config == null ? "" : config).putString("last_name", name == null ? "" : name)
                    .putBoolean("want_on", true).apply();
            try {
                startForeground(1, notification(name == null ? "" : name));
            } catch (Throwable t) {
                log("notification: " + t);
            }
            final int my = ++session;
            new Thread(new Runnable() {
                @Override
                public void run() {
                    connect(config, my);
                }
            }).start();
        } else if (ACTION_STOP.equals(action)) {
            prefs().edit().putBoolean("want_on", false).apply();  // the user turned it off: don't bring it back
            new Thread(new Runnable() {
                @Override
                public void run() {
                    stopAll();
                }
            }).start();
        }
        return START_STICKY;  // if Android kills us (app swiped away on some phones), restart and reconnect
    }

    /** "Switch" in the notification: test every server of the current list and move to the fastest one. */
    private void switchBest() {
        try {
            org.json.JSONArray a = new org.json.JSONArray(prefs().getString("servers", "[]"));
            if (a.length() == 0) {
                log("switch: no server list yet");
                return;
            }
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            nm.notify(1, notification("🔎 " + switchLabel(true), "", ""));
            go.Seq.setContext(getApplicationContext());
            Libv2ray.initCoreEnv(getFilesDir().getAbsolutePath(), "");
            final int n = Math.min(a.length(), 40);
            final long[] ms = new long[n];
            final String[] cfg = new String[n], names = new String[n];
            java.util.concurrent.ExecutorService ex = java.util.concurrent.Executors.newFixedThreadPool(8);
            for (int i = 0; i < n; i++) {
                org.json.JSONObject o = a.getJSONObject(i);
                cfg[i] = o.optString("c");
                names[i] = o.optString("n");
                ms[i] = -1;
                final int k = i;
                ex.execute(new Runnable() {
                    @Override
                    public void run() {
                        try {
                            org.json.JSONObject j = new org.json.JSONObject(cfg[k]);  // the config without the tunnel
                            j.put("inbounds", new org.json.JSONArray());
                            j.remove("routing");
                            long r = Libv2ray.measureOutboundDelay(j.toString(), "https://www.gstatic.com/generate_204");
                            ms[k] = r > 0 ? r : -1;
                        } catch (Throwable e) {
                            ms[k] = -1;
                        }
                    }
                });
            }
            ex.shutdown();
            ex.awaitTermination(30, java.util.concurrent.TimeUnit.SECONDS);
            ex.shutdownNow();
            int best = -1;
            for (int i = 0; i < n; i++) if (ms[i] > 0 && (best < 0 || ms[i] < ms[best])) best = i;
            if (best < 0) {
                log("switch: no server answered");
                nm.notify(1, notification("🟢 " + curName, switchLabel(false), ""));
                return;
            }
            log("switch: best " + names[best] + " " + ms[best] + " ms");
            if (names[best].equals(curName) && core != null) {
                nm.notify(1, notification("🟢 " + curName, "✓ " + ms[best] + " ms", ""));
                return;
            }
            curName = names[best];
            prefs().edit().putString("last_cfg", cfg[best]).putString("last_name", curName).putBoolean("want_on", true).apply();
            final String c = cfg[best];
            final int my = ++session;
            nm.notify(1, notification("🟢 " + curName, "", ""));
            connect(c, my);
        } catch (Throwable e) {
            log("switch failed: " + e);
        }
    }

    private String switchLabel(boolean busy) {
        String l = prefs().getString("lang", "fa");
        if (busy) return "en".equals(l) ? "Finding the best server…" : "ar".equals(l) ? "جارٍ البحث عن أفضل خادم…" : "در حال پیدا کردن بهترین سرور…";
        return "en".equals(l) ? "No server answered" : "ar".equals(l) ? "لم يستجب أي خادم" : "هیچ سروری جواب نداد";
    }

    private synchronized void connect(String config, int my) {
        stopCore();
        setState("connecting");
        try {
            Builder b = new Builder();
            b.setSession(getString(R.string.app_name));
            b.setMtu(1500);
            b.addAddress("10.111.222.1", 30);
            b.addRoute("0.0.0.0", 0);
            b.addDnsServer("1.1.1.1");
            b.addDnsServer("8.8.8.8");
            try {
                b.addDisallowedApplication(getPackageName()); // Xray's own connections must not loop into the tunnel
            } catch (Exception ignored) {
            }
            // apps the user chose to keep outside the VPN (e.g. Iranian bank apps that need an Iranian IP)
            String bypass = getSharedPreferences("app", MODE_PRIVATE).getString("bypass", "");
            int nb = 0;
            for (String p : bypass.split(",")) {
                p = p.trim();
                if (p.length() == 0 || p.equals(getPackageName())) continue;
                try {
                    b.addDisallowedApplication(p);
                    nb++;
                } catch (Exception ignored) {  // uninstalled since
                }
            }
            if (nb > 0) log("outside the VPN: " + nb + " apps");
            tun = b.establish();
            if (tun == null) throw new Exception("VPN permission missing");
            log("tun ok, starting core");
            go.Seq.setContext(getApplicationContext());
            Libv2ray.initCoreEnv(getFilesDir().getAbsolutePath(), "");
            core = Libv2ray.newCoreController(this);
            core.startLoop(config, tun.getFd());
            log("core started");
            speedLoop(my);
            NotifyJob.schedule(getApplicationContext());
            final android.content.Context ctx = getApplicationContext();
            new Thread(new Runnable() {  // while connected, check for announcements every 5 minutes (faster than the job)
                @Override
                public void run() {
                    while (core != null) {
                        try {
                            Thread.sleep(20 * 60 * 1000L);  // announcements (the 15-minute job also covers this)
                            if (core == null) break;
                            NotifyJob.check(ctx);
                        } catch (InterruptedException e) {
                            break;
                        } catch (Throwable e) {
                            log("notify: " + e);
                        }
                    }
                }
            }).start();
            if (!core.getIsRunning()) throw new Exception("core not running");
            setState("checking");
            long ms = -1;
            for (int i = 0; i < 2 && ms <= 0 && my == session; i++) {
                try {
                    ms = core.measureDelay("https://www.gstatic.com/generate_204");
                    log("ping " + ms + " ms");
                } catch (Throwable e) {
                    log("ping failed: " + e);
                }
            }
            if (my != session) return;
            setState(ms > 0 ? "connected:" + ms : "noping");
        } catch (Throwable e) {
            log("connect failed: " + e);
            stopCore();
            setState("error:" + e.getMessage());
            try {
                stopForeground(true);
            } catch (Throwable ignored) {
            }
        }
    }

    private synchronized void stopAll() {
        session++;
        stopCore();
        stopForeground(true);
        setState("disconnected");
        stopSelf();
    }

    private void stopCore() {
        try {
            if (core != null && core.getIsRunning()) core.stopLoop();
        } catch (Exception ignored) {
        }
        core = null;
        try {
            if (tun != null) tun.close();
        } catch (Exception ignored) {
        }
        tun = null;
    }

    @Override
    public void onRevoke() {
        prefs().edit().putBoolean("want_on", false).apply();  // another VPN took over, or the user revoked it
        stopAll();
    }

    @Override
    public void onDestroy() {
        stopCore();
        state = "disconnected";
        super.onDestroy();
    }

    static volatile String curName = "";

    private static String speed(long b) {
        if (b < 1024) return b + " B/s";
        if (b < 1024 * 1024) return (b / 1024) + " KB/s";
        return String.format(java.util.Locale.US, "%.1f MB/s", b / 1048576.0);
    }

    private static String total(long b) {
        if (b < 1024 * 1024) return (b / 1024) + " KB";
        if (b < 1024L * 1024 * 1024) return String.format(java.util.Locale.US, "%.1f MB", b / 1048576.0);
        return String.format(java.util.Locale.US, "%.2f GB", b / 1073741824.0);
    }

    private boolean screenOn() {
        try {
            android.os.PowerManager pm = (android.os.PowerManager) getSystemService(POWER_SERVICE);
            return Build.VERSION.SDK_INT >= 20 ? pm.isInteractive() : pm.isScreenOn();
        } catch (Throwable e) {
            return true;
        }
    }

    /** While connected, the notification shows the live download / upload speed (updated every second). */
    private void speedLoop(final int my) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
                long[] last = traffic();
                while (core != null && my == session) {
                    try {
                        Thread.sleep(1000);
                    } catch (InterruptedException e) {
                        break;
                    }
                    if (core == null || my != session) break;
                    if (!screenOn()) {  // nobody is looking: don't wake up every second
                        last = traffic();
                        try {
                            Thread.sleep(4000);
                        } catch (InterruptedException e) {
                            break;
                        }
                        continue;
                    }
                    if (!state.startsWith("connected")) {
                        last = traffic();
                        continue;
                    }
                    long[] t = traffic();
                    long down = Math.max(0, t[0] - last[0]), up = Math.max(0, t[1] - last[1]);
                    last = t;
                    String line = "↓ " + speed(down) + "     ↑ " + speed(up);
                    String sub = "↓ " + total(Math.max(0, t[0] - rx0)) + "  ↑ " + total(Math.max(0, t[1] - tx0));
                    try {
                        nm.notify(1, notification("🟢 " + curName, line, sub));
                    } catch (Throwable e) {
                        log("speed notify: " + e);
                        break;
                    }
                }
            }
        }).start();
    }

    private Notification notification(String name) {
        curName = name == null ? "" : name;
        return notification("🟢 " + curName, "", "");
    }

    private static boolean channelMade = false;

    private String stopLabel() {
        String l = getSharedPreferences("app", MODE_PRIVATE).getString("lang", "fa");
        return "en".equals(l) ? "Disconnect" : "ar".equals(l) ? "قطع الاتصال" : "قطع اتصال";
    }

    private Notification notification(String title, String line, String sub) {
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        Notification.Builder nb;
        if (Build.VERSION.SDK_INT >= 26) {
            if (!channelMade) {
                nm.createNotificationChannel(new NotificationChannel(CHANNEL, getString(R.string.app_name), NotificationManager.IMPORTANCE_LOW));
                channelMade = true;
            }
            nb = new Notification.Builder(this, CHANNEL);
        } else {
            nb = new Notification.Builder(this);
        }
        Intent open = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(this, 0, open, Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);
        nb.setContentTitle(line.length() > 0 ? title : getString(R.string.app_name))
                .setContentText(line.length() > 0 ? line : title)
                .setSmallIcon(R.mipmap.ic_launcher).setContentIntent(pi).setOngoing(true).setOnlyAlertOnce(true).setShowWhen(false);
        if (sub.length() > 0) nb.setSubText(sub);
        Intent stop = new Intent(this, VpnSvc.class);
        stop.setAction(ACTION_STOP);
        PendingIntent sp = PendingIntent.getService(this, 1, stop, Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);
        if (state.startsWith("connected") || state.equals("noping")) {  // "Switch": move to the fastest server
            Intent sw = new Intent(this, VpnSvc.class);
            sw.setAction(ACTION_SWITCH);
            PendingIntent swp = PendingIntent.getService(this, 2, sw, Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);
            String l = prefs().getString("lang", "fa");
            nb.addAction(android.R.drawable.ic_menu_rotate, "en".equals(l) ? "⚡ Switch" : "ar".equals(l) ? "⚡ تبديل" : "⚡ سوییچ", swp);
        }
        nb.addAction(android.R.drawable.ic_menu_close_clear_cancel, "⏹ " + stopLabel(), sp);
        return nb.build();
    }

    // ---- CoreCallbackHandler (called by Xray) ----
    @Override
    public long startup() {
        return 0;
    }

    @Override
    public long shutdown() {
        return 0;
    }

    @Override
    public long onEmitStatus(long code, String message) {
        log("core: " + message);
        return 0;
    }
}
