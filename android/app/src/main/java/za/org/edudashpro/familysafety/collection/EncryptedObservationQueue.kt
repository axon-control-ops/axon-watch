package za.org.edudashpro.familysafety.collection

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.core.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import za.org.edudashpro.familysafety.api.ObservationWire
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey

/** Bounded, credential-encrypted offline queue. Expired entries are never uploaded. */
class EncryptedObservationQueue(private val context: Context) {
    private val file = AtomicFile(context.filesDir.resolve("observations.queue"))
    private val alias = "family-safety-observation-queue-v1"
    @Synchronized fun append(item: ObservationWire) {
        val items = load().filter { !expired(it) }.takeLast(199).toMutableList(); items += item; write(items)
    }
    @Synchronized fun take(limit: Int = 50): List<ObservationWire> = load().filter { !expired(it) }.take(limit)
    @Synchronized fun remove(keys: Set<String>) = write(load().filterNot { it.idempotencyKey in keys })
    @Synchronized fun clear() = file.delete()
    private fun expired(item: ObservationWire): Boolean = try { java.time.Instant.parse(item.observedAt).isBefore(java.time.Instant.now().minus(java.time.Duration.ofDays(if (item.observationType == "notification") 1 else 7))) } catch (_: Exception) { true }
    private fun load(): List<ObservationWire> = try {
        val decoded = decrypt(file.openRead().use { it.readBytes() })
        val list = JSONArray(decoded); buildList { for (i in 0 until list.length()) add(fromJson(list.getJSONObject(i))) }
    } catch (_: Exception) { emptyList() }
    private fun write(items: List<ObservationWire>) {
        val array = JSONArray(); items.forEach { array.put(toJson(it)) }
        val stream = file.startWrite(); try { stream.write(encrypt(array.toString()).toByteArray()); file.finishWrite(stream) } catch (e: Exception) { file.failWrite(stream); throw e }
    }
    private fun toJson(item: ObservationWire) = JSONObject().put("key", item.idempotencyKey).put("type", item.observationType).put("at", item.observedAt).put("elapsed", item.elapsedRealtimeMs).put("boot", item.bootId).put("motion", item.motionState).put("payload", item.payload)
    private fun fromJson(value: JSONObject) = ObservationWire(value.getString("key"), value.getString("type"), value.getString("at"), value.optLong("elapsed").takeIf { value.has("elapsed") }, value.optString("boot").takeIf { value.has("boot") }, value.optString("motion").takeIf { value.has("motion") }, value.getString("payload"))
    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT).setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        return generator.generateKey()
    }
    private fun encrypt(value: String): String { val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()) }; return Base64.encodeToString(cipher.iv + cipher.doFinal(value.toByteArray()), Base64.NO_WRAP) }
    private fun decrypt(value: ByteArray): String { val bytes = Base64.decode(value, Base64.NO_WRAP); val cipher = Cipher.getInstance("AES/GCM/NoPadding"); cipher.init(Cipher.DECRYPT_MODE, key(), javax.crypto.spec.GCMParameterSpec(128, bytes.copyOfRange(0, 12))); return cipher.doFinal(bytes.copyOfRange(12, bytes.size)).decodeToString() }
}
