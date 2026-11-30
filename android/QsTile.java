package __PKG__;

import android.annotation.TargetApi;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.VpnService;
import android.os.Build;
import android.service.quicksettings.Tile;
import android.service.quicksettings.TileService;

/** Quick-settings tile (pull-down menu): one tap connects to the last server, another tap disconnects. */
@TargetApi(24)
public class QsTile extends TileService {
    @Override
    public void onStartListening() {
        refresh();
    }

    @Override
    public void onTileAdded() {
        refresh();
    }

    private void refresh() {
        Tile t = getQsTile();
        if (t == null) return;
        String s = VpnSvc.state;
        boolean on = s.startsWith("connected") || s.equals("noping");
        boolean busy = s.equals("connecting") || s.equals("checking");
        t.setState(on || busy ? Tile.STATE_ACTIVE : Tile.STATE_INACTIVE);
        t.setLabel(getString(R.string.app_name));
        if (Build.VERSION.SDK_INT >= 29) {
            String cur = VpnSvc.curName;
            t.setSubtitle(on ? (cur == null || cur.length() == 0 ? "✓" : cur) : busy ? "…" : "");
        }
        t.updateTile();
    }

    @Override
    public void onClick() {
        String s = VpnSvc.state;
        if (s.startsWith("connected") || s.equals("noping") || s.equals("connecting") || s.equals("checking")) {
            Intent i = new Intent(this, VpnSvc.class);
            i.setAction(VpnSvc.ACTION_STOP);
            startService(i);
            return;
        }
        SharedPreferences p = getSharedPreferences("app", MODE_PRIVATE);
        String cfg = p.getString("last_cfg", "");
        if (cfg.length() == 0 || VpnService.prepare(this) != null) {  // never connected yet / VPN permission needed → open the app
            openApp();
            return;
        }
        Intent i = new Intent(this, VpnSvc.class);
        i.setAction(VpnSvc.ACTION_CONNECT);
        i.putExtra("config", cfg);
        i.putExtra("name", p.getString("last_name", ""));
        try {
            if (Build.VERSION.SDK_INT >= 26) startForegroundService(i);
            else startService(i);
        } catch (Throwable e) {
            VpnSvc.log("tile: " + e);
            openApp();
            return;
        }
        Tile t = getQsTile();
        if (t != null) {
            t.setState(Tile.STATE_ACTIVE);
            t.updateTile();
        }
    }

    @SuppressWarnings("deprecation")
    private void openApp() {
        Intent a = new Intent(this, MainActivity.class);
        a.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                android.app.PendingIntent pi = android.app.PendingIntent.getActivity(this, 3, a, android.app.PendingIntent.FLAG_IMMUTABLE);
                startActivityAndCollapse(pi);
            } else {
                startActivityAndCollapse(a);
            }
        } catch (Throwable e) {
            startActivity(a);
        }
    }
}
