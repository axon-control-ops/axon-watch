package za.org.edudashpro.familysafety.collection

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import org.json.JSONObject

class LocationCollectionService : Service(), LocationListener {
    private lateinit var manager: LocationManager
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        createChannel(); startForeground(7, NotificationCompat.Builder(this, "supervision-location").setSmallIcon(za.org.edudashpro.familysafety.R.drawable.ic_supervision).setContentTitle("Family Safety supervision is active").setContentText("Location sharing is enabled on this phone.").setOngoing(true).build())
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED) { stopSelf(); return START_NOT_STICKY }
        manager = getSystemService(LocationManager::class.java)
        try { manager.requestLocationUpdates(LocationManager.GPS_PROVIDER, 5 * 60 * 1000L, 0f, this); manager.requestLocationUpdates(LocationManager.NETWORK_PROVIDER, 15 * 60 * 1000L, 0f, this) } catch (_: SecurityException) { stopSelf() }
        return START_STICKY
    }
    override fun onLocationChanged(location: Location) {
        val motion = if (location.speed > 0.8f) "moving" else "stationary"
        EncryptedObservationQueue(this).append(CollectionGate.wire("location", JSONObject().put("latitude", location.latitude).put("longitude", location.longitude).put("accuracy_meters", location.accuracy).put("provider", location.provider), motion))
        SyncWorker.schedule(this)
    }
    override fun onDestroy() { if (::manager.isInitialized) manager.removeUpdates(this); super.onDestroy() }
    override fun onBind(intent: Intent?): IBinder? = null
    private fun createChannel() { (getSystemService(NotificationManager::class.java)).createNotificationChannel(NotificationChannel("supervision-location", "Family Safety location sharing", NotificationManager.IMPORTANCE_LOW)) }
    companion object { fun start(context: Context) = ContextCompat.startForegroundService(context, Intent(context, LocationCollectionService::class.java)); fun stop(context: Context) = context.stopService(Intent(context, LocationCollectionService::class.java)) }
}
