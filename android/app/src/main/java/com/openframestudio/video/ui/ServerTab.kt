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
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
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
        DirectProviders()

        Card(
            colors = CardDefaults.cardColors(containerColor = CinemaSurface),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Backend Server Connection", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                Text(
                    "Point the app at your Open Generative Video Models FastAPI backend (Docker, LAN, Tailscale, or cloud VM). Secret API key values live strictly on the server — you only name the env vars here.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Text(
                    "10.0.2.2 is only the Android Emulator's route to a backend running on the same computer. " +
                        "On a physical phone, enter your computer's LAN IP (for example http://192.168.1.50:8000) " +
                        "while both devices are on the same network, or use a reachable HTTPS/Tailscale URL. " +
                        "This address does not supply an API key or start a server.",
                    style = MaterialTheme.typography.bodySmall,
                    color = CinemaAmber,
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
                    label = { Text("Optional server bearer token (blank for LAN)") },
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
                Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(
                        "Named API Key Env Vars (All 4 Models + Agent)",
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        "Rename each environment variable to match your own server env (e.g. MY_SEEDANCE_KEY, MY_HW_KEY, MY_KLING_KEY, MY_PV_KEY, MY_LLM_KEY). Values stay hidden on the server.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )

                    caps.providers.filterNot { it.isDemo }.forEach { provider ->
                        ProviderKeyEditor(
                            title = provider.displayName,
                            subtitle = "${provider.vendor} • max ${provider.maxChunkSeconds}s/seg",
                            currentEnv = provider.apiKeyEnv,
                            currentBaseUrl = provider.baseUrl,
                            configured = provider.apiKeyConfigured,
                            saving = state.savingProviderTarget == provider.id,
                            onSave = { envName, baseUrl ->
                                viewModel.saveProviderKeyEnv(provider.id, envName, baseUrl)
                            },
                        )
                        HorizontalDivider()
                    }

                    ProviderKeyEditor(
                        title = "AI Director Chatbot Agent",
                        subtitle = "${caps.chatbotModel} (optional — uses local planner when unset)",
                        currentEnv = caps.chatbotApiKeyEnv,
                        currentBaseUrl = caps.chatbotBaseUrl,
                        configured = caps.chatbotApiKeyConfigured,
                        saving = state.savingProviderTarget == "chatbot",
                        onSave = { envName, baseUrl ->
                            viewModel.saveProviderKeyEnv("chatbot", envName, baseUrl)
                        },
                    )
                }
            }

            Card(
                colors = CardDefaults.cardColors(containerColor = CinemaSurface),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Media Pipeline Capabilities", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                    StatusRow("FFmpeg stitching & flow", if (caps.ffmpegAvailable) "Ready" else "Missing", caps.ffmpegAvailable)
                    StatusRow("RIFE Vulkan interpolator", if (caps.rifeAvailable) "Ready" else "Not installed", caps.rifeAvailable)
                    StatusRow("Duration range", "${caps.minDurationSeconds}–${caps.maxDurationSeconds}s", true)
                    if (caps.notes.isNotEmpty()) {
                        HorizontalDivider()
                        caps.notes.forEach { note ->
                            Text("• $note", style = MaterialTheme.typography.bodySmall, color = CinemaAmber)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ProviderKeyEditor(
    title: String,
    subtitle: String,
    currentEnv: String,
    currentBaseUrl: String,
    configured: Boolean,
    saving: Boolean,
    onSave: (String, String) -> Unit,
) {
    var envInput by remember(currentEnv) { mutableStateOf(currentEnv) }
    var urlInput by remember(currentBaseUrl) { mutableStateOf(currentBaseUrl) }

    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        StatusRow(
            label = title,
            value = if (configured) "Set ($currentEnv)" else "Not set ($currentEnv)",
            ok = configured,
        )
        Text(
            text = subtitle,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        OutlinedTextField(
            value = envInput,
            onValueChange = { envInput = it.uppercase().filter { ch -> ch.isLetterOrDigit() || ch == '_' } },
            label = { Text("Env var name") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        OutlinedTextField(
            value = urlInput,
            onValueChange = { urlInput = it },
            label = { Text("Endpoint base URL") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        OutlinedButton(
            onClick = { onSave(envInput, urlInput) },
            enabled = !saving && envInput.isNotBlank(),
            modifier = Modifier.fillMaxWidth(),
        ) {
            if (saving) {
                CircularProgressIndicator(modifier = Modifier.size(14.dp), strokeWidth = 2.dp)
                Spacer(modifier = Modifier.width(6.dp))
            }
            Text("Save $title Env Var Name")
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
        Text(label, style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.Medium)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(value, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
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
