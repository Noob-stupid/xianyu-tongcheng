package com.wangdu.fishmsget;

import android.app.Activity;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Intent;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.ViewGroup;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONObject;

/**
 * WebView 壳 + Python 桥 + 系统通知。
 * 界面仍是桌面端那套 HTML/CSS/JS（assets/web），数据操作走 FishNative 桥调 Python，
 * 抓取由前台服务保活，发现新帖直接弹系统通知，点通知回到对应帖子。
 */
public class MainActivity extends Activity {

    public static final String CHANNEL_ID = "fish_fresh";
    private static final String TAG = "fishmsget";
    private static final int FRESH_NOTIFY_BASE = 2000;

    private WebView web;
    private PyObject bridge;
    private static String pendingItemId = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        if (!Python.isStarted()) {
            Python.start(new AndroidPlatform(this));
        }
        bridge = Python.getInstance().getModule("core.bridge");
        bridge.callAttr("init", getFilesDir().getAbsolutePath());

        createChannel();
        requestNotifyPermission();
        startWatchService();
        handleIntent(getIntent());

        FrameLayout root = new FrameLayout(this);
        web = new WebView(this);
        web.setLayoutParams(new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        root.addView(web);
        setContentView(root);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(true);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setSupportZoom(false);

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return handleUri(request.getUrl());
            }

            @Override
            @SuppressWarnings("deprecation")
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return handleUri(Uri.parse(url));
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                flushPendingItem();
            }
        });

        web.addJavascriptInterface(new NativeBridge(), "FishNative");
        web.loadUrl("file:///android_asset/web/index.html");
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == 202 && web != null) {
            web.post(new Runnable() {
                @Override public void run() {
                    // 重新加载：设置页会显示「已配置 Cookie」，用户直接点刷新
                    web.reload();
                }
            });
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleIntent(intent);
        flushPendingItem();
    }

    private void handleIntent(Intent intent) {
        if (intent == null) return;
        String id = intent.getStringExtra("item_id");
        if (id != null && !id.isEmpty()) pendingItemId = id;
    }

    private void flushPendingItem() {
        if (pendingItemId.isEmpty() || web == null) return;
        final String id = pendingItemId;
        pendingItemId = "";
        web.post(new Runnable() {
            @Override public void run() {
                web.evaluateJavascript(
                    "window.__openItemById && window.__openItemById('" + id + "')", null);
            }
        });
    }

    // ---------- 通知 ----------
    private void createChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel c = new NotificationChannel(
                    CHANNEL_ID, "新帖提醒", NotificationManager.IMPORTANCE_HIGH);
            c.setDescription("望都/保定同城新帖");
            c.enableVibration(true);
            NotificationManager nm = getSystemService(NotificationManager.class);
            if (nm != null) nm.createNotificationChannel(c);
        }
    }

    private void requestNotifyPermission() {
        if (Build.VERSION.SDK_INT >= 33) {
            if (checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                    != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 101);
            }
        }
    }

    private void startWatchService() {
        try {
            Intent svc = new Intent(this, WatchService.class);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(svc);
            } else {
                startService(svc);
            }
        } catch (Exception e) {
            Log.w(TAG, "startForegroundService failed: " + e);
        }
    }

    private void showFresh(String title, String body, String itemId) {
        try {
            Intent open = new Intent(this, MainActivity.class);
            open.putExtra("item_id", itemId == null ? "" : itemId);
            open.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) flags |= PendingIntent.FLAG_IMMUTABLE;
            PendingIntent pi = PendingIntent.getActivity(
                    this, Math.abs((itemId == null ? "" : itemId).hashCode()), open, flags);

            Notification.Builder b;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                b = new Notification.Builder(this, CHANNEL_ID);
            } else {
                b = new Notification.Builder(this);
            }
            b.setContentTitle(title)
             .setContentText(body)
             .setStyle(new Notification.BigTextStyle().bigText(body))
             .setSmallIcon(android.R.drawable.stat_notify_chat)
             .setAutoCancel(true)
             .setContentIntent(pi);

            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (nm != null) {
                int id = FRESH_NOTIFY_BASE + Math.abs((itemId == null ? "" : itemId).hashCode() % 1000);
                nm.notify(id, b.build());
            }
        } catch (Exception e) {
            Log.w(TAG, "notify failed: " + e);
        }
    }

    // ---------- URL ----------
    private boolean handleUri(Uri uri) {
        if (uri == null) return true;
        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase();
        if (scheme.equals("file") || scheme.equals("about")) return false;
        if (scheme.equals("http") || scheme.equals("https")) return openExternal(uri);
        try {
            Intent i = new Intent(Intent.ACTION_VIEW, uri);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
            return true;
        } catch (Exception e) {
            return openExternal(Uri.parse("https://www.goofish.com/"));
        }
    }

    private boolean openExternal(Uri uri) {
        try {
            Intent i = new Intent(Intent.ACTION_VIEW, uri);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
        } catch (Exception ignored) {
            return false;
        }
        return true;
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) {
            web.goBack();
        } else {
            super.onBackPressed();
        }
    }

    /** JS 侧入口：FishNative.call / notify / pendingItem */
    public class NativeBridge {
        @JavascriptInterface
        public String call(String method, String path, String bodyJson, String queryJson) {
            try {
                PyObject out = bridge.callAttr("handle",
                        method == null ? "GET" : method,
                        path == null ? "/" : path,
                        bodyJson == null ? "" : bodyJson,
                        queryJson == null ? "" : queryJson);
                return out == null ? "{\"ok\":false,\"error\":\"空返回\"}" : out.toString();
            } catch (Exception e) {
                try {
                    JSONObject o = new JSONObject();
                    o.put("ok", false);
                    o.put("error", String.valueOf(e));
                    return o.toString();
                } catch (Exception ignored) {
                    return "{\"ok\":false,\"error\":\"bridge failed\"}";
                }
            }
        }

        @JavascriptInterface
        public void notify(String title, String body, String itemId) {
            showFresh(title, body, itemId);
        }

        @JavascriptInterface
        public void login() {
            runOnUiThread(new Runnable() {
                @Override public void run() {
                    startActivityForResult(new Intent(MainActivity.this, LoginActivity.class), 202);
                }
            });
        }

        @JavascriptInterface
        public String pendingItem() {
            String id = pendingItemId;
            pendingItemId = "";
            return id;
        }
    }
}
