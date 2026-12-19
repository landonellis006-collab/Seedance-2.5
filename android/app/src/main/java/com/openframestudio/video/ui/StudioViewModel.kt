package com.openframestudio.video.ui

import android.app.Application
import android.content.Intent
import android.net.Uri
import androidx.core.content.FileProvider
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.openframestudio.video.OpenFrameApp
import com.openframestudio.video.data.CapabilitiesResponse
import com.openframestudio.video.data.GenerateRequest
import com.openframestudio.video.data.GenerationPlan
import com.openframestudio.video.data.InterpolationEngine
import com.openframestudio.video.data.JobRecord
import com.openframestudio.video.data.ResolutionPreset
import com.openframestudio.video.data.ServerSettings
import com.openframestudio.video.data.StudioPresets
import com.openframestudio.video.data.VideoSaver
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.io.File

data class StudioUiState(
    val serverUrlInput: String = ServerSettings.DEFAULT_SERVER_URL,
    val bearerTokenInput: String = "",
    val activeSettings: ServerSettings = ServerSettings(),
    val capabilities: CapabilitiesResponse? = null,
    val connectionChecking: Boolean = false,
    val connectionError: String? = null,

    val prompt: String = "",
    val negativePrompt: String = StudioPresets.DEFAULT_NEGATIVE_PROMPT,
    val segmentPromptsText: String = "",
    val durationSeconds: Int = 8,
    val chunkSeconds: Int = 10,
    val selectedResolution: ResolutionPreset = StudioPresets.resolutions.first(),
    val nativeFps: Int = 24,
    val targetFps: Int = 60,
    val interpolation: InterpolationEngine = InterpolationEngine.FFMPEG,
    val twoStageUpscale: Boolean = false,
    val generateAudio: Boolean = true,
    val seedInput: String = "",
    val startImageId: String? = null,
    val startImageName: String? = null,
    val uploadingImage: Boolean = false,

    val previewPlan: GenerationPlan? = null,
    val planning: Boolean = false,
    val submitting: Boolean = false,

    val jobs: List<JobRecord> = emptyList(),
    val jobsRefreshing: Boolean = false,
    val busyJobIds: Set<String> = emptySet(),
    val playingJobId: String? = null,
)

class StudioViewModel(application: Application) : AndroidViewModel(application) {
    private val app = application as OpenFrameApp
    private val settingsStore = app.settingsStore
    private val client = app.backendClient

    private val _uiState = MutableStateFlow(StudioUiState())
    val uiState: StateFlow<StudioUiState> = _uiState.asStateFlow()

    private val _messages = MutableSharedFlow<String>(extraBufferCapacity = 4)
    val messages: SharedFlow<String> = _messages.asSharedFlow()

    private var pollingJob: Job? = null

    init {
        viewModelScope.launch {
            var initialized = false
            settingsStore.settingsFlow.collect { saved ->
                if (!initialized) {
                    initialized = true
                    _uiState.update {
                        it.copy(
                            activeSettings = saved,
                            serverUrlInput = saved.serverUrl,
                            bearerTokenInput = saved.bearerToken,
                        )
                    }
                    testConnection(silent = true)
                    refreshJobs(silent = true)
                } else {
                    _uiState.update { it.copy(activeSettings = saved) }
                }
            }
        }
        startPollingLoop()
    }

    private fun startPollingLoop() {
        pollingJob?.cancel()
        pollingJob = viewModelScope.launch {
            while (isActive) {
                delay(2500L)
                val current = _uiState.value
                if (current.jobs.any { it.isActive }) {
                    refreshJobs(silent = true)
                }
            }
        }
    }

    private fun toast(message: String) {
        _messages.tryEmit(message)
    }

    fun updateServerUrlInput(value: String) {
        _uiState.update { it.copy(serverUrlInput = value) }
    }

    fun updateBearerTokenInput(value: String) {
        _uiState.update { it.copy(bearerTokenInput = value) }
    }

