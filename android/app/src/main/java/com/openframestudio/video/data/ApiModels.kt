package com.openframestudio.video.data

import com.google.gson.annotations.SerializedName
import kotlin.math.ceil
import kotlin.math.roundToInt

enum class InterpolationEngine(val wireValue: String, val label: String) {
    @SerializedName("none")
    NONE("none", "None (native fps)"),

    @SerializedName("ffmpeg")
    FFMPEG("ffmpeg", "FFmpeg Optical Flow"),

    @SerializedName("rife")
    RIFE("rife", "RIFE Vulkan Neural"),
}

data class ResolutionPreset(
    val id: String,
    val label: String,
    val width: Int,
    val height: Int,
    val aspect: String,
)

data class ModelCatalogItem(
    val id: String,
    val displayName: String,
    val shortName: String,
    val defaultKeyEnv: String,
    val maxChunkSeconds: Int,
    val hint: String,
)

object StudioPresets {
    const val DEFAULT_NEGATIVE_PROMPT =
        "blurry, distorted, low quality, flickering, watermark, text overlay, " +
            "deformed anatomy, compression artifacts"

    val defaultModels = listOf(
        ModelCatalogItem(
            id = "seedance26",
            displayName = "Seedance 2.6",
            shortName = "Seedance 2.6",
            defaultKeyEnv = "ARK_API_KEY",
            maxChunkSeconds = 30,
            hint = "BytePlus ModelArk / Ark-compatible • 4–30s/seg • 720p / 1080p / 4K",
        ),
        ModelCatalogItem(
            id = "happywan_prime",
            displayName = "HappyWan Prime",
            shortName = "HappyWan Prime",
            defaultKeyEnv = "DASHSCOPE_API_KEY",
            maxChunkSeconds = 45,
            hint = "Alibaba Model Studio / QwenCloud • 2–45s/seg • 480p–1080p",
        ),
        ModelCatalogItem(
            id = "kling_4_5",
            displayName = "Kling 4.5",
            shortName = "Kling 4.5",
            defaultKeyEnv = "KLING_API_KEY",
            maxChunkSeconds = 45,
            hint = "Kling 4.5 Preview • 3–45s/seg • 480p / 1080p",
        ),
        ModelCatalogItem(
            id = "pixverse_v7",
            displayName = "PixVerse V7",
            shortName = "PixVerse V7",
            defaultKeyEnv = "PIXVERSE_API_KEY",
            maxChunkSeconds = 60,
            hint = "PixVerse V7 • 3–60s/seg • 480p–2K + [0.0s] timestamps",
        ),
    )

    val resolutions = listOf(
        ResolutionPreset("landscape_480", "854×480 (Draft 16:9)", 854, 480, "16:9"),
        ResolutionPreset("landscape_720", "1280×720 (HD 16:9)", 1280, 720, "16:9"),
        ResolutionPreset("landscape_1080", "1920×1080 (FHD 16:9)", 1920, 1080, "16:9"),
        ResolutionPreset("landscape_2k", "2560×1440 (2K PixVerse)", 2560, 1440, "16:9"),
        ResolutionPreset("landscape_4k", "3840×2160 (4K Seedance 2.6)", 3840, 2160, "16:9"),
        ResolutionPreset("portrait_720", "720×1280 (Vertical 9:16)", 720, 1280, "9:16"),
        ResolutionPreset("portrait_1080", "1080×1920 (FHD 9:16)", 1080, 1920, "9:16"),
        ResolutionPreset("square_720", "720×720 (Square 1:1)", 720, 720, "1:1"),
    )

    val nativeFpsOptions = listOf(24, 25)
    val targetFpsOptions = listOf(24, 48, 60, 120, 144)

    fun modelDisplayName(providerId: String): String =
        defaultModels.firstOrNull { it.id == providerId }?.displayName
            ?: if (providerId == "demo") "Synthetic Demo" else providerId

    fun estimateSegmentCount(durationSeconds: Int, chunkSeconds: Int): Int {
        val cap = chunkSeconds.coerceAtLeast(4)
        return ceil(durationSeconds.toDouble() / cap.toDouble()).toInt().coerceAtLeast(1)
    }

    fun formatDuration(seconds: Double): String {
        val total = seconds.roundToInt().coerceAtLeast(0)
        val mins = total / 60
        val secs = total % 60
        return if (mins > 0) "${mins}m ${secs}s" else "${secs}s"
    }

    fun formatBytes(bytes: Long?): String {
        if (bytes == null || bytes <= 0L) return ""
        val mb = bytes.toDouble() / (1024.0 * 1024.0)
        return if (mb >= 1.0) "%.1f MB".format(mb) else "${bytes / 1024} KB"
    }

    fun normalizeServerUrl(raw: String): String {
        val trimmed = raw.trim().trimEnd('/')
        if (trimmed.isEmpty()) return ""
        return if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
            trimmed
        } else {
            "http://$trimmed"
        }
    }
}

