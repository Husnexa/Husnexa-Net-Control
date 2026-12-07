package com.husnexa.netcontrol.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.husnexa.netcontrol.MainViewModel
import com.husnexa.netcontrol.net.SpeedMonitor
import com.husnexa.netcontrol.net.SpeedSample
import kotlinx.coroutines.delay

@Composable
fun SpeedScreen(vm: MainViewModel) {
    val a = LocalAppColors.current
    DisposableEffect(Unit) {
        SpeedMonitor.acquire()
        onDispose { SpeedMonitor.release() }
    }
    LaunchedEffect(Unit) {
        while (true) {
            vm.pingOnce()
            delay(3000)
        }
    }
    val st by SpeedMonitor.state.collectAsState()
    val w = vm.wifi

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            ScreenTitle("Live Speed & Stats")
            Text("This phone's traffic, updated every second", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
        }
        item {
            AppCard {
                Column(Modifier.padding(horizontal = 16.dp, vertical = 12.dp), horizontalAlignment = androidx.compose.ui.Alignment.CenterHorizontally) {
                    SpeedGauge(st.current.dlBps, st.peakDlBps, "Download")
                    Text("Download speed", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                BigStat("↓ Download", SpeedMonitor.format(st.current.dlBps), a.accent, Modifier.weight(1f))
                BigStat("↑ Upload", SpeedMonitor.format(st.current.ulBps), a.ok, Modifier.weight(1f))
            }
        }
        item {
            AppCard {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Last 60 seconds", fontWeight = FontWeight.Bold)
                    Graph(st.history, a.accent, a.ok, a.outline)
                    Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                        Text("— Download", color = a.accent, fontSize = 12.sp)
                        Text("— Upload", color = a.ok, fontSize = 12.sp)
                    }
                }
            }
        }
        item {
            AppCard {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                    Row(Modifier.fillMaxWidth()) {
                        LabeledValue("Peak download", SpeedMonitor.format(st.peakDlBps), Modifier.weight(1f))
                        LabeledValue("Peak upload", SpeedMonitor.format(st.peakUlBps), Modifier.weight(1f))
                    }
                    Row(Modifier.fillMaxWidth()) {
                        LabeledValue("Data used (this session)", SpeedMonitor.formatBytes(st.sessionBytes), Modifier.weight(1f))
                        LabeledValue("Wi-Fi link speed", if (w.linkSpeedMbps > 0) "${w.linkSpeedMbps} Mbps" else "-", Modifier.weight(1f))
                    }
                    Row(Modifier.fillMaxWidth()) {
                        PingValue("Internet ping", vm.inetPingMs, vm.pingKnown, Modifier.weight(1f))
                        PingValue("Router ping", vm.gatewayPingMs, vm.pingKnown && w.gatewayIp.isNotEmpty(), Modifier.weight(1f))
                    }
                    Row(Modifier.fillMaxWidth()) {
                        LabeledValue("Phone IP", w.localIp.ifEmpty { "Not on Wi-Fi" }, Modifier.weight(1f))
                        LabeledValue("Router IP", w.gatewayIp.ifEmpty { "-" }, Modifier.weight(1f))
                    }
                }
            }
        }
        item { Signature() }
    }
}

@Composable
private fun BigStat(label: String, value: String, color: Color, modifier: Modifier) {
    AppCard(modifier) {
        Column(Modifier.padding(16.dp)) {
            Text(label, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(
                value, fontSize = 22.sp, fontWeight = FontWeight.Bold, color = color,
                modifier = Modifier.semantics { contentDescription = "$label $value" },
            )
        }
    }
}

@Composable
private fun PingValue(label: String, ms: Double?, known: Boolean, modifier: Modifier) {
    val a = LocalAppColors.current
    val (text, color) = when {
        !known -> "..." to MaterialTheme.colorScheme.onSurface
        ms == null -> "No answer" to a.danger
        ms < 60 -> "%.0f ms".format(ms) to a.ok
        ms < 150 -> "%.0f ms".format(ms) to a.warn
        else -> "%.0f ms".format(ms) to a.danger
    }
    Column(modifier) {
        Text(label, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(text, fontSize = 18.sp, fontWeight = FontWeight.Bold, color = color)
    }
}

@Composable
private fun Graph(history: List<SpeedSample>, dl: Color, ul: Color, grid: Color) {
    val peak = maxOf(1_000_000.0, history.maxOfOrNull { maxOf(it.dlBps, it.ulBps) } ?: 0.0) * 1.15
    Canvas(
        Modifier.fillMaxWidth().height(150.dp).padding(vertical = 4.dp)
            .semantics { contentDescription = "Speed graph, scale up to ${SpeedMonitor.format(peak)}" },
    ) {
        for (i in 1..3) {
            val y = size.height * i / 4
            drawLine(grid.copy(alpha = 0.5f), Offset(0f, y), Offset(size.width, y), strokeWidth = 1f)
        }
        fun line(values: List<Double>, color: Color) {
            if (values.size < 2) return
            val step = size.width / 59f
            val path = Path()
            values.forEachIndexed { i, v ->
                val x = size.width - (values.size - 1 - i) * step
                val y = size.height - (v / peak * size.height).toFloat()
                if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
            }
            drawPath(path, color, style = Stroke(width = 4f, cap = StrokeCap.Round, join = StrokeJoin.Round))
        }
        line(history.map { it.dlBps }, dl)
        line(history.map { it.ulBps }, ul)
    }
}
