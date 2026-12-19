package com.openframestudio.video.data

import android.content.Context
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
        // 10.0.2.2 reaches the host machine from the Android Emulator; LAN users enter their GPU PC IP.
        const val DEFAULT_SERVER_URL = "http://10.0.2.2:8000"
    }
}

class SettingsStore(private val context: Context) {
    private val keyServerUrl = stringPreferencesKey("server_url")
    private val keyBearerToken = stringPreferencesKey("bearer_token")

    val settingsFlow: Flow<ServerSettings> = context.openFramePrefs.data.map { prefs ->
        ServerSettings(
            serverUrl = prefs[keyServerUrl] ?: ServerSettings.DEFAULT_SERVER_URL,
            bearerToken = prefs[keyBearerToken] ?: "",
        )
    }

    suspend fun save(serverUrl: String, bearerToken: String) {
        val normalized = StudioPresets.normalizeServerUrl(serverUrl)
            .ifEmpty { ServerSettings.DEFAULT_SERVER_URL }
        context.openFramePrefs.edit { prefs ->
            prefs[keyServerUrl] = normalized
            prefs[keyBearerToken] = bearerToken.trim()
        }
    }
}