data class GenerateRequest(
    @SerializedName("provider") val provider: String? = "seedance26",
    @SerializedName("api_key_env_override") val apiKeyEnvOverride: String? = null,
    @SerializedName("prompt") val prompt: String,
    @SerializedName("negative_prompt") val negativePrompt: String = StudioPresets.DEFAULT_NEGATIVE_PROMPT,
    @SerializedName("segment_prompts") val segmentPrompts: List<String> = emptyList(),
    @SerializedName("duration_seconds") val durationSeconds: Int = 10,
    @SerializedName("chunk_seconds") val chunkSeconds: Int = 30,
    @SerializedName("width") val width: Int = 1280,
    @SerializedName("height") val height: Int = 720,
    @SerializedName("native_fps") val nativeFps: Int = 24,
    @SerializedName("target_fps") val targetFps: Int = 60,
    @SerializedName("interpolation") val interpolation: String = InterpolationEngine.FFMPEG.wireValue,
    @SerializedName("generate_audio") val generateAudio: Boolean = true,
    @SerializedName("seed") val seed: Int? = null,
    @SerializedName("start_image_id") val startImageId: String? = null,
)

data class SegmentPlan(
    @SerializedName("index") val index: Int = 0,
    @SerializedName("prompt") val prompt: String = "",
    @SerializedName("target_seconds") val targetSeconds: Double = 0.0,
    @SerializedName("num_frames") val numFrames: Int = 0,
    @SerializedName("actual_seconds") val actualSeconds: Double = 0.0,
    @SerializedName("seed") val seed: Int = 0,
    @SerializedName("uses_previous_last_frame") val usesPreviousLastFrame: Boolean = false,
    @SerializedName("uses_uploaded_start_image") val usesUploadedStartImage: Boolean = false,
)

data class GenerationPlan(
    @SerializedName("provider") val provider: String = "seedance26",
    @SerializedName("provider_display_name") val providerDisplayName: String = "Seedance 2.6",
    @SerializedName("model_id") val modelId: String = "",
    @SerializedName("api_key_env") val apiKeyEnv: String = "",
    @SerializedName("api_key_configured") val apiKeyConfigured: Boolean = false,
    @SerializedName("resolution_tier") val resolutionTier: String = "720p",
    @SerializedName("aspect_ratio") val aspectRatio: String = "16:9",
    @SerializedName("output_width") val outputWidth: Int = 0,
    @SerializedName("output_height") val outputHeight: Int = 0,
    @SerializedName("requested_duration_seconds") val requestedDurationSeconds: Int = 0,
    @SerializedName("actual_native_duration_seconds") val actualNativeDurationSeconds: Double = 0.0,
    @SerializedName("native_fps") val nativeFps: Int = 24,
    @SerializedName("target_fps") val targetFps: Int = 24,
    @SerializedName("interpolation") val interpolation: String = "none",
    @SerializedName("interpolation_factor") val interpolationFactor: Double = 1.0,
    @SerializedName("total_native_frames") val totalNativeFrames: Int = 0,
    @SerializedName("estimated_output_frames") val estimatedOutputFrames: Int = 0,
    @SerializedName("segments") val segments: List<SegmentPlan> = emptyList(),
    @SerializedName("warnings") val warnings: List<String> = emptyList(),
)

data class JobRecord(
    @SerializedName("id") val id: String = "",
    @SerializedName("status") val status: String = "queued",
    @SerializedName("provider") val provider: String = "seedance26",
    @SerializedName("provider_display_name") val providerDisplayName: String = "Seedance 2.6",
    @SerializedName("model_id") val modelId: String = "",
    @SerializedName("prompt") val prompt: String = "",
    @SerializedName("progress") val progress: Float = 0f,
    @SerializedName("stage_message") val stageMessage: String = "",
    @SerializedName("current_segment") val currentSegment: Int = 0,
    @SerializedName("total_segments") val totalSegments: Int = 1,
    @SerializedName("output_width") val outputWidth: Int = 0,
    @SerializedName("output_height") val outputHeight: Int = 0,
    @SerializedName("native_fps") val nativeFps: Int = 24,
    @SerializedName("target_fps") val targetFps: Int = 24,
    @SerializedName("interpolation") val interpolation: String = "none",
    @SerializedName("duration_seconds") val durationSeconds: Double = 0.0,
    @SerializedName("created_at") val createdAt: String = "",
    @SerializedName("updated_at") val updatedAt: String = "",
    @SerializedName("started_at") val startedAt: String? = null,
    @SerializedName("finished_at") val finishedAt: String? = null,
    @SerializedName("error") val error: String? = null,
    @SerializedName("output_file") val outputFile: String? = null,
    @SerializedName("output_size_bytes") val outputSizeBytes: Long? = null,
    @SerializedName("has_video") val hasVideo: Boolean = false,
    @SerializedName("is_synthetic_demo") val isSyntheticDemo: Boolean = false,
    @SerializedName("plan") val plan: GenerationPlan? = null,
) {
    val isActive: Boolean
        get() = status in setOf("queued", "loading_model", "generating", "interpolating", "stitching")
}

