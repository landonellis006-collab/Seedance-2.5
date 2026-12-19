package com.openframestudio.video.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val CinemaBackground = Color(0xFF0E1016)
val CinemaSurface = Color(0xFF171B24)
val CinemaSurfaceVariant = Color(0xFF212735)
val CinemaAccent = Color(0xFF38BDF8)
val CinemaAccentDark = Color(0xFF0284C7)
val CinemaEmerald = Color(0xFF10B981)
val CinemaAmber = Color(0xFFF59E0B)
val CinemaRose = Color(0xFFF43F5E)
val CinemaText = Color(0xFFF1F5F9)
val CinemaMuted = Color(0xFF94A3B8)

private val DarkScheme = darkColorScheme(
    primary = CinemaAccent,
    onPrimary = Color(0xFF062030),
    primaryContainer = Color(0xFF0C4A6E),
    onPrimaryContainer = Color(0xFFE0F2FE),
    secondary = CinemaEmerald,
    onSecondary = Color(0xFF052E16),
    background = CinemaBackground,
    onBackground = CinemaText,
    surface = CinemaSurface,
    onSurface = CinemaText,
    surfaceVariant = CinemaSurfaceVariant,
    onSurfaceVariant = CinemaMuted,
    error = CinemaRose,
    onError = Color.White,
    outline = Color(0xFF334155),
)

@Composable
fun OpenFrameTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = DarkScheme,
        content = content,
    )
}
