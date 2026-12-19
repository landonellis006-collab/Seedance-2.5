package com.openframestudio.video.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.Edit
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
import androidx.compose.material3.SuggestionChip
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.openframestudio.video.data.AgentStoryboardPlan
import com.openframestudio.video.data.StudioPresets
import com.openframestudio.video.ui.theme.CinemaAmber
import com.openframestudio.video.ui.theme.CinemaEmerald
import com.openframestudio.video.ui.theme.CinemaSurface
import com.openframestudio.video.ui.theme.CinemaSurfaceVariant

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun AgentTab(
    state: StudioUiState,
    viewModel: StudioViewModel,
    onGoToGenerate: () -> Unit,
    onGoToQueue: () -> Unit,
) {
    val listState = rememberLazyListState()
    val quickPrompts = listOf(
        "60s 4K sci-fi trailer on Seedance 2.6 at 60 fps",
        "90s anime ocean battle on HappyWan Prime",
        "120s neon detective chase on Kling 4.5 at 144 fps",
        "60s vertical 2K reel on PixVerse V7",
    )

    LaunchedEffect(state.agentMessages.size) {
        if (state.agentMessages.isNotEmpty()) {
            listState.animateScrollToItem(state.agentMessages.size - 1)
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 12.dp, vertical = 10.dp),
    ) {
        Card(
            colors = CardDefaults.cardColors(containerColor = CinemaSurface),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        "AI Director Chatbot Agent",
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.SemiBold,
                    )
                    val llmOn = state.capabilities?.chatbotApiKeyConfigured == true
                    Surface(
                        color = (if (llmOn) CinemaEmerald else CinemaAmber).copy(alpha = 0.16f),
                        shape = RoundedCornerShape(999.dp),
                    ) {
                        Text(
                            text = if (llmOn) "LLM READY" else "LOCAL PLANNER",
                            style = MaterialTheme.typography.labelSmall,
                            color = if (llmOn) CinemaEmerald else CinemaAmber,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                        )
                    }
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    FilterChip(
                        selected = state.agentPreferredProvider == null,
                        onClick = { viewModel.selectAgentPreferredProvider(null) },
                        label = { Text("Auto") },
                    )
                    StudioPresets.defaultModels.forEach { model ->
                        FilterChip(
                            selected = state.agentPreferredProvider == model.id,
                            onClick = { viewModel.selectAgentPreferredProvider(model.id) },
                            label = { Text(model.shortName) },
                        )
                    }
                }
            }
        }

        Spacer(modifier = Modifier.height(8.dp))

        LazyColumn(
            state = listState,
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
            contentPadding = PaddingValues(vertical = 4.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            items(state.agentMessages, key = { it.id }) { msg ->
                val isUser = msg.role == "user"
                Column(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalAlignment = if (isUser) Alignment.End else Alignment.Start,
                ) {
                    Surface(
                        color = if (isUser) MaterialTheme.colorScheme.primaryContainer else CinemaSurface,
                        shape = RoundedCornerShape(14.dp),
                        modifier = Modifier.fillMaxWidth(if (isUser) 0.88f else 0.96f),
                    ) {
                        Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            if (!isUser && msg.mode != null) {
                                Text(
                                    text = if (msg.mode == "llm") "DIRECTOR LLM" else "LOCAL DIRECTOR PLANNER",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.primary,
                                    fontWeight = FontWeight.SemiBold,
                                )
                            }
                            Text(
                                text = msg.content.replace("**", ""),
                                style = MaterialTheme.typography.bodyMedium,
                            )
                            msg.plan?.let { plan ->
                                HorizontalDivider()
                                StoryboardPlanCard(
                                    plan = plan,
                                    submitting = state.submitting,
                                    onLoadToGenerate = {
                                        viewModel.applyStoryboardToGenerateTab(plan, onGoToGenerate)
                                    },
                                    onLaunchNow = {
                                        viewModel.launchStoryboardPlan(plan, onGoToQueue)
                                    },
                                )
                            }
                        }
                    }
                }
            }
        }

        if (state.agentMessages.size <= 1) {
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 6.dp),
            ) {
                quickPrompts.forEach { sample ->
                    SuggestionChip(
                        onClick = { viewModel.updateAgentInput(sample) },
                        label = { Text(sample, style = MaterialTheme.typography.labelSmall) },
                    )
                }
            }
        }

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(top = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            OutlinedTextField(
                value = state.agentInput,
                onValueChange = viewModel::updateAgentInput,
                placeholder = { Text("Ask for a 4–120s script on any of the 4 models...") },
                maxLines = 3,
                modifier = Modifier.weight(1f),
            )
            IconButton(
                onClick = viewModel::sendAgentMessage,
                enabled = !state.agentSending && state.agentInput.isNotBlank(),
            ) {
                if (state.agentSending) {
                    CircularProgressIndicator(modifier = Modifier.size(20.dp), strokeWidth = 2.dp)
                } else {
                    Icon(Icons.AutoMirrored.Rounded.Send, contentDescription = "Send to Director Agent")
                }
            }
        }
    }
}

@Composable
private fun StoryboardPlanCard(
    plan: AgentStoryboardPlan,
    submitting: Boolean,
    onLoadToGenerate: () -> Unit,
    onLaunchNow: () -> Unit,
) {
    Card(
        colors = CardDefaults.cardColors(containerColor = CinemaSurfaceVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(
                text = plan.title,
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                text = "${plan.providerDisplayName} • ${plan.durationSeconds}s • ${plan.segmentPrompts.size} seg • ${plan.resolutionLabel} (${plan.aspectRatio}) • ${plan.targetFps} fps",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(
                text = "Server key env: ${plan.apiKeyEnv} (${if (plan.apiKeyConfigured) "configured" else "not set"})",
                style = MaterialTheme.typography.bodySmall,
                color = if (plan.apiKeyConfigured) CinemaEmerald else CinemaAmber,
            )
            plan.segmentPrompts.forEachIndexed { idx, segPrompt ->
                Text(
                    text = "Seg ${idx + 1}: ${segPrompt.take(180)}${if (segPrompt.length > 180) "…" else ""}",
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(top = 4.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                OutlinedButton(
                    onClick = onLoadToGenerate,
                    modifier = Modifier.weight(1f),
                ) {
                    Icon(Icons.Rounded.Edit, contentDescription = null, modifier = Modifier.size(16.dp))
                    Spacer(modifier = Modifier.width(4.dp))
                    Text("Edit")
                }
                Button(
                    onClick = onLaunchNow,
                    enabled = !submitting,
                    modifier = Modifier.weight(1.6f),
                ) {
                    Icon(Icons.Rounded.AutoAwesome, contentDescription = null, modifier = Modifier.size(16.dp))
                    Spacer(modifier = Modifier.width(4.dp))
                    Text("Run ${plan.providerDisplayName}")
                }
            }
        }
    }
}