    fun saveAndTestServer() {
        val url = StudioPresets.normalizeServerUrl(_uiState.value.serverUrlInput)
        val token = _uiState.value.bearerTokenInput.trim()
        if (url.isEmpty()) {
            _uiState.update { it.copy(connectionError = "Enter your self-hosted backend URL.") }
            return
        }
        viewModelScope.launch {
            settingsStore.save(url, token)
            _uiState.update {
                it.copy(
                    serverUrlInput = url,
                    bearerTokenInput = token,
                    activeSettings = ServerSettings(url, token),
                )
            }
            testConnection(silent = false)
            refreshJobs(silent = true)
        }
    }

    fun testConnection(silent: Boolean = false) {
        val settings = _uiState.value.activeSettings
        viewModelScope.launch {
            _uiState.update { it.copy(connectionChecking = true, connectionError = null) }
            try {
                val caps = client.health(settings.serverUrl, settings.bearerToken)
                _uiState.update { current ->
                    val adjustedInterp = if (!caps.rifeAvailable && current.interpolation == InterpolationEngine.RIFE) {
                        InterpolationEngine.FFMPEG
                    } else {
                        current.interpolation
                    }
                    current.copy(
                        capabilities = caps,
                        connectionChecking = false,
                        connectionError = null,
                        interpolation = adjustedInterp,
                    )
                }
                if (!silent) {
                    val modeText = when {
                        caps.isDemoMode -> "DEMO mode"
                        caps.engineMode == "seedance25" -> "Seedance 2.5 (${caps.seedanceApiKeyEnv ?: "ARK_API_KEY"})"
                        else -> "LTX-2.5 engine"
                    }
                    toast("Connected to $modeText")
                }
            } catch (err: Exception) {
                _uiState.update {
                    it.copy(
                        capabilities = null,
                        connectionChecking = false,
                        connectionError = err.message ?: "Could not reach backend.",
                    )
                }
                if (!silent) toast("Connection failed: ${err.message}")
            }
        }
    }

    fun updatePrompt(value: String) = _uiState.update { it.copy(prompt = value, previewPlan = null) }
    fun updateNegativePrompt(value: String) = _uiState.update { it.copy(negativePrompt = value) }
    fun updateSegmentPromptsText(value: String) = _uiState.update { it.copy(segmentPromptsText = value, previewPlan = null) }
    fun updateDuration(seconds: Int) = _uiState.update { it.copy(durationSeconds = seconds.coerceIn(4, 120), previewPlan = null) }
    fun updateChunkSeconds(seconds: Int) {
        val cap = _uiState.value.capabilities?.maxChunkSeconds ?: 30
        _uiState.update { it.copy(chunkSeconds = seconds.coerceIn(4, cap), previewPlan = null) }
    }
    fun selectResolution(preset: ResolutionPreset) = _uiState.update { it.copy(selectedResolution = preset, previewPlan = null) }
    fun selectNativeFps(fps: Int) = _uiState.update { it.copy(nativeFps = fps, previewPlan = null) }
    fun selectTargetFps(fps: Int) = _uiState.update { it.copy(targetFps = fps, previewPlan = null) }
    fun selectInterpolation(engine: InterpolationEngine) = _uiState.update { it.copy(interpolation = engine, previewPlan = null) }
    fun toggleTwoStageUpscale(enabled: Boolean) = _uiState.update { it.copy(twoStageUpscale = enabled, previewPlan = null) }
    fun toggleGenerateAudio(enabled: Boolean) = _uiState.update { it.copy(generateAudio = enabled) }
    fun updateSeed(value: String) = _uiState.update { it.copy(seedInput = value.filter { ch -> ch.isDigit() }) }

    fun clearStartImage() {
        _uiState.update { it.copy(startImageId = null, startImageName = null, previewPlan = null) }
    }

