package com.openframestudio.video.ui

import androidx.annotation.OptIn
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.DeleteOutline
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.SaveAlt
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material.icons.rounded.StopCircle
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.media3.common.MediaItem
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.ProgressiveMediaSource
import androidx.media3.ui.PlayerView
import com.openframestudio.video.data.JobRecord
import com.openframestudio.video.data.StudioPresets
import com.openframestudio.video.ui.theme.CinemaAmber
import com.openframestudio.video.ui.theme.CinemaEmerald
import com.openframestudio.video.ui.theme.CinemaRose
import com.openframestudio.video.ui.theme.CinemaSurface

@Composable
fun QueueTab(
    state: StudioUiState,
    viewModel: StudioViewModel,
) {
    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 10.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = "Render Queue & History (${state.jobs.size})",
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
            )
            TextButton(
                onClick = { viewModel.refreshJobs(silent = false) },
                enabled = !state.jobsRefreshing,
            ) {
                if (state.jobsRefreshing) {
                    CircularProgressIndicator(modifier = Modifier.size(14.dp), strokeWidth = 2.dp)
                } else {
                    Icon(Icons.Rounded.Refresh, contentDescription = null, modifier = Modifier.size(18.dp))
                }
                Spacer(modifier = Modifier.width(4.dp))
                Text("Refresh")
            }
        }

        if (state.jobs.isEmpty()) {
            Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Text(
                    text = "No jobs yet. Submit a prompt from the Generate tab.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                items(state.jobs, key = { it.id }) { job ->
                    JobCard(
                        job = job,
                        isPlaying = state.playingJobId == job.id,
                        isBusy = state.busyJobIds.contains(job.id),
                        streamUrl = viewModel.videoStreamUrl(job.id),
                        bearerToken = state.activeSettings.bearerToken,
                        onTogglePlay = { viewModel.togglePlayer(job.id) },
                        onSave = { viewModel.saveVideoToGallery(job) },
                        onShare = { viewModel.shareVideo(job) },
                        onCancel = { viewModel.cancelJob(job.id) },
                        onDelete = { viewModel.deleteJob(job.id) },
                    )
                }
            }
        }
    }
}

