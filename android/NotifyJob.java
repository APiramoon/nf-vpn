package __PKG__;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URL;
import java.security.KeyStore;
import java.security.cert.CertificateException;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;

/** Checks our server for new announcements (sent from the bot) about every 15 minutes and shows them as notifications. */
public class NotifyJob extends JobService {
    static final int JOB_ID = 4242;
    static final String CHANNEL = "news";

    static void schedule(Context c) {
        try {
            JobScheduler js = (JobScheduler) c.getSystemService(Context.JOB_SCHEDULER_SERVICE);
            if (js == null) return;
            for (JobInfo j : js.getAllPendingJobs()) if (j.getId() == JOB_ID) return;
            JobInfo info = new JobInfo.Builder(JOB_ID, new ComponentName(c, NotifyJob.class))
                    .setPeriodic(15 * 60 * 1000L)
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .build();
            js.schedule(info);
        } catch (Throwable e) {
            VpnSvc.log("notify schedule: " + e);
        }
    }

    @Override
    public boolean onStartJob(final JobParameters params) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    check(NotifyJob.this);
                } catch (Throwable e) {
                    VpnSvc.log("notify: " + e);
                }
                jobFinished(params, false);
            }
        }).start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return true;
    }

    /** Asks the server for announcements newer than the last one shown. */
    static void check(Context c) throws Exception {
        SharedPreferences p = c.getSharedPreferences("app", Context.MODE_PRIVATE);
        long last = Long.parseLong(p.getString("notify_last", "0"));
        JSONObject cfg = new JSONObject(read(c.getAssets().open("config.json")));
        String base = "https://" + cfg.getString("host") + ":" + cfg.getInt("port");
        HttpsURLConnection h = (HttpsURLConnection) new URL(base + "/free/api/notify").openConnection();
        h.setSSLSocketFactory(ssl(c).getSocketFactory());
        h.setHostnameVerifier(new javax.net.ssl.HostnameVerifier() {
            @Override
            public boolean verify(String host, javax.net.ssl.SSLSession s) {
                try {  // our own pinned certificate, otherwise normal hostname checking
                    java.security.cert.Certificate[] pc = s.getPeerCertificates();
                    if (pinned != null && pc.length > 0 && pc[0].equals(pinned)) return true;
                } catch (Exception ignored) {
                }
                return HttpsURLConnection.getDefaultHostnameVerifier().verify(host, s);
            }
        });
        h.setConnectTimeout(15000);
        h.setReadTimeout(20000);
        h.setRequestMethod("POST");
        h.setRequestProperty("Content-Type", "application/json");
        h.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android " + Build.VERSION.RELEASE + ") Chrome/131.0 Mobile NUFiLTER");
        byte[] body = ("{\"after\":" + last + "}").getBytes("UTF-8");
        h.setDoOutput(true);
        h.setFixedLengthStreamingMode(body.length);
        OutputStream os = h.getOutputStream();
        os.write(body);
        os.close();
        if (h.getResponseCode() != 200) return;
        JSONObject res = new JSONObject(read(h.getInputStream()));
        JSONArray items = res.getJSONArray("items");
        long max = last;
        for (int i = 0; i < items.length(); i++) {
            JSONObject it = items.getJSONObject(i);
            long id = it.getLong("id");
            if (id > max) max = id;
            if (last == 0 && i < items.length() - 1) continue;  // first run: only the newest one
            show(c, (int) id, it.optString("title"), it.optString("text"), it.optString("url"));
        }
        if (last == 0 && items.length() == 0) max = res.optLong("max", 0);
        if (max != last) p.edit().putString("notify_last", String.valueOf(max)).apply();
    }

    static void show(Context c, int id, String title, String text, String url) {
        NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
        if (Build.VERSION.SDK_INT >= 26)
            nm.createNotificationChannel(new NotificationChannel(CHANNEL, "اعلان‌ها", NotificationManager.IMPORTANCE_HIGH));
        Intent open = url != null && url.length() > 0 ? new Intent(Intent.ACTION_VIEW, Uri.parse(url)) : new Intent(c, MainActivity.class);
        open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        PendingIntent pi = PendingIntent.getActivity(c, id, open, PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(c, CHANNEL) : new Notification.Builder(c);
        b.setContentTitle(title.length() > 0 ? title : c.getString(R.string.app_name)).setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setSmallIcon(R.drawable.ic_notify).setContentIntent(pi).setAutoCancel(true);
        nm.notify(1000 + id, b.build());
    }

    static String read(InputStream in) throws Exception {
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
        in.close();
        return bo.toString("UTF-8");
    }

    private static SSLContext ctx;
    private static X509TrustManager extra;
    private static volatile X509Certificate pinned;
    private static boolean extraLoaded;

    /** Old Android (5-7) lacks newer root certificates (Let's Encrypt ISRG, Google GTS...): we ship them in assets. */
    static synchronized X509TrustManager extraRoots(Context c) {
        if (extraLoaded) return extra;
        extraLoaded = true;
        try {
            CertificateFactory cf = CertificateFactory.getInstance("X.509");
            KeyStore ks = KeyStore.getInstance(KeyStore.getDefaultType());
            ks.load(null, null);
            InputStream in = c.getAssets().open("extra_roots.pem");
            int i = 0;
            for (java.security.cert.Certificate cert : cf.generateCertificates(in)) ks.setCertificateEntry("r" + (i++), cert);
            in.close();
            TrustManagerFactory tmf = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
            tmf.init(ks);
            for (TrustManager t : tmf.getTrustManagers()) if (t instanceof X509TrustManager) extra = (X509TrustManager) t;
        } catch (Throwable e) {
            VpnSvc.log("extra roots: " + e);
        }
        return extra;
    }

    static void checkWithExtra(Context c, X509TrustManager system, X509Certificate[] chain, String a) throws CertificateException {
        CertificateException first = null;
        if (system != null) {
            try {
                system.checkServerTrusted(chain, a);
                return;
            } catch (CertificateException e) {
                first = e;
            }
        }
        X509TrustManager x = extraRoots(c);
        if (x == null) throw first != null ? first : new CertificateException("untrusted");
        x.checkServerTrusted(chain, a);
    }

    static synchronized SSLContext ssl(Context c) throws Exception {
        if (ctx != null) return ctx;
        CertificateFactory cf = CertificateFactory.getInstance("X.509");
        InputStream in = c.getAssets().open("server.pem");
        final X509Certificate mine = (X509Certificate) cf.generateCertificate(in);
        pinned = mine;
        in.close();
        TrustManagerFactory tmf = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        tmf.init((KeyStore) null);
        X509TrustManager sys = null;
        for (TrustManager t : tmf.getTrustManagers()) if (t instanceof X509TrustManager) sys = (X509TrustManager) t;
        final X509TrustManager system = sys;
        TrustManager tm = new X509TrustManager() {
            @Override
            public void checkClientTrusted(X509Certificate[] chain, String a) throws CertificateException {
                throw new CertificateException("no");
            }

            @Override
            public void checkServerTrusted(X509Certificate[] chain, String a) throws CertificateException {
                if (chain != null && chain.length > 0 && chain[0].equals(mine)) return;
                checkWithExtra(c, system, chain, a);
            }

            @Override
            public X509Certificate[] getAcceptedIssuers() {
                return system != null ? system.getAcceptedIssuers() : new X509Certificate[0];
            }
        };
        SSLContext s = SSLContext.getInstance("TLS");
        s.init(null, new TrustManager[]{tm}, null);
        ctx = s;
        return s;
    }
}
