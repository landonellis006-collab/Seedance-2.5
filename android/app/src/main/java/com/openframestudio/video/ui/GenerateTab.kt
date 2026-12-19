package com.openframestudio.video.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AddPhotoAlternate
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.openframestudio.video.data.InterpolationEngine
import com.openframestudio.video.data.StudioPresets
import com.openframestudio.video.ui.theme.CinemaAmber
import com.openframestudio.video.ui.theme.CinemaEmerald
import com.openframestudio.video.ui.theme.CinemaSurface
import com.openframestudio.video.ui.theme.CinemaSurfaceVariant
import kotlin.math.roundToInt

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun GenerateTab(
    state: StudioUiState,
    viewModel: StudioViewModel,
    onGoToQueue: () -> Unit,
    onGoToServer: () -> Unit,
) {
    val imagePicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.PickVisualMedia(),
    ) { uri ->
        if (uri != null) viewModel.uploadStartImage(uri)
    }

    val activeMeta = StudioPresets.defaultModels.firstOrNull { it.id == state.selectedProvider }
    val activeInfo = state.activeProviderInfo
    val maxChunk = state.activeMaxChunkSeconds
    val clampedChunk = state.chunkSeconds.coerceIn(4, maxChunk)
    val estimatedSegments = StudioPresets.estimateSegmentCount(state.durationSeconds, clampedChunk)
    val activeDisplayName = activeInfo?.displayName ?: activeMeta?.displayName ?: state.selectedProvider
    val activeKeyEnv = state.apiKeyEnvOverrideInput.ifBlank {
        activeInfo?.apiKeyEnv ?: activeMeta?.defaultKeyEnv ?: "API_KEY"
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        if (state.capabilities == null) {
            Card(
                colors = CardDefaults.cardColors(containerColor = CinemaAmber.copy(alpha = 0.14f)),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier.padding(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(Icons.Rounded.WarningAmber, contentDescription = null, tint = CinemaAmber)
                    Spacer(modifier = Modifier.width(10.dp))
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            "Backend server not connected",
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.SemiBold,
                            color = CinemaAmber,
                        )
                        Text(
                            "Connect to your Open Generative Video Models backend to name your API keys and generate videos.",
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                    TextButton(onClick = onGoToServer) { Text("Setup") }
                }
            }
        } else if (activeInfo != null && !activeInfo.isDemo && !activeInfo.apiKeyConfigured && state.apiKeyEnvOverrideInput.isBlank()) {
            Card(
                colors = CardDefaults.cardColors(containerColor = CinemaAmber.copy(alpha = 0.14f)),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(modifier = Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        text = "$activeDisplayName expects env var '${activeInfo.apiKeyEnv}' on the server. Set or rename it in Server tab.",
                        style = MaterialTheme.typography.bodySmall,
                        color = CinemaAmber,
                        modifier = Modifier.weight(1f),
                    )
                    TextButton(onClick = onGoToServer) { Text("Keys") }
                }
            }
        }

        Card(
            colors = CardDefaults.cardColors(containerColor = CinemaSurface),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("AI Video Model", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    StudioPresets.defaultModels.forEach { model ->
                        val info = state.providerInfo(model.id)
                        val keyReady = info?.apiKeyConfigured == true
                        FilterChip(
                            selected = state.selectedProvider == model.id,
                            onClick = { viewModel.selectProvider(model.id) },
                            label = { Text(if (keyReady) "${model.shortName} • Ready" else model.shortName) },
                        )
                    }
                }
                Text(
                    text = activeMeta?.hint ?: "Multi-segment last-frame chaining",
                    style = MaterialTheme.typography.bodySmall,
                    color = if (activeInfo?.apiKeyConfigured == true) CinemaEmerald else MaterialTheme.colorScheme.onSurfaceVariant,
                )
                OutlinedTextField(
                    value = state.apiKeyEnvOverrideInput,
                    onValueChange = viewModel::updateApiKeyEnvOverride,
                    label = { Text("Optional API key env var override (default: ${activeInfo?.apiKeyEnv ?: activeMeta?.defaultKeyEnv ?: "API_KEY"})") },
                    placeholder = { Text("e.g. MY_CUSTOM_KEY") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Text(
                    "References the env var NAME on your server only — secret key values never enter the APK.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        Card(
            colors = CardDefaults.cardColors(containerColor = CinemaSurface),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Prompt", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                OutlinedTextField(
                    value = state.prompt,
                    onValueChange = viewModel::updatePrompt,
                    label = { Text("Describe scene, camera motion, lighting, and audio") },
                    placeholder = {
                        Text(
                            if (state.selectedProvider == "pixverse_v7") {
                                "[0.0s] Drone glides over neon bay [10.0s] Dive past skyscrapers..."
                            } else {
                                "A tracking shot of a red fox trotting through misty alpine pines at dawn, soft wind and snow crunch"
                            },
                        )
                    },
                    minLines = 3,
                    maxLines = 6,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = state.segmentPromptsText,
                    onValueChange = viewModel::updateSegmentPromptsText,
                    label = { Text("Optional storyboard prompts (one line per segment)") },
                    placeholder = { Text("Line 1 = segment 1, Line 2 = segment 2...") },
                    minLines = 2,
                    maxLines = 5,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = state.negativePrompt,
                    onValueChange = viewModel::updateNegativePrompt,
                    label = { Text("Negative prompt") },
                    minLines = 1,
                    maxLines = 3,
                    modifier = Modifier.fillMaxWidth(),
                )

                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                    OutlinedButton(
                        enabled = !state.uploadingImage,
                        onClick = {
                            imagePicker.launch(
                                PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly),
                            )
                        },
                    ) {
                        if (state.uploadingImage) {
                            CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                        } else {
                            Icon(Icons.Rounded.AddPhotoAlternate, contentDescription = null, modifier = Modifier.size(18.dp))
                        }
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(if (state.startImageId == null) "Add start frame (I2V)" else "Replace frame")
                    }
                    if (state.startImageId != null) {
                        Spacer(modifier = Modifier.width(8.dp))
                        Text(
                            text = state.startImageName ?: "Attached",
                            style = MaterialTheme.typography.bodySmall,
                            modifier = Modifier.weight(1f),
                        )
                        IconButton(onClick = viewModel::clearStartImage) {
                            Icon(Icons.Rounded.Close, contentDescription = "Remove start frame")
                        }
                    }
                }
            }
        }

        Card(
            colors = CardDefaults.cardColors(containerColor = CinemaSurface),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Duration & Chaining (4–120s)", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text("Total duration: ${state.durationSeconds}s", style = MaterialTheme.typography.bodyMedium)
                    Text(
                        "$estimatedSegments segment(s)",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.primary,
                    )
                }
                Slider(
                    value = state.durationSeconds.toFloat(),
                    onValueChange = { viewModel.updateDuration(it.roundToInt()) },
                    valueRange = 4f..120f,
                )
                Text("Max seconds per segment: ${clampedChunk}s (model cap ${maxChunk}s)", style = MaterialTheme.typography.bodySmall)
                Slider(
                    value = clampedChunk.toFloat(),
                    onValueChange = { viewModel.updateChunkSeconds(it.roundToInt()) },
                    valueRange = 4f..maxChunk.toFloat(),
                )
                Text(
                    "$activeDisplayName chains segments using the previous shot's final frame for continuity and stitches them with FFmpeg. Tip: use the Agent tab to write multi-scene scripts automatically.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        Card(
            colors = CardDefaults.cardColors(containerColor = CinemaSurface),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Resolution & Frame Rate", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    StudioPresets.resolutions.forEach { preset ->
                        FilterChip(
                            selected = state.selectedResolution.id == preset.id,
                            onClick = { viewModel.selectResolution(preset) },
                            label = { Text(preset.label) },
                        )
                    }
                }
                if (state.selectedProvider == "seedance26") {
                    Text(
                        "Note: Seedance 2.6 supports 720p, 1080p, and native 4K (10-bit). 480p selections auto-upgrade to 720p.",
                        style = MaterialTheme.typography.bodySmall,
                        color = CinemaAmber,
                    )
                }
                if (state.selectedProvider == "kling_4_5") {
                    Text(
                        "Note: Kling 4.5 Preview supports 480p and 1080p (720p selections auto-upgrade to 1080p).",
                        style = MaterialTheme.typography.bodySmall,
                        color = CinemaAmber,
                    )
                }

                HorizontalDivider()

                Text("Target Output FPS", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    StudioPresets.targetFpsOptions.forEach { fps ->
                        FilterChip(
                            selected = state.targetFps == fps,
                            onClick = { viewModel.selectTargetFps(fps) },
                            label = { Text("${fps} fps") },
                        )
                    }
                }

                Text("Interpolation Engine", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    InterpolationEngine.entries.forEach { engine ->
                        val rifeMissing = engine == InterpolationEngine.RIFE &&
                            state.capabilities != null && !state.capabilities.rifeAvailable
                        FilterChip(
                            selected = state.interpolation == engine,
                            enabled = !rifeMissing,
                            onClick = { viewModel.selectInterpolation(engine) },
                            label = {
                                Text(if (rifeMissing) "${engine.label} (missing)" else engine.label)
                            },
                        )
                    }
                }

                HorizontalDivider()

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Generate synchronized audio", style = MaterialTheme.typography.bodyMedium)
                        Text(
                            "Native audio track from $activeDisplayName",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Switch(checked = state.generateAudio, onCheckedChange = viewModel::toggleGenerateAudio)
                }

                OutlinedTextField(
                    value = state.seedInput,
                    onValueChange = viewModel::updateSeed,
                    label = { Text("Seed (blank = random)") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }

        state.previewPlan?.let { plan ->
            Card(
                colors = CardDefaults.cardColors(containerColor = CinemaSurfaceVariant),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(
                        "Plan Preview • ${plan.providerDisplayName}",
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        "Key env: ${plan.apiKeyEnv} (${if (plan.apiKeyConfigured) "configured" else "missing"})",
                        style = MaterialTheme.typography.bodySmall,
                    )
                    Text(
                        "Output: ${plan.outputWidth}×${plan.outputHeight} (${plan.resolutionTier}, ${plan.aspectRatio}) • ${plan.segments.size} segment(s) • ${plan.actualNativeDurationSeconds}s",
                        style = MaterialTheme.typography.bodySmall,
                    )
                    Text(
                        "Frame rate: ${plan.nativeFps} → ${plan.targetFps} fps (${plan.interpolation}, ${plan.interpolationFactor}×)",
                        style = MaterialTheme.typography.bodySmall,
                    )
                    plan.warnings.forEach { warning ->
                        Text("• $warning", style = MaterialTheme.typography.bodySmall, color = CinemaAmber)
                    }
                }
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            OutlinedButton(
                onClick = viewModel::requestPlanPreview,
                enabled = !state.planning && !state.submitting,
                modifier = Modifier.weight(1f),
            ) {
                if (state.planning) {
                    CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                    Spacer(modifier = Modifier.width(6.dp))
                }
                Text("Preview Plan")
            }

            Button(
                onClick = { viewModel.submitJob(onSubmitted = onGoToQueue) },
                enabled = !state.submitting,
                modifier = Modifier.weight(1.4f),
            ) {
                if (state.submitting) {
                    CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                } else {
                    Icon(Icons.Rounded.AutoAwesome, contentDescription = null, modifier = Modifier.size(18.dp))
                }
                Spacer(modifier = Modifier.width(6.dp))
                Text("Generate ($activeKeyEnv)")
            }
        }

        Spacer(modifier = Modifier.height(8.dp))
    }
}
