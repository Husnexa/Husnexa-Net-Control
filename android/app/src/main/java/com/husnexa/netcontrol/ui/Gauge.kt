package com.husnexa.netcontrol.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.husnexa.netcontrol.net.SpeedMonitor
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

private val GAUGE_STEPS_MBPS = doubleArrayOf(5.0, 10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0)

/** The dial's top end: the smallest round step that holds the fastest speed seen, so the needle never pins at the end. */
fun gaugeMaxBps(peakBps: Double): Double {
    val peakMbps = peakBps / 1e6
    val step = GAUGE_STEPS_MBPS.firstOrNull { it >= peakMbps } ?: GAUGE_STEPS_MBPS.last()
    return step * 1e6
}

/** Half-circle speed dial: a soft halo, a track with tick marks, the progress arc and a knob at its end. */
@Composable
fun SpeedGauge(currentBps: Double, peakBps: Double, label: String, modifier: Modifier = Modifier) {
    val a = LocalAppColors.current
    val max = gaugeMaxBps(maxOf(peakBps, currentBps))
    val fraction = (currentBps / max).coerceIn(0.0, 1.0).toFloat()
    val text = SpeedMonitor.format(currentBps)
    val number = text.substringBefore(' ')
    val unit = text.substringAfter(' ', "")
    val maxText = "${(max / 1e6).toInt()} Mbps"

    Box(
        modifier = modifier.fillMaxWidth().aspectRatio(1.7f)
            .semantics(mergeDescendants = true) { contentDescription = "$label speed $text, dial scale up to $maxText" },
    ) {
        Canvas(Modifier.fillMaxWidth().aspectRatio(1.7f).clearAndSetSemantics { }) {
            val stroke = size.width * 0.04f
            val radius = size.width * 0.40f
            val center = Offset(size.width / 2f, size.height * 0.80f)
            val topLeft = Offset(center.x - radius, center.y - radius)
            val arcSize = Size(radius * 2, radius * 2)

            // soft halo behind the number (flat circles, no blur)
            for ((scale, alpha) in listOf(0.78f to 0.07f, 0.58f to 0.09f)) {
                val r = radius * scale
                drawArc(a.primary.copy(alpha = alpha), 180f, 180f, true, Offset(center.x - r, center.y - r), Size(r * 2, r * 2))
            }

            // tick marks around the track
            val ticks = 30
            for (i in 0..ticks) {
                val ang = PI + PI * i / ticks
                val long = i % 5 == 0
                val r1 = radius + stroke * 1.1f
                val r2 = r1 + stroke * (if (long) 0.9f else 0.5f)
                drawLine(
                    a.muted.copy(alpha = if (long) 0.8f else 0.45f),
                    Offset(center.x + (r1 * cos(ang)).toFloat(), center.y + (r1 * sin(ang)).toFloat()),
                    Offset(center.x + (r2 * cos(ang)).toFloat(), center.y + (r2 * sin(ang)).toFloat()),
                    strokeWidth = if (long) 3f else 2f,
                )
            }

            drawArc(a.outline, 180f, 180f, false, topLeft, arcSize, style = Stroke(stroke, cap = StrokeCap.Round))
            if (fraction > 0f) {
                drawArc(a.primary, 180f, 180f * fraction, false, topLeft, arcSize, style = Stroke(stroke, cap = StrokeCap.Round))
                val ang = PI + PI * fraction
                drawCircle(
                    Color.White, stroke * 0.7f,
                    Offset(center.x + (radius * cos(ang)).toFloat(), center.y + (radius * sin(ang)).toFloat()),
                )
            }
        }
        Column(Modifier.align(Alignment.BottomCenter).padding(bottom = 4.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(number, fontSize = 40.sp, fontWeight = FontWeight.Bold, color = a.text)
            Text(unit, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Text("0", fontSize = 11.sp, color = a.muted, modifier = Modifier.align(Alignment.BottomStart).padding(start = 12.dp))
        Text(maxText, fontSize = 11.sp, color = a.muted, modifier = Modifier.align(Alignment.BottomEnd).padding(end = 4.dp))
    }
}

/** The product's own router, drawn: two antennas, signal arcs and a body with status lights. */
@Composable
fun RouterHero(modifier: Modifier = Modifier) {
    val a = LocalAppColors.current
    Canvas(modifier.fillMaxWidth().aspectRatio(2.3f).semantics { contentDescription = "Router" }) {
        val w = size.width
        val h = size.height
        val cx = w / 2f
        // halo
        for ((r, alpha) in listOf(h * 0.55f to 0.07f, h * 0.40f to 0.09f)) {
            drawArc(a.primary.copy(alpha = alpha), 180f, 180f, true, Offset(cx - r, h * 0.82f - r), Size(r * 2, r * 2))
        }
        val sw = h * 0.045f
        // antennas
        drawLine(a.accent, Offset(cx - w * 0.17f, h * 0.68f), Offset(cx - w * 0.23f, h * 0.18f), strokeWidth = sw, cap = StrokeCap.Round)
        drawLine(a.accent, Offset(cx + w * 0.17f, h * 0.68f), Offset(cx + w * 0.23f, h * 0.18f), strokeWidth = sw, cap = StrokeCap.Round)
        // signal arcs
        for ((i, r) in listOf(h * 0.30f, h * 0.20f).withIndex()) {
            drawArc(
                a.primary, 225f, 90f, false, Offset(cx - r, h * 0.64f - r), Size(r * 2, r * 2),
                style = Stroke(sw * (1f - i * 0.1f), cap = StrokeCap.Round),
            )
        }
        drawCircle(a.primary, sw * 0.9f, Offset(cx, h * 0.66f))
        // body
        val bodyTop = h * 0.70f
        drawRoundRect(
            a.outline, Offset(cx - w * 0.30f, bodyTop), Size(w * 0.60f, h * 0.24f),
            androidx.compose.ui.geometry.CornerRadius(h * 0.08f),
        )
        drawRoundRect(
            a.accent, Offset(cx - w * 0.30f, bodyTop), Size(w * 0.60f, h * 0.24f),
            androidx.compose.ui.geometry.CornerRadius(h * 0.08f), style = Stroke(sw * 0.5f),
        )
        for (i in 0..3) {
            drawCircle(
                if (i < 2) a.ok else a.primary, sw * 0.7f,
                Offset(cx - w * 0.15f + i * w * 0.10f, bodyTop + h * 0.12f),
            )
        }
    }
}
