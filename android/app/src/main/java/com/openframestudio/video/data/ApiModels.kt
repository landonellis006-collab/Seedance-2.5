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

object StudioPresets {
    const val DEFAULT_NEGATIVE_PROMPT =
        "blurry, distorted, low quality, flickering, watermark, text overlay, " +
            "static frame, deformed anatomy, compression artifacts"

    val resolutions = listOf(
        ResolutionPreset("landscape_544", "960×544 (Fast 16:9)", 960, 544, "16:9"),
        ResolutionPreset("landscape_720", "1280×704 (HD 16:9)", 1280, 704, "16:9"),
        ResolutionPreset("landscape_1080", "1920×1088 (FHD 16:9)", 1920, 1088, "16:9"),
        ResolutionPreset("portrait_544", "544×960 (Vertical 9:16)", 544, 960, "9:16"),
        ResolutionPreset("portrait_720", "704×1280 (Vertical HD)", 704, 1280, "9:16"),
        ResolutionPreset("square_640", "640×640 (Square 1:1)", 640, 640, "1:1"),
    )

    val nativeFpsOptions = listOf(24, 25)
    val targetFpsOptions = listOf(24, 48, 60, 120, 144)

    fun alignMultipleOf32(value: Int, min: Int = 256, max: Int = 2048): Int {
        val clamped = value.coerceIn(min, max)
        val rounded = (clamped / 32.0).roundToInt() * 32
        return rounded.coerceIn(min, max)
    }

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
    @SerializedName("prompt") val prompt: String,
    @SerializedName("negative_prompt") val negativePrompt: String = StudioPresets.DEFAULT_NEGATIVE_PROMPT,
    @SerializedName("segment_prompts") val segmentPrompts: List<String> = emptyList(),
    @SerializedName("duration_seconds") val durationSeconds: Int = 8,
    @SerializedName("chunk_seconds") val chunkSeconds: Int = 10,
    @SerializedName("width") val width: Int = 960,
    @SerializedName("height") val height: Int = 544,
    @SerializedName("native_fps") val nativeFps: Int = 24,
    @SerializedName("target_fps") val targetFps: Int = 60,
    @SerializedName("interpolation") val interpolation: String = InterpolationEngine.FFMPEG.wireValue,
    @SerializedName("two_stage_upscale") val twoStageUpscale: Boolean = false,
    @SerializedName("generate_audio") val generateAudio: Boolean = true,
    @SerializedName("seed") val seed: Int? = null,
    @SerializedName("num_inference_steps") val numInferenceSteps: Int = 30,
    @SerializedName("guidance_scale") val guidanceScale: Float = 3.0f,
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
    @SerializedName("engine_mode") val engineMode: String = "ltx25",
    @SerializedName("model_id") val modelId: String = "",
    @SerializedName("requested_width") val requestedWidth: Int = 0,
    @SerializedName("requested_height") val requestedHeight: Int = 0,
    @SerializedName("aligned_width") val alignedWidth: Int = 0,
    @SerializedName("aligned_height") val alignedHeight: Int = 0,
    @SerializedName("stage1_width") val stage1Width: Int = 0,
    @SerializedName("stage1_height") val stage1Height: Int = 0,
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
    @SerializedName("engine_mode") val engineMode: String = "ltx25",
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

data class CapabilitiesResponse(
    @SerializedName("status") val status: String = "ok",
    @SerializedName("app") val app: String = "",
    @SerializedName("engine_mode") val engineMode: String = "ltx25",
    @SerializedName("model_id") val modelId: String = "",
    @SerializedName("is_demo_mode") val isDemoMode: Boolean = false,
    @SerializedName("auth_required") val authRequired: Boolean = false,
    @SerializedName("cuda_available") val cudaAvailable: Boolean = false,
    @SerializedName("gpu_name") val gpuName: String? = null,
    @SerializedName("vram_gb") val vramGb: Double? = null,
    @SerializedName("diffusers_available") val diffusersAvailable: Boolean = false,
    @SerializedName("seedance_base_url") val seedanceBaseUrl: String? = null,
    @SerializedName("seedance_api_key_env") val seedanceApiKeyEnv: String? = null,
    @SerializedName("seedance_api_key_configured") val seedanceApiKeyConfigured: Boolean = false,
    @SerializedName("ffmpeg_available") val ffmpegAvailable: Boolean = false,
    @SerializedName("ffprobe_available") val ffprobeAvailable: Boolean = false,
    @SerializedName("rife_available") val rifeAvailable: Boolean = false,
    @SerializedName("native_fps_options") val nativeFpsOptions: List<Int> = listOf(24, 25),
    @SerializedName("target_fps_options") val targetFpsOptions: List<Int> = listOf(24, 48, 60, 120, 144),
    @SerializedName("min_duration_seconds") val minDurationSeconds: Int = 4,
    @SerializedName("max_duration_seconds") val maxDurationSeconds: Int = 120,
    @SerializedName("max_chunk_seconds") val maxChunkSeconds: Int = 20,
    @SerializedName("notes") val notes: List<String> = emptyList(),
)
