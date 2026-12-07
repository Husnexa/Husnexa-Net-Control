package com.husnexa.netcontrol.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

/** The same four looks as the desktop app. */
data class AppColors(
    val dark: Boolean,
    val bg: Color,
    val panel: Color,
    val card: Color,
    val primary: Color,
    val onPrimary: Color,
    val accent: Color, // cyan used for the small detail lines
    val text: Color,
    val muted: Color,
    val ok: Color,
    val warn: Color,
    val danger: Color,
    val outline: Color,
)

private fun c(hex: Long) = Color(0xFF000000 or hex)

val DarkColors = AppColors(
    dark = true, bg = c(0x0B1120), panel = c(0x111827), card = c(0x1E293B), primary = c(0x2563EB), onPrimary = Color.White,
    accent = c(0x38BDF8), text = c(0xF8FAFC), muted = c(0x94A3B8), ok = c(0x22C55E), warn = c(0xF59E0B), danger = c(0xF87171),
    outline = c(0x334155),
)
val LightColors = AppColors(
    dark = false, bg = c(0xF1F5F9), panel = c(0xF8FAFC), card = c(0xFFFFFF), primary = c(0x2563EB), onPrimary = Color.White,
    accent = c(0x0369A1), text = c(0x0F172A), muted = c(0x475569), ok = c(0x15803D), warn = c(0xB45309), danger = c(0xB91C1C),
    outline = c(0xCBD5E1),
)
val OceanColors = AppColors(
    dark = true, bg = c(0x06141B), panel = c(0x0A2530), card = c(0x0E3340), primary = c(0x0D9488), onPrimary = Color.White,
    accent = c(0x2DD4BF), text = c(0xF8FAFC), muted = c(0x9FB8C0), ok = c(0x22C55E), warn = c(0xF59E0B), danger = c(0xF87171),
    outline = c(0x1F5668),
)
val PurpleColors = AppColors(
    dark = true, bg = c(0x120B20), panel = c(0x1E1338), card = c(0x2A1B47), primary = c(0x7C3AED), onPrimary = Color.White,
    accent = c(0xC4B5FD), text = c(0xF8FAFC), muted = c(0xB4A9CF), ok = c(0x22C55E), warn = c(0xF59E0B), danger = c(0xF87171),
    outline = c(0x4B3578),
)

/** Deep navy with a cyan-blue accent: the bolder look, matched to the HX logo. */
val MidnightColors = AppColors(
    dark = true, bg = c(0x060B1C), panel = c(0x0A1230), card = c(0x0C1634), primary = c(0x38B6FF), onPrimary = c(0x060B1C),
    accent = c(0x6FB4FF), text = c(0xEAF3FF), muted = c(0x8FB0E6), ok = c(0x4ADE9A), warn = c(0xF59E0B), danger = c(0xFF7A7A),
    outline = c(0x1D3F8F),
)

fun colorsFor(name: String): AppColors = when (name) {
    "Midnight" -> MidnightColors
    "Light" -> LightColors
    "Ocean" -> OceanColors
    "Purple" -> PurpleColors
    else -> DarkColors
}

val LocalAppColors = staticCompositionLocalOf { DarkColors }

@Composable
fun HusnexaTheme(name: String, content: @Composable () -> Unit) {
    val a = colorsFor(name)
    val scheme = if (a.dark) {
        darkColorScheme(
            primary = a.primary, onPrimary = a.onPrimary, secondary = a.accent, background = a.bg, onBackground = a.text,
            surface = a.panel, onSurface = a.text, surfaceVariant = a.card, onSurfaceVariant = a.muted, outline = a.outline,
            error = a.danger, surfaceContainer = a.panel, surfaceContainerHigh = a.card, surfaceContainerHighest = a.card,
        )
    } else {
        lightColorScheme(
            primary = a.primary, onPrimary = a.onPrimary, secondary = a.accent, background = a.bg, onBackground = a.text,
            surface = a.panel, onSurface = a.text, surfaceVariant = a.card, onSurfaceVariant = a.muted, outline = a.outline,
            error = a.danger, surfaceContainer = a.panel, surfaceContainerHigh = a.card, surfaceContainerHighest = a.card,
        )
    }
    CompositionLocalProvider(LocalAppColors provides a) {
        MaterialTheme(colorScheme = scheme, content = content)
    }
}
