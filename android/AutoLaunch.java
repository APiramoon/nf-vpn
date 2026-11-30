package __PKG__;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.VpnService;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.widget.Toast;

/**
 * Target of the "app + VPN" home-screen shortcuts: turns the VPN on (last server) and then opens the chosen app.
 * Invisible: it only shows a short toast while connecting.
 */
public class AutoLaunch extends Activity {
    private final Handler h = new Handler(Looper.getMainLooper());
    private String pkg;
    private long t0;
    private boolean started;

    private static boolean live(String s) {
        return s.startsWith("connected") || s.equals("noping");
    }

    private String txt(String fa, String en, String ar) {
        String l = getSharedPreferences("app", MODE_PRIVATE).getString("lang", "fa");
        return "en".equals(l) ? en : "ar".equals(l) ? ar : fa;
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        pkg = getIntent() != null ? getIntent().getStringExtra("pkg") : null;
        if (pkg == null || getPackageManager().getLaunchIntentForPackage(pkg) == null) {
            Toast.makeText(this, txt("این برنامه دیگه نصب نیست", "That app isn't installed anymore", "هذا التطبيق لم يعد مثبتاً"), Toast.LENGTH_LONG).show();
            finish();
            return;
        }
        if (live(VpnSvc.state)) {  // already on: straight to the app
            openTarget();
            return;
        }
        SharedPreferences p = getSharedPreferences("app", MODE_PRIVATE);
        String cfg = p.getString("last_cfg", "");
        if (cfg.length() == 0 || VpnService.prepare(this) != null) {  // never connected yet: the app has to be opened once
            Toast.makeText(this, txt("یه بار از خود NF VPN وصل شو تا میانبرها کار کنن", "Connect once from NF VPN so shortcuts can work",
                    "اتصل مرة من NF VPN لتعمل الاختصارات"), Toast.LENGTH_LONG).show();
            startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            finish();
            return;
        }
        Intent i = new Intent(this, VpnSvc.class).setAction(VpnSvc.ACTION_CONNECT).putExtra("config", cfg).putExtra("name", p.getString("last_name", ""));
        try {
            if (Build.VERSION.SDK_INT >= 26) startForegroundService(i);
            else startService(i);
        } catch (Throwable e) {
            VpnSvc.log("shortcut connect: " + e);
            openTarget();
            return;
        }
        Toast.makeText(this, "⚡ " + txt("NF VPN در حال اتصال…", "NF VPN connecting…", "NF VPN يتصل…"), Toast.LENGTH_SHORT).show();
        t0 = System.currentTimeMillis();
        h.postDelayed(watch, 300);
    }

    private final Runnable watch = new Runnable() {
        @Override
        public void run() {
            String s = VpnSvc.state;
            if (s.equals("connecting") || s.equals("checking")) started = true;
            if (live(s)) {
                openTarget();
                return;
            }
            boolean failed = started && (s.startsWith("error") || s.equals("disconnected"));
            if (failed || System.currentTimeMillis() - t0 > 15000) {
                Toast.makeText(AutoLaunch.this, txt("VPN وصل نشد؛ برنامه بدون VPN باز شد", "The VPN didn't connect; opened the app without it",
                        "لم يتصل VPN؛ فُتح التطبيق بدونه"), Toast.LENGTH_LONG).show();
                openTarget();
                return;
            }
            h.postDelayed(this, 300);
        }
    };

    private void openTarget() {
        h.removeCallbacksAndMessages(null);
        try {
            Intent t = getPackageManager().getLaunchIntentForPackage(pkg);
            if (t != null) startActivity(t.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (Throwable e) {
            VpnSvc.log("shortcut open " + pkg + ": " + e);
        }
        finish();
    }

    @Override
    protected void onDestroy() {
        h.removeCallbacksAndMessages(null);
        super.onDestroy();
    }
}
