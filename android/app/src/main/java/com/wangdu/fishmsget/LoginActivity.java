package com.wangdu.fishmsget;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.Gravity;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;

/**
 * 可视化登录：App 里直接打开闲鱼网页，用户自己扫码/输密码，
 * 登录完成后把 WebView 里的 Cookie 交给 Python 存下来 —— 不用再去电脑上复制粘贴。
 */
public class LoginActivity extends Activity {

    private static final String TAG = "fishmsget";

    private static final String[] URLS = {
            "https://www.goofish.com",
            "https://h5api.m.goofish.com",
            "https://passport.goofish.com",
            "https://www.taobao.com",
            "https://login.taobao.com",
    };

    private WebView web;
    private TextView tip;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.WHITE);

        tip = new TextView(this);
        tip.setText("在下面用闲鱼账号登录（手机验证码或账号密码都行）。\n登录成功后，点最下面黄色按钮保存。");
        tip.setTextSize(13f);
        tip.setPadding(28, 26, 28, 20);
        tip.setTextColor(Color.parseColor("#333333"));
        root.addView(tip, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        web = new WebView(this);
        root.addView(web, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        Button done = new Button(this);
        done.setText("我已经登录好了，抓取 Cookie");
        done.setBackgroundColor(Color.parseColor("#FFB300"));
        done.setTextColor(Color.parseColor("#1A1A1A"));
        done.setTextSize(15f);
        done.setAllCaps(false);
        root.addView(done, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        setContentView(root);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setSupportZoom(false);
        // 淘宝系对 WebView 的 UA 有特征识别，去掉 wv 标记，伪装成手机 Chrome
        String ua = s.getUserAgentString();
        s.setUserAgentString(ua.replace("; wv", "").replace("Version/4.0 ", ""));

        CookieManager cm = CookieManager.getInstance();
        cm.setAcceptCookie(true);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
            cm.setAcceptThirdPartyCookies(web, true);
        }

        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                updateTip();
            }
        });
        web.loadUrl("https://www.goofish.com/");

        done.setOnClickListener(v -> harvest());
    }

    /** 游客态也会下发 cookie2，只有 unb（用户 ID）/ tracknick（昵称）才是真登录 */
    private static boolean looksLogged(String c) {
        return c.contains("unb=") || c.contains("tracknick=") || c.contains("lgc=");
    }

    private void updateTip() {
        boolean looksLogged = looksLogged(collect());
        tip.setText(looksLogged
                ? "看起来已经登录了，点最下面按钮保存后就可以抓取。"
                : "在下面用闲鱼账号登录（手机验证码或账号密码都行）。\n登录成功后，点最下面黄色按钮保存。");
    }

    private String collect() {
        CookieManager cm = CookieManager.getInstance();
        StringBuilder sb = new StringBuilder();
        for (String u : URLS) {
            String c = cm.getCookie(u);
            if (c != null && !c.isEmpty()) {
                if (sb.length() > 0) sb.append("; ");
                sb.append(c);
            }
        }
        // 去重：同名 key 保留第一次出现的
        String[] parts = sb.toString().split(";\\s*");
        StringBuilder out = new StringBuilder();
        java.util.HashSet<String> seen = new java.util.HashSet<>();
        for (String p : parts) {
            int eq = p.indexOf('=');
            if (eq <= 0) continue;
            String k = p.substring(0, eq).trim();
            if (k.isEmpty() || !seen.add(k)) continue;
            if (out.length() > 0) out.append("; ");
            out.append(p.trim());
        }
        return out.toString();
    }

    private void harvest() {
        String cookie = collect();
        if (cookie.isEmpty()) {
            Toast.makeText(this, "还没拿到 Cookie，先在页面里登录一下", Toast.LENGTH_LONG).show();
            return;
        }
        if (!looksLogged(cookie)) {
            Toast.makeText(this, "看起来还没登录成功，先完成登录再来点", Toast.LENGTH_LONG).show();
            return;
        }
        try {
            PyObject bridge = Python.getInstance().getModule("core.bridge");
            PyObject res = bridge.callAttr("set_cookie", cookie);
            String txt = res == null ? "" : res.toString();
            if (txt.contains("\"ok\": true")) {
                Toast.makeText(this, "登录信息已保存，回去点「刷新」就能抓了", Toast.LENGTH_LONG).show();
                setResult(RESULT_OK, new Intent());
                finish();
            } else {
                Toast.makeText(this, "保存失败：" + txt, Toast.LENGTH_LONG).show();
            }
        } catch (Exception e) {
            Log.w(TAG, "set_cookie failed: " + e);
            Toast.makeText(this, "保存失败：" + e, Toast.LENGTH_LONG).show();
        }
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) {
            web.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
