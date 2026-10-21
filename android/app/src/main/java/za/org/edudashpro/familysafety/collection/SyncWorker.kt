package za.org.edudashpro.familysafety.collection

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.Constraints
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import za.org.edudashpro.familysafety.BuildConfig
import za.org.edudashpro.familysafety.api.ApiClient
import za.org.edudashpro.familysafety.api.CredentialStore

class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val queue = EncryptedObservationQueue(applicationContext); val items = queue.take(); val token = CredentialStore(applicationContext).accessToken() ?: return@withContext Result.success()
        if (items.isEmpty()) return@withContext Result.success()
        try { ApiClient(BuildConfig.API_BASE_URL).uploadObservations(token, items); queue.remove(items.map { it.idempotencyKey }.toSet()); Result.success() }
        catch (error: za.org.edudashpro.familysafety.api.ApiException) { if (error.httpCode == 410) { queue.clear(); CredentialStore(applicationContext).clear(); Result.success() } else Result.retry() }
        catch (_: Exception) { Result.retry() }
    }
    companion object {
        fun schedule(context: Context) = WorkManager.getInstance(context).enqueueUniqueWork("family-safety-upload", ExistingWorkPolicy.KEEP, OneTimeWorkRequestBuilder<SyncWorker>().setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).build())
    }
}