data class UploadImageResponse(
    @SerializedName("image_id") val imageId: String = "",
    @SerializedName("filename") val filename: String = "",
    @SerializedName("size_bytes") val sizeBytes: Long = 0L,
    @SerializedName("content_type") val contentType: String = "",
)

data class ProviderInfo(
    @SerializedName("id") val id: String = "",
    @SerializedName("display_name") val displayName: String = "",
    @SerializedName("vendor") val vendor: String = "",
    @SerializedName("base_url") val baseUrl: String = "",
    @SerializedName("model_id") val modelId: String = "",
    @SerializedName("api_key_env") val apiKeyEnv: String = "",
    @SerializedName("api_key_configured") val apiKeyConfigured: Boolean = false,
    @SerializedName("min_chunk_seconds") val minChunkSeconds: Int = 4,
    @SerializedName("max_chunk_seconds") val maxChunkSeconds: Int = 30,
    @SerializedName("resolutions") val resolutions: List<String> = emptyList(),
    @SerializedName("supports_last_frame_chain") val supportsLastFrameChain: Boolean = true,
    @SerializedName("is_demo") val isDemo: Boolean = false,
)

data class ProviderConfigUpdate(
    @SerializedName("target") val target: String,
    @SerializedName("api_key_env") val apiKeyEnv: String,
    @SerializedName("base_url") val baseUrl: String? = null,
    @SerializedName("model_id") val modelId: String? = null,
)

data class CapabilitiesResponse(
    @SerializedName("status") val status: String = "ok",
    @SerializedName("app") val app: String = "",
    @SerializedName("default_provider") val defaultProvider: String = "seedance26",
    @SerializedName("auth_required") val authRequired: Boolean = false,
    @SerializedName("providers") val providers: List<ProviderInfo> = emptyList(),
    @SerializedName("chatbot_base_url") val chatbotBaseUrl: String = "",
    @SerializedName("chatbot_model") val chatbotModel: String = "",
    @SerializedName("chatbot_api_key_env") val chatbotApiKeyEnv: String = "OPENAI_API_KEY",
    @SerializedName("chatbot_api_key_configured") val chatbotApiKeyConfigured: Boolean = false,
    @SerializedName("ffmpeg_available") val ffmpegAvailable: Boolean = false,
    @SerializedName("ffprobe_available") val ffprobeAvailable: Boolean = false,
    @SerializedName("rife_available") val rifeAvailable: Boolean = false,
    @SerializedName("native_fps_options") val nativeFpsOptions: List<Int> = listOf(24, 25),
    @SerializedName("target_fps_options") val targetFpsOptions: List<Int> = listOf(24, 48, 60, 120, 144),
    @SerializedName("min_duration_seconds") val minDurationSeconds: Int = 4,
    @SerializedName("max_duration_seconds") val maxDurationSeconds: Int = 120,
    @SerializedName("notes") val notes: List<String> = emptyList(),
)

data class ChatMessage(
    @SerializedName("role") val role: String,
    @SerializedName("content") val content: String,
)

data class AgentChatRequest(
    @SerializedName("messages") val messages: List<ChatMessage>,
    @SerializedName("preferred_provider") val preferredProvider: String? = null,
    @SerializedName("default_duration_seconds") val defaultDurationSeconds: Int = 60,
    @SerializedName("default_target_fps") val defaultTargetFps: Int = 60,
    @SerializedName("default_interpolation") val defaultInterpolation: String = InterpolationEngine.FFMPEG.wireValue,
)

data class AgentStoryboardPlan(
    @SerializedName("title") val title: String = "",
    @SerializedName("provider") val provider: String = "seedance26",
    @SerializedName("provider_display_name") val providerDisplayName: String = "Seedance 2.6",
    @SerializedName("api_key_env") val apiKeyEnv: String = "",
    @SerializedName("api_key_configured") val apiKeyConfigured: Boolean = false,
    @SerializedName("duration_seconds") val durationSeconds: Int = 60,
    @SerializedName("chunk_seconds") val chunkSeconds: Int = 30,
    @SerializedName("width") val width: Int = 1280,
    @SerializedName("height") val height: Int = 720,
    @SerializedName("resolution_label") val resolutionLabel: String = "720p",
    @SerializedName("aspect_ratio") val aspectRatio: String = "16:9",
    @SerializedName("native_fps") val nativeFps: Int = 24,
    @SerializedName("target_fps") val targetFps: Int = 60,
    @SerializedName("interpolation") val interpolation: String = "ffmpeg",
    @SerializedName("generate_audio") val generateAudio: Boolean = true,
    @SerializedName("global_prompt") val globalPrompt: String = "",
    @SerializedName("segment_prompts") val segmentPrompts: List<String> = emptyList(),
)

data class AgentChatResponse(
    @SerializedName("mode") val mode: String = "local_planner",
    @SerializedName("reply") val reply: String = "",
    @SerializedName("model_used") val modelUsed: String = "",
    @SerializedName("plan") val plan: AgentStoryboardPlan? = null,
)
