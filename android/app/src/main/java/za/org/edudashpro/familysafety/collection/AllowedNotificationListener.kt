package za.org.edudashpro.familysafety.collection

import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import org.json.JSONObject

class AllowedNotificationListener : NotificationListenerService() {
    override fun onNotificationPosted(sbn: StatusBarNotification) {
        if (sbn.packageName !in setOf("com.whatsapp", "com.google.android.apps.messaging", "com.samsung.android.messaging")) return
        val extras = sbn.notification.extras
        val title = extras.getCharSequence("android.title")?.toString().orEmpty(); val text = extras.getCharSequence("android.text")?.toString().orEmpty()
        if (looksLikeOtp("$title $text")) return
        EncryptedObservationQueue(this).append(CollectionGate.wire("notification", JSONObject().put("package", sbn.packageName).put("title", title.take(500)).put("text", text.take(1000)).put("posted_at", sbn.postTime)))
        SyncWorker.schedule(this)
    }
    private fun looksLikeOtp(value: String) = Regex("(?i)(otp|verification code|one-time|authentication code)|\\b\\d{4,8}\\b").containsMatchIn(value)
}
