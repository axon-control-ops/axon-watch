package za.org.edudashpro.familysafety.api

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

class CredentialStore(context: Context) {
    private val masterKey = MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
    private val prefs = EncryptedSharedPreferences.create(
        context, "family-safety.credentials", masterKey,
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
    )
    fun save(tokens: TokenWire) = prefs.edit().putString("access", tokens.accessToken).putString("refresh", tokens.refreshToken).apply()
    fun accessToken(): String? = prefs.getString("access", null)
    fun clear() = prefs.edit().clear().apply()
}
