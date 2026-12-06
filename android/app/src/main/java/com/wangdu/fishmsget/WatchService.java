package com.wangdu.fishmsget;

import android.app.Notification;
import android.app.Service;
import android.content.Intent;
import android.os.Build;
import android.os.IBinder;

/** 前台服务：让 App 挂在后台时进程不被回收，抓取线程才能持续盯新帖。 */
public class WatchService extends Service {

    public static final int FG_ID = 9001;

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        startForeground(FG_ID, buildNotification());
        return START_STICKY;
    }

    private Notification buildNotification() {
        Notification.Builder b;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            b = new Notification.Builder(this, MainActivity.CHANNEL_ID);
        } else {
            b = new Notification.Builder(this);
        }
        return b.setContentTitle("望都同城求助")
                .setContentText("正在后台盯着保定/望都的新帖")
                .setSmallIcon(android.R.drawable.stat_notify_chat)
                .setOngoing(true)
                .build();
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }
}