    fun uploadStartImage(uri: Uri) {
        val state = _uiState.value
        val resolver = app.contentResolver
        viewModelScope.launch {
            _uiState.update { it.copy(uploadingImage = true) }
            try {
                val contentType = resolver.getType(uri) ?: "image/png"
                val bytes = resolver.openInputStream(uri)?.use { it.readBytes() }
                    ?: error("Could not read selected image.")
                val ext = when (contentType.lowercase()) {
                    "image/jpeg" -> "jpg"
                    "image/webp" -> "webp"
                    else -> "png"
                }
                val uploaded = client.uploadImage(
                    serverUrl = state.activeSettings.serverUrl,
                    token = state.activeSettings.bearerToken,
                    filename = "start_frame.$ext",
                    contentType = contentType,
                    bytes = bytes,
                )
                _uiState.update {
                    it.copy(
                        startImageId = uploaded.imageId,
                        startImageName = uploaded.filename,
                        uploadingImage = false,
                        previewPlan = null,
                    )
                }
                toast("Start image uploaded")
            } catch (err: Exception) {
                _uiState.update { it.copy(uploadingImage = false) }
                toast("Image upload failed: ${err.message}")
            }
        }
    }

    private fun buildRequest(state: StudioUiState): GenerateRequest? {
        val cleanedPrompt = state.prompt.trim()
        if (cleanedPrompt.length < 3) return null
        val segments = state.segmentPromptsText
            .lines()
            .map { it.trim() }
            .filter { it.isNotEmpty() }
        val parsedSeed = state.seedInput.toIntOrNull()
        return GenerateRequest(
            prompt = cleanedPrompt,
            negativePrompt = state.negativePrompt.trim().ifEmpty { StudioPresets.DEFAULT_NEGATIVE_PROMPT },
            segmentPrompts = segments,
            durationSeconds = state.durationSeconds,
            chunkSeconds = state.chunkSeconds,
            width = state.selectedResolution.width,
            height = state.selectedResolution.height,
            nativeFps = state.nativeFps,
            targetFps = state.targetFps,
            interpolation = state.interpolation.wireValue,
            twoStageUpscale = state.twoStageUpscale,
            generateAudio = state.generateAudio,
            seed = parsedSeed,
            startImageId = state.startImageId,
        )
    }

    fun requestPlanPreview() {
        val state = _uiState.value
        val req = buildRequest(state)
        if (req == null) {
            toast("Enter a prompt (at least 3 characters) first.")
            return
        }
        viewModelScope.launch {
            _uiState.update { it.copy(planning = true) }
            try {
                val plan = client.plan(state.activeSettings.serverUrl, state.activeSettings.bearerToken, req)
                _uiState.update { it.copy(previewPlan = plan, planning = false) }
            } catch (err: Exception) {
                _uiState.update { it.copy(planning = false) }
                toast("Plan preview failed: ${err.message}")
            }
        }
    }

    fun submitJob(onSubmitted: () -> Unit) {
        val state = _uiState.value
        val req = buildRequest(state)
        if (req == null) {
            toast("Enter a descriptive prompt (at least 3 characters).")
            return
        }
        viewModelScope.launch {
            _uiState.update { it.copy(submitting = true) }
            try {
                val created = client.submitJob(
                    state.activeSettings.serverUrl,
                    state.activeSettings.bearerToken,
                    req,
                )
                _uiState.update {
                    it.copy(
                        submitting = false,
                        jobs = listOf(created) + it.jobs.filterNot { existing -> existing.id == created.id },
                        previewPlan = created.plan,
                    )
                }
                toast("Job queued (${created.totalSegments} segment(s), ${created.targetFps} fps)")
                onSubmitted()
            } catch (err: Exception) {
                _uiState.update { it.copy(submitting = false) }
                toast("Submit failed: ${err.message}")
            }
        }
    }

    fun refreshJobs(silent: Boolean = false) {
        val settings = _uiState.value.activeSettings
        viewModelScope.launch {
            if (!silent) _uiState.update { it.copy(jobsRefreshing = true) }
            try {
                val list = client.listJobs(settings.serverUrl, settings.bearerToken)
                _uiState.update { it.copy(jobs = list, jobsRefreshing = false) }
            } catch (err: Exception) {
                _uiState.update { it.copy(jobsRefreshing = false) }
                if (!silent) toast("Could not load queue: ${err.message}")
            }
        }
    }