@Composable
private fun JobCard(
    job: JobRecord,
    isPlaying: Boolean,
    isBusy: Boolean,
    streamUrl: String,
    bearerToken: String,
    onTogglePlay: () -> Unit,
    onSave: () -> Unit,
    onShare: () -> Unit,
    onCancel: () -> Unit,
    onDelete: () -> Unit,
) {
    val statusColor = when (job.status) {
        "succeeded" -> CinemaEmerald
        "failed" -> CinemaRose
        "cancelled" -> CinemaAmber
        else -> MaterialTheme.colorScheme.primary
    }

    Card(
        colors = CardDefaults.cardColors(containerColor = CinemaSurface),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                    Surface(
                        color = statusColor.copy(alpha = 0.16f),
                        shape = MaterialTheme.shapes.small,
                    ) {
                        Text(
                            text = job.status.replace('_', ' ').uppercase(),
                            style = MaterialTheme.typography.labelSmall,
                            color = statusColor,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                        )
                    }
                    Surface(
                        color = MaterialTheme.colorScheme.primaryContainer,
                        shape = MaterialTheme.shapes.small,
                    ) {
                        Text(
                            text = job.providerDisplayName.ifBlank { StudioPresets.modelDisplayName(job.provider) },
                            style = MaterialTheme.typography.labelSmall,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.padding(horizontal = 6.dp, vertical = 3.dp),
                        )
                    }
                    if (job.isSyntheticDemo) {
                        Surface(
                            color = CinemaAmber.copy(alpha = 0.18f),
                            shape = MaterialTheme.shapes.small,
                        ) {
                            Text(
                                text = "DEMO",
                                style = MaterialTheme.typography.labelSmall,
                                color = CinemaAmber,
                                fontWeight = FontWeight.Bold,
                                modifier = Modifier.padding(horizontal = 6.dp, vertical = 3.dp),
                            )
                        }
                    }
                }
                Text(
                    text = "#${job.id}",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            Text(
                text = job.prompt,
                style = MaterialTheme.typography.bodyMedium,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )

            Text(
                text = buildString {
                    append("${job.outputWidth}×${job.outputHeight} • ${StudioPresets.formatDuration(job.durationSeconds)}")
                    append(" • ${job.nativeFps}→${job.targetFps} fps (${job.interpolation})")
                    val size = StudioPresets.formatBytes(job.outputSizeBytes)
                    if (size.isNotEmpty()) append(" • $size")
                },
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )

            if (job.isActive) {
                LinearProgressIndicator(
                    progress = { job.progress.coerceIn(0f, 1f) },
                    modifier = Modifier.fillMaxWidth(),
                )
                Text(
                    text = "${(job.progress * 100).toInt()}% • ${job.stageMessage} (seg ${job.currentSegment}/${job.totalSegments})",
                    style = MaterialTheme.typography.bodySmall,
                )
            } else if (!job.error.isNullOrBlank()) {
                Text(
                    text = job.error,
                    style = MaterialTheme.typography.bodySmall,
                    color = CinemaRose,
                )
            }

            if (isPlaying && job.hasVideo) {
                Spacer(modifier = Modifier.height(4.dp))
                val ratio = if (job.outputWidth > 0 && job.outputHeight > 0) {
                    (job.outputWidth.toFloat() / job.outputHeight.toFloat()).coerceIn(0.5f, 2.2f)
                } else {
                    16f / 9f
                }
                EmbeddedVideoPlayer(
                    url = streamUrl,
                    bearerToken = bearerToken,
                    modifier = Modifier
                        .fillMaxWidth()
                        .aspectRatio(ratio),
                )
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (job.hasVideo) {
                    Button(onClick = onTogglePlay, enabled = !isBusy) {
                        Icon(
                            if (isPlaying) Icons.Rounded.StopCircle else Icons.Rounded.PlayArrow,
                            contentDescription = null,
                            modifier = Modifier.size(18.dp),
                        )
                        Spacer(modifier = Modifier.width(4.dp))
                        Text(if (isPlaying) "Hide" else "Play")
                    }
                    OutlinedButton(onClick = onSave, enabled = !isBusy) {
                        Icon(Icons.Rounded.SaveAlt, contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(modifier = Modifier.width(4.dp))
                        Text("Save")
                    }
                    IconButton(onClick = onShare, enabled = !isBusy) {
                        Icon(Icons.Rounded.Share, contentDescription = "Share")
                    }
                } else if (job.isActive) {
                    OutlinedButton(onClick = onCancel, enabled = !isBusy) {
                        Icon(Icons.Rounded.StopCircle, contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(modifier = Modifier.width(4.dp))
                        Text("Cancel")
                    }
                }
                Spacer(modifier = Modifier.weight(1f))
                if (isBusy) {
                    CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                } else {
                    IconButton(onClick = onDelete) {
                        Icon(Icons.Rounded.DeleteOutline, contentDescription = "Delete job")
                    }
                }
            }
        }
    }
}

@OptIn(UnstableApi::class)
@Composable
private fun EmbeddedVideoPlayer(
    url: String,
    bearerToken: String,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val player = remember(url, bearerToken) {
        val httpFactory = DefaultHttpDataSource.Factory().apply {
            if (bearerToken.isNotBlank()) {
                setDefaultRequestProperties(mapOf("Authorization" to "Bearer ${bearerToken.trim()}"))
            }
        }
        val mediaSource = ProgressiveMediaSource.Factory(httpFactory)
            .createMediaSource(MediaItem.fromUri(url))
        ExoPlayer.Builder(context).build().apply {
            setMediaSource(mediaSource)
            repeatMode = ExoPlayer.REPEAT_MODE_ONE
            prepare()
            playWhenReady = true
        }
    }

    DisposableEffect(player) {
        onDispose {
            player.release()
        }
    }

    AndroidView(
        factory = { ctx ->
            PlayerView(ctx).apply {
                this.player = player
                useController = true
            }
        },
        update = { view -> view.player = player },
        modifier = modifier,
    )
}
