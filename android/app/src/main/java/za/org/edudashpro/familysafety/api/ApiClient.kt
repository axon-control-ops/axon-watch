package za.org.edudashpro.familysafety.api

import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

class ApiClient(private val baseUrl: String) {
    private fun request(path: String, method: String, token: String? = null, body: JSONObject? = null): JSONObject {
        val connection = (URL(baseUrl.trimEnd('/') + path).openConnection() as HttpURLConnection).apply {
            requestMethod = method; connectTimeout = 15_000; readTimeout = 15_000
            setRequestProperty("Accept", "application/json")
            if (token != null) setRequestProperty("Authorization", "Bearer $token")
            if (body != null) { doOutput = true; setRequestProperty("Content-Type", "application/json"); outputStream.use { it.write(body.toString().toByteArray()) } }
        }
        val stream = if (connection.responseCode in 200..299) connection.inputStream else connection.errorStream
        val result = stream?.bufferedReader()?.use { it.readText() }.orEmpty()
        if (connection.responseCode !in 200..299) throw ApiException(connection.responseCode, result)
        return if (result.isBlank()) JSONObject() else JSONObject(result)
    }
    fun login(username: String, password: String): TokenWire = token(request("/v1/auth/login", "POST", body = JSONObject().put("username", username).put("password", password)))
    fun children(token: String): List<ChildWire> = request("/v1/children", "GET", token).getJSONArray("children").toChildren()
    fun createChild(token: String, name: String): ChildWire { val r = request("/v1/children", "POST", token, JSONObject().put("display_name", name)); return ChildWire(r.getString("id"), r.getString("display_name"), r.getString("state")) }
    fun startPairing(token: String, childId: String): PairingWire { val r = request("/v1/pairings", "POST", token, JSONObject().put("child_id", childId)); return PairingWire(r.getString("pairing_id"), r.getString("pairing_secret"), r.getString("expires_at")) }
    fun claimPairing(pairingId: String, secret: String, label: String, installationId: String): String = request("/v1/pairings/$pairingId/claim", "POST", body = JSONObject().put("pairing_secret", secret).put("device_label", label).put("android_installation_id", installationId)).getString("confirmation_code")
    fun confirmPairing(token: String, pairingId: String, code: String) = request("/v1/pairings/$pairingId/confirm", "POST", token, JSONObject().put("confirmation_code", code))
    fun completePairing(pairingId: String, secret: String): TokenWire = token(request("/v1/pairings/$pairingId/complete", "POST", body = JSONObject().put("pairing_secret", secret)))
    fun uploadObservations(token: String, items: List<ObservationWire>) {
        val array = JSONArray(); items.forEach { item -> array.put(JSONObject().put("idempotency_key", item.idempotencyKey).put("observation_type", item.observationType).put("observed_at", item.observedAt).put("elapsed_realtime_ms", item.elapsedRealtimeMs).put("boot_id", item.bootId).put("motion_state", item.motionState).put("payload", JSONObject(item.payload))) }
        request("/v1/device/observations", "POST", token, JSONObject().put("observations", array))
    }
    fun deviceConfig(token: String): Set<String> { val arr = request("/v1/device/config", "GET", token).getJSONArray("enabled_types"); return buildSet { for (i in 0 until arr.length()) add(arr.getString(i)) } }
    private fun token(value: JSONObject) = TokenWire(value.getString("access_token"), value.getString("refresh_token"), value.getString("access_expires_at"))
    private fun JSONArray.toChildren() = buildList { for (i in 0 until length()) { val value = getJSONObject(i); add(ChildWire(value.getString("id"), value.getString("display_name"), value.getString("state"))) } }
}
class ApiException(val httpCode: Int, body: String) : Exception("Server request failed ($httpCode): ${body.take(120)}")
