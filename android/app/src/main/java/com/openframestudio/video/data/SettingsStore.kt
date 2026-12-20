package com.openframestudio.video.data

import android.content.Context
import android.os.Build
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

private val Context.openFramePrefs by preferencesDataStore(name = "openframe_settings")

data class ServerSettings(
    val serverUrl: String = DEFAULT_SERVER_URL,
    val bearerToken: String = "",
) {
    companion object {
        // The emulator can reach its host through this address. A real device cannot.
        const val DEFAULT_SERVER_URL = "http://10.0.2.2:8000"

        fun defaultUrl(isEmulator: Boolean): String = if (isEmulator) DEFAULT_SERVER_URL else ""

        fun isEmulator(): Boolean =
            Build.FINGERPRINT.startsWith("generic") || Build.FINGERPRINT.startsWith("unknown") ||
                Build.FINGERPRINT.contains("emulator", ignoreCase = true) ||
                Build.MODEL.contains("Emulator", ignoreCase = true) ||
                Build.MODEL.contains("sdk_gphone", ignoreCase = true)
    }
}

class SettingsStore(private val context: Context) {
    private val keyServerUrl = stringPreferencesKey("server_url")
    private val keyBearerToken = stringPreferencesKey("bearer_token")

    val settingsFlow: Flow<ServerSettings> = context.openFramePrefs.data.map { prefs ->
        ServerSettings(
            serverUrl = prefs[keyServerUrl] ?: ServerSettings.defaultUrl(ServerSettings.isEmulator()),
            bearerToken = prefs[keyBearerToken] ?: "",
        )
    }

    suspend fun save(serverUrl: String, bearerToken: String) {
        val normalized = StudioPresets.normalizeServerUrl(serverUrl)
        context.openFramePrefs.edit { prefs ->
            prefs[keyServerUrl] = normalized
            prefs[keyBearerToken] = bearerToken.trim()
        }
    }
}
