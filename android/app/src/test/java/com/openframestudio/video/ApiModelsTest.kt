package com.openframestudio.video

import com.google.gson.Gson
import com.openframestudio.video.data.AgentChatRequest
import com.openframestudio.video.data.ChatMessage
import com.openframestudio.video.data.GenerateRequest
import com.openframestudio.video.data.InterpolationEngine
import com.openframestudio.video.data.ProviderConfigUpdate
import com.openframestudio.video.data.StudioPresets
import com.openframestudio.video.data.ServerSettings
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ApiModelsTest {
    @Test
    fun defaultModels_includeAllFourAndExcludeLtx() {
        val ids = StudioPresets.defaultModels.map { it.id }
        assertEquals(listOf("seedance26", "happywan_prime", "kling_4_5", "pixverse_v7"), ids)
        assertTrue(StudioPresets.defaultModels.none { it.id.contains("ltx", ignoreCase = true) })
    }

    @Test
    fun estimateSegmentCount_matchesBackendChunking() {
        assertEquals(4, StudioPresets.estimateSegmentCount(120, 30))
        assertEquals(3, StudioPresets.estimateSegmentCount(120, 45))
        assertEquals(2, StudioPresets.estimateSegmentCount(120, 60))
        assertEquals(1, StudioPresets.estimateSegmentCount(4, 30))
    }

    @Test
    fun defaultServerUrl_isOnlyPrepopulatedInEmulator() {
        assertEquals("http://10.0.2.2:8000", ServerSettings.defaultUrl(true))
        assertEquals("", ServerSettings.defaultUrl(false))
    }

    @Test
    fun normalizeServerUrl_addsHttpAndStripsSlash() {
        assertEquals("http://192.168.1.40:8000", StudioPresets.normalizeServerUrl("192.168.1.40:8000/"))
        assertEquals("https://gpu.example.ts.net", StudioPresets.normalizeServerUrl("https://gpu.example.ts.net/"))
        assertEquals("", StudioPresets.normalizeServerUrl("   "))
    }

    @Test
    fun generateRequest_serializesProviderAndNamedKeyOverride() {
        val json = Gson().toJson(
            GenerateRequest(
                provider = "pixverse_v7",
                apiKeyEnvOverride = "MY_PV_KEY",
                prompt = "[0.0s] Test shot",
                durationSeconds = 120,
                chunkSeconds = 60,
                targetFps = 144,
                interpolation = InterpolationEngine.RIFE.wireValue,
            ),
        )
        assertTrue(json.contains("\"provider\":\"pixverse_v7\""))
        assertTrue(json.contains("\"api_key_env_override\":\"MY_PV_KEY\""))
        assertTrue(json.contains("\"duration_seconds\":120"))
        assertTrue(json.contains("\"chunk_seconds\":60"))
        assertTrue(json.contains("\"target_fps\":144"))
        assertTrue(json.contains("\"interpolation\":\"rife\""))
    }

    @Test
    fun providerConfigAndAgentChat_serializeExpectedSnakeCaseKeys() {
        val updateJson = Gson().toJson(
            ProviderConfigUpdate(target = "kling_4_5", apiKeyEnv = "MY_KLING_KEY"),
        )
        assertTrue(updateJson.contains("\"target\":\"kling_4_5\""))
        assertTrue(updateJson.contains("\"api_key_env\":\"MY_KLING_KEY\""))

        val chatJson = Gson().toJson(
            AgentChatRequest(
                messages = listOf(ChatMessage(role = "user", content = "Plan a 60s video")),
                preferredProvider = "happywan_prime",
                defaultDurationSeconds = 60,
                defaultTargetFps = 144,
            ),
        )
        assertTrue(chatJson.contains("\"preferred_provider\":\"happywan_prime\""))
        assertTrue(chatJson.contains("\"default_duration_seconds\":60"))
        assertTrue(chatJson.contains("\"default_target_fps\":144"))
    }

    @Test
    fun formatDuration_formatsMinutesAndSeconds() {
        assertEquals("45s", StudioPresets.formatDuration(45.0))
        assertEquals("2m 0s", StudioPresets.formatDuration(120.0))
    }
}
