package com.openframestudio.video.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.Chat
import androidx.compose.material.icons.rounded.Dns
import androidx.compose.material.icons.rounded.VideoLibrary
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.openframestudio.video.ui.theme.CinemaAmber
import com.openframestudio.video.ui.theme.CinemaBackground
import com.openframestudio.video.ui.theme.CinemaEmerald
import com.openframestudio.video.ui.theme.CinemaRose
import com.openframestudio.video.ui.theme.CinemaSurface

private data class NavTab(val label: String, val icon: ImageVector)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun StudioScreen(viewModel: StudioViewModel) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val snackbarHostState = remember { SnackbarHostState() }
    var selectedTab by rememberSaveable { mutableIntStateOf(0) }

    val tabs = remember {
        listOf(
            NavTab("Generate", Icons.Rounded.AutoAwesome),
            NavTab("Agent", Icons.Rounded.Chat),
            NavTab("Queue", Icons.Rounded.VideoLibrary),
            NavTab("Server", Icons.Rounded.Dns),
        )
    }

    LaunchedEffect(Unit) {
        viewModel.messages.collect { msg ->
            snackbarHostState.showSnackbar(msg)
        }
    }

    val readyCount = state.capabilities?.providers?.count { !it.isDemo && it.apiKeyConfigured } ?: 0
    val statusColor = when {
        state.capabilities == null -> CinemaRose
        readyCount == 0 -> CinemaAmber
        else -> CinemaEmerald
    }
    val statusText = when {
        state.connectionChecking -> "Checking..."
        state.capabilities == null -> "Offline"
        else -> "$readyCount/4 keys"
    }

    Scaffold(
        modifier = Modifier.fillMaxSize(),
        containerColor = CinemaBackground,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = CinemaSurface,
                    titleContentColor = MaterialTheme.colorScheme.onSurface,
                ),
                title = {
                    Column {
                        Text(
                            text = "Open Generative Video Models",
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Text(
                            text = "Seedance 2.6 • HappyWan Prime • Kling 4.5 • PixVerse V7",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                },
                actions = {
                    Surface(
                        color = statusColor.copy(alpha = 0.16f),
                        shape = RoundedCornerShape(999.dp),
                        modifier = Modifier.padding(end = 12.dp),
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(8.dp)
                                    .clip(CircleShape)
                                    .background(statusColor),
                            )
                            Spacer(modifier = Modifier.width(6.dp))
                            Text(
                                text = statusText,
                                style = MaterialTheme.typography.labelSmall,
                                color = statusColor,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                    }
                },
            )
        },
        bottomBar = {
            NavigationBar(containerColor = CinemaSurface) {
                tabs.forEachIndexed { index, tab ->
                    val label = if (index == 2 && state.jobs.any { it.isActive }) {
                        "Queue (${state.jobs.count { it.isActive }})"
                    } else {
                        tab.label
                    }
                    NavigationBarItem(
                        selected = selectedTab == index,
                        onClick = {
                            selectedTab = index
                            if (index == 2) viewModel.refreshJobs(silent = true)
                        },
                        icon = { Icon(tab.icon, contentDescription = tab.label) },
                        label = { Text(label) },
                    )
                }
            }
        },
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding),
        ) {
            when (selectedTab) {
                0 -> GenerateTab(
                    state = state,
                    viewModel = viewModel,
                    onGoToQueue = { selectedTab = 2 },
                    onGoToServer = { selectedTab = 3 },
                )
                1 -> AgentTab(
                    state = state,
                    viewModel = viewModel,
                    onGoToGenerate = { selectedTab = 0 },
                    onGoToQueue = { selectedTab = 2 },
                )
                2 -> QueueTab(
                    state = state,
                    viewModel = viewModel,
                )
                else -> ServerTab(
                    state = state,
                    viewModel = viewModel,
                )
            }
        }
    }
}
