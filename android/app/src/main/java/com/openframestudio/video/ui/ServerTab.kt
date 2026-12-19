package com.openframestudio.video.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.openframestudio.video.ui.theme.CinemaAmber
import com.openframestudio.video.ui.theme.CinemaEmerald
import com.openframestudio.video.ui.theme.CinemaRose
import com.openframestudio.video.ui.theme.CinemaSurface

@Composable
fun ServerTab(
    state: StudioUiState,
    viewModel: StudioViewModel,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Card(
            colors = CardDefaults.cardColors(containerColor = CinemaSurface),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Self-Hosted Backend Connection", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                Text(
                    "Connect directly to your own GPU PC, home server, Tailscale IP, or cloud VM running backend/app/main.py. No login, subscription, or third-party API key is required.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                OutlinedTextField(
                    value = state.serverUrlInput,
                    onValueChange = viewModel::updateServerUrlInput,
                    label = { Text("Server URL") },
                    placeholder = { Text("http://192.168.1.50:8000") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = state.bearerTokenInput,
                    onValueChange = viewModel::updateBearerTokenInput,
                    label = { Text("Optional server bearer token (leave blank for LAN)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Button(
                    onClick = viewModel::saveAndTestServer,
                    enabled = !state.connectionChecking,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    if (state.connectionChecking) {
                        CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                        Spacer(modifier = Modifier.width(8.dp))
                    }
                    Text("Save & Test Connection")
                }
            }
        }

        state.connectionError?.let { err ->
            Card(
                colors = CardDefaults.cardColors(containerColor = CinemaRose.copy(alpha = 0.14f)),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(
                    text = "Connection error: $err",
                    style = MaterialTheme.typography.bodySmall,
                    color = CinemaRose,
                    modifier = Modifier.padding(12.dp),
                )
            }
        }

        state.capabilities?.let { caps ->
            Card(
                colors = CardDefaults.cardColors(containerColor = CinemaSurface),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Server Capabilities", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                    StatusRow("Engine mode", caps.engineMode.uppercase(), !caps.isDemoMode)
                    StatusRow("Model ID", caps.modelId, true)
                    if (caps.engineMode == "seedance25") {
                        StatusRow(
                            "Seedance endpoint",
                            caps.seedanceBaseUrl ?: "BytePlus ModelArk",
                            true,
                        )
                        StatusRow(
                            "API key env var",
                            caps.seedanceApiKeyEnv ?: "ARK_API_KEY",
                            caps.seedanceApiKeyConfigured,
                        )
                        StatusRow(
                            "API key status",
                            if (caps.seedanceApiKeyConfigured) "Configured on server" else "Missing on server",
                            caps.seedanceApiKeyConfigured,
                        )
                    } else {
                        StatusRow(
                            "CUDA GPU",
                            if (caps.cudaAvailable) "${caps.gpuName ?: "CUDA"} (${caps.vramGb ?: 0.0} GB)" else "Not detected",
                            caps.cudaAvailable,
                        )
                        StatusRow("Diffusers LTX2Pipeline", if (caps.diffusersAvailable) "Ready" else "Missing", caps.diffusersAvailable)
                    }
                    StatusRow("FFmpeg stitching & flow", if (caps.ffmpegAvailable) "Ready" else "Missing", caps.ffmpegAvailable)
                    StatusRow("RIFE Vulkan interpolator", if (caps.rifeAvailable) "Ready" else "Not installed", caps.rifeAvailable)
                    StatusRow("Duration limits", "${caps.minDurationSeconds}–${caps.maxDurationSeconds}s (max chunk ${caps.maxChunkSeconds}s)", true)
                    if (caps.notes.isNotEmpty()) {
                        HorizontalDivider()
                        caps.notes.forEach { note ->
                            Text("• $note", style = MaterialTheme.typography.bodySmall, color = CinemaAmber)
                        }
                    }
                }
            }
        }

        Card(
            colors = CardDefaults.cardColors(containerColor = CinemaSurface),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("Supported Engine Modes", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                Text(
                    "• ENGINE_MODE=seedance25 — calls BytePlus ModelArk, Volcengine Ark, or any Ark-compatible Seedance 2.5 endpoint using the server env var named by SEEDANCE_API_KEY_ENV (default: ARK_API_KEY). Never hardcode API keys in the APK.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Text(
                    "• ENGINE_MODE=ltx25 — runs Lightricks/LTX-2.5-Diffusers locally on your own CUDA GPU (32 GB+ VRAM recommended) with no API fees.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Text(
                    "• Tip: Use http://10.0.2.2:8000 from Android Emulator, your PC's LAN IP (http://192.168.x.x:8000) on Wi-Fi, or Tailscale for remote access.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun StatusRow(label: String, value: String, ok: Boolean) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(label, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(value, style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.Medium)
            Spacer(modifier = Modifier.width(6.dp))
            Icon(
                imageVector = if (ok) Icons.Rounded.CheckCircle else Icons.Rounded.ErrorOutline,
                contentDescription = null,
                tint = if (ok) CinemaEmerald else CinemaAmber,
                modifier = Modifier.size(16.dp),
            )
        }
    }
}
