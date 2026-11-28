package com.yawmiyati.app.data.push

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import com.yawmiyati.app.MainActivity
import com.yawmiyati.app.R

/**
 * Receives pushes. In the background Android shows them itself (channel and icon from the manifest)
 * and a tap opens MainActivity with the data as extras; in the foreground they arrive here.
 */
class WathbMessagingService : FirebaseMessagingService() {

    override fun onNewToken(token: String) {
        PushTokens.registerInBackground(token)
    }

    override fun onMessageReceived(message: RemoteMessage) {
        val title = message.notification?.title ?: return
        show(this, title, message.notification?.body.orEmpty(), message.data)
    }

    companion object {
        const val CHANNEL_ID = "wathb_alerts"

        fun createChannel(context: Context) {
            val channel = NotificationChannel(CHANNEL_ID, "تنبيهات وَثْب", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "عروض العمل والمهام والأجور"
            }
            context.getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }

        fun show(context: Context, title: String, body: String, data: Map<String, String>) {
            if (Build.VERSION.SDK_INT >= 33 &&
                ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
            ) return
            val intent = Intent(context, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP
                data.forEach { (key, value) -> putExtra(key, value) }
            }
            val id = (data["notification_id"] ?: "$title$body").hashCode()
            val tap = PendingIntent.getActivity(context, id, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            val notification = NotificationCompat.Builder(context, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_wathb)
                .setContentTitle(title)
                .setContentText(body)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setAutoCancel(true)
                .setContentIntent(tap)
                .build()
            try {
                NotificationManagerCompat.from(context).notify(id, notification)
            } catch (_: SecurityException) {
            }
        }
    }
}