    fun cancelJob(jobId: String) {
        val settings = _uiState.value.activeSettings
        viewModelScope.launch {
            _uiState.update { it.copy(busyJobIds = it.busyJobIds + jobId) }
            try {
                val updated = client.cancelJob(settings.serverUrl, settings.bearerToken, jobId)
                _uiState.update {
                    it.copy(
                        jobs = it.jobs.map { j -> if (j.id == jobId) updated else j },
                        busyJobIds = it.busyJobIds - jobId,
                    )
                }
                toast("Cancel requested")
            } catch (err: Exception) {
                _uiState.update { it.copy(busyJobIds = it.busyJobIds - jobId) }
                toast("Cancel failed: ${err.message}")
            }
        }
    }

    fun deleteJob(jobId: String) {
        val settings = _uiState.value.activeSettings
        viewModelScope.launch {
            _uiState.update { it.copy(busyJobIds = it.busyJobIds + jobId) }
            try {
                client.deleteJob(settings.serverUrl, settings.bearerToken, jobId)
                _uiState.update {
                    it.copy(
                        jobs = it.jobs.filterNot { j -> j.id == jobId },
                        busyJobIds = it.busyJobIds - jobId,
                        playingJobId = if (it.playingJobId == jobId) null else it.playingJobId,
                    )
                }
                File(app.cacheDir, "videos/openframe_$jobId.mp4").delete()
                toast("Job deleted")
            } catch (err: Exception) {
                _uiState.update { it.copy(busyJobIds = it.busyJobIds - jobId) }
                toast("Delete failed: ${err.message}")
            }
        }
    }

    fun togglePlayer(jobId: String) {
        _uiState.update {
            it.copy(playingJobId = if (it.playingJobId == jobId) null else jobId)
        }
    }

    fun videoStreamUrl(jobId: String): String {
        return client.videoUrl(_uiState.value.activeSettings.serverUrl, jobId)
    }

    fun saveVideoToGallery(job: JobRecord) {
        val settings = _uiState.value.activeSettings
        viewModelScope.launch {
            _uiState.update { it.copy(busyJobIds = it.busyJobIds + job.id) }
            try {
                val cached = File(app.cacheDir, "videos/openframe_${job.id}.mp4")
                if (!cached.exists() || cached.length() == 0L) {
                    client.downloadVideoToFile(settings.serverUrl, settings.bearerToken, job.id, cached)
                }
                val result = VideoSaver.saveToMovies(
                    context = app,
                    sourceFile = cached,
                    displayName = "openframe_${job.id}_${job.targetFps}fps.mp4",
                )
                toast(result)
            } catch (err: Exception) {
                toast("Save failed: ${err.message}")
            } finally {
                _uiState.update { it.copy(busyJobIds = it.busyJobIds - job.id) }
            }
        }
    }

    fun shareVideo(job: JobRecord) {
        val settings = _uiState.value.activeSettings
        viewModelScope.launch {
            _uiState.update { it.copy(busyJobIds = it.busyJobIds + job.id) }
            try {
                val cached = File(app.cacheDir, "videos/openframe_${job.id}.mp4")
                if (!cached.exists() || cached.length() == 0L) {
                    client.downloadVideoToFile(settings.serverUrl, settings.bearerToken, job.id, cached)
                }
                val uri = FileProvider.getUriForFile(
                    app,
                    "${app.packageName}.fileprovider",
                    cached,
                )
                val shareIntent = Intent(Intent.ACTION_SEND).apply {
                    type = "video/mp4"
                    putExtra(Intent.EXTRA_STREAM, uri)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                val chooser = Intent.createChooser(shareIntent, "Share generated video").apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                app.startActivity(chooser)
            } catch (err: Exception) {
                toast("Share failed: ${err.message}")
            } finally {
                _uiState.update { it.copy(busyJobIds = it.busyJobIds - job.id) }
            }
        }
    }

    override fun onCleared() {
        pollingJob?.cancel()
        super.onCleared()
    }
}
