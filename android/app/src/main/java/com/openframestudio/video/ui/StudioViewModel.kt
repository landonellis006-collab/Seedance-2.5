package com.openframestudio.video.ui

import android.app.Application
import android.content.Intent
import android.net.Uri
import androidx.core.content.FileProvider
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.openframestudio.video.OpenFrameApp
import com.openframestudio.video.data.AgentChatRequest
import com.openframestudio.video.data.AgentStoryboardPlan
import com.openframestudio.video.data.CapabilitiesResponse
import com.openframestudio.video.data.ChatMessage
import com.openframestudio.video.data.GenerateRequest
import com.openframestudio.video.data.GenerationPlan
import com.openframestudio.video.data.InterpolationEngine
import com.openframestudio.video.data.JobRecord
import com.openframestudio.video.data.ProviderConfigUpdate
import com.openframestudio.video.data.ProviderInfo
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

data class AgentUiMessage(
    val id: Long,
    val role: String,
    val content: String,
    val mode: String? = null,
    val plan: AgentStoryboardPlan? = null,
)

data class StudioUiState(
    val serverUrlInput: String = "",
    val bearerTokenInput: String = "",
    val activeSettings: ServerSettings = ServerSettings(),
    val capabilities: CapabilitiesResponse? = null,
    val connectionChecking: Boolean = false,
    val connectionError: String? = null,
    val savingProviderTarget: String? = null,

    val selectedProvider: String = "seedance26",
    val apiKeyEnvOverrideInput: String = "",
    val prompt: String = "",
    val negativePrompt: String = StudioPresets.DEFAULT_NEGATIVE_PROMPT,
    val segmentPromptsText: String = "",
    val durationSeconds: Int = 10,
    val chunkSeconds: Int = 30,
    val selectedResolution: ResolutionPreset = StudioPresets.resolutions[1], // 1280x720
    val nativeFps: Int = 24,
    val targetFps: Int = 60,
    val interpolation: InterpolationEngine = InterpolationEngine.FFMPEG,
    val generateAudio: Boolean = true,
    val seedInput: String = "",
    val startImageId: String? = null,
    val startImageName: String? = null,
    val uploadingImage: Boolean = false,

    val previewPlan: GenerationPlan? = null,
    val planning: Boolean = false,
    val submitting: Boolean = false,

    // AI Director Chatbot Agent state
    val agentPreferredProvider: String? = null, // null = Auto-pick from chat
    val agentInput: String = "",
    val agentSending: Boolean = false,
    val agentMessages: List<AgentUiMessage> = listOf(
        AgentUiMessage(
            id = 1L,
            role = "assistant",
            content = "Tell me the story, duration (4–120s), FPS (up to 144), and which model to direct — " +
                "Seedance 2.6, HappyWan Prime, Kling 4.5, or PixVerse V7. I will write a multi-segment " +
                "continuity storyboard you can launch with one tap.",
            mode = "local_planner",
        ),
    ),

    val jobs: List<JobRecord> = emptyList(),
    val jobsRefreshing: Boolean = false,
    val busyJobIds: Set<String> = emptySet(),
    val playingJobId: String? = null,
) {
    fun providerInfo(providerId: String): ProviderInfo? =
        capabilities?.providers?.firstOrNull { it.id == providerId }

    val activeProviderInfo: ProviderInfo?
        get() = providerInfo(selectedProvider)

    val activeMaxChunkSeconds: Int
        get() = activeProviderInfo?.maxChunkSeconds
            ?: StudioPresets.defaultModels.firstOrNull { it.id == selectedProvider }?.maxChunkSeconds
            ?: 30
}

class StudioViewModel(application: Application) : AndroidViewModel(application) {
    private val app = application as OpenFrameApp
    private val settingsStore = app.settingsStore
    private val client = app.backendClient

    private val _uiState = MutableStateFlow(StudioUiState())
    val uiState: StateFlow<StudioUiState> = _uiState.asStateFlow()

    private val _messages = MutableSharedFlow<String>(extraBufferCapacity = 4)
    val messages: SharedFlow<String> = _messages.asSharedFlow()

