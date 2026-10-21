package za.org.edudashpro.familysafety.collection

import android.Manifest
import android.app.usage.UsageStatsManager
import android.content.Context
import android.content.pm.PackageManager
import android.provider.CallLog
import androidx.core.content.ContextCompat
import org.json.JSONObject
import za.org.edudashpro.familysafety.api.ObservationWire
import java.time.Instant
import java.util.UUID

object CollectionGate {
    fun has(context: Context, permission: String) = ContextCompat.checkSelfPermission(context, permission) == PackageManager.PERMISSION_GRANTED
    fun wire(type: String, payload: JSONObject, motion: String? = null) = ObservationWire(UUID.randomUUID().toString(), type, Instant.now().toString(), android.os.SystemClock.elapsedRealtime(), bootId(), motion, payload.toString())
    private fun bootId() = android.os.Build.FINGERPRINT.take(90) // Conservative boot marker; server marks it uncertain if absent.
}

object AppUsageCollector {
    fun collect(context: Context): List<ObservationWire> {
        val usage = context.getSystemService(UsageStatsManager::class.java) ?: return emptyList()
        val end = System.currentTimeMillis(); val start = end - 15 * 60 * 1000
        return usage.queryUsageStats(UsageStatsManager.INTERVAL_DAILY, start, end).filter { it.totalTimeInForeground > 0 }.map {
            CollectionGate.wire("app_usage", JSONObject().put("package", it.packageName).put("foreground_ms", it.totalTimeInForeground).put("window_start", start).put("window_end", end))
        }
    }
}

object CallLogCollector {
    fun collectRecent(context: Context): List<ObservationWire> {
        if (!CollectionGate.has(context, Manifest.permission.READ_CALL_LOG)) return emptyList()
        val columns = arrayOf(CallLog.Calls.TYPE, CallLog.Calls.NUMBER, CallLog.Calls.DATE, CallLog.Calls.DURATION)
        return context.contentResolver.query(CallLog.Calls.CONTENT_URI, columns, "${CallLog.Calls.DATE}>?", arrayOf((System.currentTimeMillis() - 15 * 60 * 1000).toString()), "${CallLog.Calls.DATE} DESC")?.use { cursor ->
            buildList { while (cursor.moveToNext()) {
                val direction = when (cursor.getInt(0)) { CallLog.Calls.INCOMING_TYPE -> "incoming"; CallLog.Calls.OUTGOING_TYPE -> "outgoing"; CallLog.Calls.MISSED_TYPE -> "missed"; else -> "other" }
                add(CollectionGate.wire("call_log", JSONObject().put("direction", direction).put("number", cursor.getString(1)).put("occurred_at_ms", cursor.getLong(2)).put("duration_seconds", cursor.getLong(3))))
            } }
        } ?: emptyList()
    }
}
