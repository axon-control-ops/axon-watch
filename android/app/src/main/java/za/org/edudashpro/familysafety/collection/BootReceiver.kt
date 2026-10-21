package za.org.edudashpro.familysafety.collection

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        // A restart never promises immediate collection; actual permission/service state is rechecked in the visible app.
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) SyncWorker.schedule(context)
    }
}