    private var pollingJob: Job? = null
    private var nextMessageId: Long = 2L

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
                    // The emulator suggestion is not an automatically configured backend.
                    // Avoid displaying a connection error before the user opts into server mode.
                    if (saved.serverUrl.isNotBlank() &&
                        saved.serverUrl != ServerSettings.DEFAULT_SERVER_URL) {
                        testConnection(silent = true)
                        refreshJobs(silent = true)
                    }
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
                if (_uiState.value.jobs.any { it.isActive }) {
                    refreshJobs(silent = true)
                }
            }
        }
    }

    private fun toast(message: String) {
        _messages.tryEmit(message)
    }

    fun updateServerUrlInput(value: String) = _uiState.update { it.copy(serverUrlInput = value, connectionError = null) }
    fun updateBearerTokenInput(value: String) = _uiState.update { it.copy(bearerTokenInput = value) }

    fun saveAndTestServer() {
        val url = StudioPresets.normalizeServerUrl(_uiState.value.serverUrlInput)
        val token = _uiState.value.bearerTokenInput.trim()
        if (url.isEmpty()) {
            _uiState.update { it.copy(connectionError = "Enter your backend server URL.") }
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
                    val validProvider = if (caps.providers.any { it.id == current.selectedProvider }) {
                        current.selectedProvider
                    } else {
                        caps.defaultProvider
                    }
                    val maxChunk = caps.providers.firstOrNull { it.id == validProvider }?.maxChunkSeconds ?: 30
                    current.copy(
                        capabilities = caps,
                        selectedProvider = validProvider,
                        chunkSeconds = current.chunkSeconds.coerceIn(4, maxChunk),
                        connectionChecking = false,
                        connectionError = null,
                        interpolation = adjustedInterp,
                    )
                }
                if (!silent) {
                    val readyCount = caps.providers.count { !it.isDemo && it.apiKeyConfigured }
                    toast("Connected ($readyCount/4 model keys set on server)")
                }
            } catch (err: Exception) {
                _uiState.update {
                    it.copy(
                        capabilities = null,
                        connectionChecking = false,
                        connectionError = connectionFailureHint(settings.serverUrl, err, ServerSettings.isEmulator()),
                    )
                }
                if (!silent) toast("Connection failed. See the Server tab for troubleshooting.")
            }
        }
    }

    fun saveProviderKeyEnv(target: String, envName: String, baseUrl: String? = null) {
        val cleanedEnv = envName.trim().uppercase()
        if (cleanedEnv.isEmpty()) {
            toast("Enter an environment variable name (e.g. MY_KLING_KEY).")
            return
        }
        val settings = _uiState.value.activeSettings
        viewModelScope.launch {
            _uiState.update { it.copy(savingProviderTarget = target) }
            try {
                val updated = client.updateProviderConfig(
                    serverUrl = settings.serverUrl,
                    token = settings.bearerToken,
                    update = ProviderConfigUpdate(
                        target = target,
                        apiKeyEnv = cleanedEnv,
                        baseUrl = baseUrl?.trim()?.takeIf { it.isNotEmpty() },
                    ),
                )
                _uiState.update { it.copy(capabilities = updated, savingProviderTarget = null) }
                val configured = if (target == "chatbot") {
                    updated.chatbotApiKeyConfigured
                } else {
                    updated.providers.firstOrNull { it.id == target }?.apiKeyConfigured == true
                }
                val label = if (configured) "configured on server" else "not yet exported on server"
                toast("Key env '$cleanedEnv' saved ($label)")
            } catch (err: Exception) {
                _uiState.update { it.copy(savingProviderTarget = null) }
                toast("Update failed: ${err.message}")
            }
        }
    }

    fun selectProvider(providerId: String) {
        _uiState.update { current ->
            val maxChunk = current.providerInfo(providerId)?.maxChunkSeconds
                ?: StudioPresets.defaultModels.firstOrNull { it.id == providerId }?.maxChunkSeconds
                ?: 30
            current.copy(
                selectedProvider = providerId,
                chunkSeconds = current.chunkSeconds.coerceIn(4, maxChunk),
                previewPlan = null,
            )
        }
    }

    fun updateApiKeyEnvOverride(value: String) = _uiState.update {
        it.copy(apiKeyEnvOverrideInput = value.trim().uppercase().filter { ch -> ch.isLetterOrDigit() || ch == '_' }, previewPlan = null)
    }

    fun updatePrompt(value: String) = _uiState.update { it.copy(prompt = value, previewPlan = null) }
    fun updateNegativePrompt(value: String) = _uiState.update { it.copy(negativePrompt = value) }
    fun updateSegmentPromptsText(value: String) = _uiState.update { it.copy(segmentPromptsText = value, previewPlan = null) }
    fun updateDuration(seconds: Int) = _uiState.update { it.copy(durationSeconds = seconds.coerceIn(4, 120), previewPlan = null) }
    fun updateChunkSeconds(seconds: Int) = _uiState.update {
        it.copy(chunkSeconds = seconds.coerceIn(4, it.activeMaxChunkSeconds), previewPlan = null)
    }
    fun selectResolution(preset: ResolutionPreset) = _uiState.update { it.copy(selectedResolution = preset, previewPlan = null) }
    fun selectTargetFps(fps: Int) = _uiState.update { it.copy(targetFps = fps, previewPlan = null) }
    fun selectInterpolation(engine: InterpolationEngine) = _uiState.update { it.copy(interpolation = engine, previewPlan = null) }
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
        val segments = state.segmentPromptsText.lines().map { it.trim() }.filter { it.isNotEmpty() }
        return GenerateRequest(
            provider = state.selectedProvider,
            apiKeyEnvOverride = state.apiKeyEnvOverrideInput.takeIf { it.isNotBlank() },
            prompt = cleanedPrompt,
            negativePrompt = state.negativePrompt.trim().ifEmpty { StudioPresets.DEFAULT_NEGATIVE_PROMPT },
            segmentPrompts = segments,
            durationSeconds = state.durationSeconds,
            chunkSeconds = state.chunkSeconds.coerceIn(4, state.activeMaxChunkSeconds),
            width = state.selectedResolution.width,
            height = state.selectedResolution.height,
            nativeFps = state.nativeFps,
            targetFps = state.targetFps,
            interpolation = state.interpolation.wireValue,
            generateAudio = state.generateAudio,
            seed = state.seedInput.toIntOrNull(),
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
        launchRequest(req, onSubmitted)
    }

    private fun launchRequest(req: GenerateRequest, onSubmitted: () -> Unit) {
        val settings = _uiState.value.activeSettings
        viewModelScope.launch {
            _uiState.update { it.copy(submitting = true) }
            try {
                val created = client.submitJob(settings.serverUrl, settings.bearerToken, req)
                _uiState.update {
                    it.copy(
                        submitting = false,
                        jobs = listOf(created) + it.jobs.filterNot { existing -> existing.id == created.id },
                        previewPlan = created.plan,
                    )
                }
                toast("Queued on ${created.providerDisplayName} (${created.totalSegments} seg, ${created.targetFps} fps)")
                onSubmitted()
            } catch (err: Exception) {
                _uiState.update { it.copy(submitting = false) }
                toast("Submit failed: ${err.message}")
            }
        }
    }

    // ---- AI Director Chatbot Agent ----

    fun selectAgentPreferredProvider(providerId: String?) {
        _uiState.update { it.copy(agentPreferredProvider = providerId) }
    }

    fun updateAgentInput(value: String) {
        _uiState.update { it.copy(agentInput = value) }
    }

    fun sendAgentMessage() {
        val state = _uiState.value
        val text = state.agentInput.trim()
        if (text.isEmpty() || state.agentSending) return

        val userMsg = AgentUiMessage(id = nextMessageId++, role = "user", content = text)
        val updatedHistory = state.agentMessages + userMsg
        _uiState.update { it.copy(agentMessages = updatedHistory, agentInput = "", agentSending = true) }

        viewModelScope.launch {
            try {
                val payload = AgentChatRequest(
                    messages = updatedHistory.map { ChatMessage(role = it.role, content = it.content) },
                    preferredProvider = state.agentPreferredProvider,
                    defaultDurationSeconds = state.durationSeconds.coerceIn(4, 120),
                    defaultTargetFps = state.targetFps,
                    defaultInterpolation = state.interpolation.wireValue,
                )
                val resp = client.agentChat(state.activeSettings.serverUrl, state.activeSettings.bearerToken, payload)
                val assistantMsg = AgentUiMessage(
                    id = nextMessageId++,
                    role = "assistant",
                    content = resp.reply,
                    mode = resp.mode,
                    plan = resp.plan,
                )
                _uiState.update { it.copy(agentMessages = it.agentMessages + assistantMsg, agentSending = false) }
            } catch (err: Exception) {
                val errMsg = AgentUiMessage(
                    id = nextMessageId++,
                    role = "assistant",
                    content = "Could not reach the director agent: ${err.message}",
                )
                _uiState.update { it.copy(agentMessages = it.agentMessages + errMsg, agentSending = false) }
            }
        }
    }

    fun applyStoryboardToGenerateTab(plan: AgentStoryboardPlan, onOpenGenerate: () -> Unit) {
        val matchedRes = StudioPresets.resolutions.minByOrNull {
            kotlin.math.abs(it.width - plan.width) + kotlin.math.abs(it.height - plan.height)
        } ?: StudioPresets.resolutions[1]
        val interp = InterpolationEngine.entries.firstOrNull { it.wireValue == plan.interpolation }
            ?: InterpolationEngine.FFMPEG
        _uiState.update {
            it.copy(
                selectedProvider = plan.provider,
                prompt = plan.globalPrompt,
                segmentPromptsText = plan.segmentPrompts.joinToString("\n"),
                durationSeconds = plan.durationSeconds.coerceIn(4, 120),
                chunkSeconds = plan.chunkSeconds.coerceIn(4, 60),
                selectedResolution = matchedRes,
                targetFps = plan.targetFps,
                interpolation = interp,
                generateAudio = plan.generateAudio,
                previewPlan = null,
            )
        }
        toast("Loaded ${plan.providerDisplayName} storyboard into Generate tab")
        onOpenGenerate()
    }

    fun launchStoryboardPlan(plan: AgentStoryboardPlan, onSubmitted: () -> Unit) {
        val req = GenerateRequest(
            provider = plan.provider,
            prompt = plan.globalPrompt.ifBlank { plan.title },
            segmentPrompts = plan.segmentPrompts,
            durationSeconds = plan.durationSeconds.coerceIn(4, 120),
            chunkSeconds = plan.chunkSeconds.coerceIn(4, 60),
            width = plan.width,
            height = plan.height,
            nativeFps = plan.nativeFps,
            targetFps = plan.targetFps,
            interpolation = plan.interpolation,
            generateAudio = plan.generateAudio,
        )
        launchRequest(req, onSubmitted)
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

    fun videoStreamUrl(jobId: String): String =
        client.videoUrl(_uiState.value.activeSettings.serverUrl, jobId)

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
                    displayName = "${job.provider}_${job.id}_${job.targetFps}fps.mp4",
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

internal fun connectionFailureHint(url: String, error: Exception, emulator: Boolean): String {
    if (error is com.openframestudio.video.data.BackendApiException) {
        return when (error.statusCode) {
            401, 403 -> "Server rejected the request (HTTP ${error.statusCode}). Check the optional server bearer token. This is not a video provider API key."
            else -> "Server responded with HTTP ${error.statusCode}: ${error.message}. Verify that this URL points to the Open Generative Video Models backend."
        }
    }
    if (url.startsWith("http://10.0.2.2:8000")) {
        return if (emulator) {
            "Cannot reach the backend at $url. Start the FastAPI server on your computer with --host 0.0.0.0 --port 8000, then test http://localhost:8000/health on that computer. 10.0.2.2 does not start the server or provide API keys."
        } else {
            "10.0.2.2 works only inside the Android Emulator. On a phone, replace it with your computer's LAN IP (for example http://192.168.1.50:8000), connect both devices to the same network, and start the backend with --host 0.0.0.0 --port 8000."
        }
    }
    return "Cannot reach $url: ${error.message ?: "network request failed"}. Check that the backend is running, /health opens from this device, the address and port are correct, and your firewall permits connections."
}
