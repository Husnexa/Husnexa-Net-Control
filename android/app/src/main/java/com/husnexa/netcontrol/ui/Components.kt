package com.husnexa.netcontrol.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.ButtonColors
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.SelectableChipColors
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.husnexa.netcontrol.Kind
import com.husnexa.netcontrol.R

@Composable
fun kindColor(kind: Kind): Color {
    val a = LocalAppColors.current
    return when (kind) {
        Kind.Info -> a.accent
        Kind.Ok -> a.ok
        Kind.Warn -> a.warn
        Kind.Error -> a.danger
    }
}

/** A rounded card on the list background, like the cards of the desktop app. */
@Composable
fun AppCard(modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    val a = LocalAppColors.current
    Card(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = a.card, contentColor = a.text),
        border = BorderStroke(1.dp, a.outline.copy(alpha = if (a.dark) 0.45f else 0.8f)),
    ) { content() }
}

/** Small text tag such as ACTIVE / BLOCKED. The word carries the meaning, the colour only backs it up. */
@Composable
fun Tag(text: String, color: Color, modifier: Modifier = Modifier) {
    Surface(
        modifier = modifier,
        shape = RoundedCornerShape(6.dp),
        color = color.copy(alpha = 0.16f),
        border = BorderStroke(1.dp, color.copy(alpha = 0.55f)),
    ) {
        Text(
            text, color = color, fontSize = 11.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.4.sp,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
        )
    }
}

@Composable
fun ScreenTitle(text: String, modifier: Modifier = Modifier) {
    Text(text, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, modifier = modifier)
}

/** Small HX logo at the end of every tab. */
@Composable
fun Signature(modifier: Modifier = Modifier) {
    Row(
        modifier = modifier.fillMaxWidth().padding(PaddingValues(top = 12.dp, bottom = 8.dp)),
        horizontalArrangement = Arrangement.Center,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Image(
            painter = painterResource(R.drawable.hx_logo), contentDescription = "HX logo",
            modifier = Modifier.height(22.dp), contentScale = ContentScale.Fit,
        )
    }
}

@Composable
fun LabeledValue(label: String, value: String, modifier: Modifier = Modifier) {
    Column(modifier) {
        Text(label, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, fontSize = 18.sp, fontWeight = FontWeight.Bold)
    }
}

/** Text colour for a solid status fill: dark on light fills (mint, amber), white on dark ones (red, deep green). */
fun onFill(fill: Color): Color = if (fill.luminance() > 0.35f) Color(0xFF07101F) else Color.White

/** Text buttons in the accent colour: the brand blue is too dark for text on the dark themes. */
@Composable
fun accentText(): ButtonColors = ButtonDefaults.textButtonColors(contentColor = LocalAppColors.current.accent)

/** Quiet secondary button (Refresh, Speed Limit ...) that follows the theme. */
@Composable
fun tonalColors(): ButtonColors {
    val a = LocalAppColors.current
    return ButtonDefaults.filledTonalButtonColors(containerColor = a.outline, contentColor = a.text)
}

@Composable
fun chipColors(): SelectableChipColors {
    val a = LocalAppColors.current
    return FilterChipDefaults.filterChipColors(selectedContainerColor = a.primary, selectedLabelColor = a.onPrimary)
}