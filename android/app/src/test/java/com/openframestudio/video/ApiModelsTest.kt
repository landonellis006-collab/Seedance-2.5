package com.openframestudio.video

import com.google.gson.Gson
import com.openframestudio.video.data.GenerateRequest
import com.openframestudio.video.data.InterpolationEngine
import com.openframestudio.video.data.StudioPresets
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ApiModelsTest {
    @Test
    fun alignMultipleOf32_roundsAndClamps() {
        assertEquals(960, StudioPresets.alignMultipleOf32(960))
        assertEquals(544, StudioPresets.alignMultipleOf32(540))
        assertEquals(256, StudioPresets.alignMultipleOf32(100))
        assertEquals(2048, StudioPresets.alignMultipleOf32(5000))
    }

    @Test
    fun estimateSegmentCount_matchesBackendChunking() {
        assertEquals(1, StudioPresets.estimateSegmentCount(4, 10))
        assertEquals(1, StudioPresets.estimateSegmentCount(10, 10))
        assertEquals(2, StudioPresets.estimateSegmentCount(12, 10))
        assertEquals(12, StudioPresets.estimateSegmentCount(120, 10))
    }

    @Test
    fun normalizeServerUrl_addsHttpAndStripsSlash() {
        assertEquals("http://192.168.1.40:8000", StudioPresets.normalizeServerUrl("192.168.1.40:8000/"))
        assertEquals("https://gpu.example.ts.net", StudioPresets.normalizeServerUrl("https://gpu.example.ts.net/"))
        assertEquals("", StudioPresets.normalizeServerUrl("   "))
    }

    @Test
    fun generateRequest_serializesSnakeCaseFieldsForFastApi() {
        val json = Gson().toJson(
            GenerateRequest(
                prompt = "Test shot",
                durationSeconds = 120,
                chunkSeconds = 10,
                targetFps = 144,
                interpolation = InterpolationEngine.RIFE.wireValue,
                twoStageUpscale = true,
            ),
        )
        assertTrue(json.contains("\"duration_seconds\":120"))
        assertTrue(json.contains("\"chunk_seconds\":10"))
        assertTrue(json.contains("\"target_fps\":144"))
        assertTrue(json.contains("\"interpolation\":\"rife\""))
        assertTrue(json.contains("\"two_stage_upscale\":true"))
    }

    @Test
    fun formatDuration_formatsMinutesAndSeconds() {
        assertEquals("45s", StudioPresets.formatDuration(45.0))
        assertEquals("2m 0s", StudioPresets.formatDuration(120.0))
    }
}
