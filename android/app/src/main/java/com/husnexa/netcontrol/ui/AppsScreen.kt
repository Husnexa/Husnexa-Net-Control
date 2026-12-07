package com.husnexa.netcontrol.ui

import android.content.Context
import android.content.Intent
import android.provider.Settings
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.WifiTethering
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.graphics.drawable.toBitmap
import com.husnexa.netcontrol.MainViewModel
import com.husnexa.netcontrol.net.AppUsageRow
import com.husnexa.netcontrol.net.SpeedMonitor
import com.husnexa.netcontrol.net.UsageRange
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

private fun openHotspotSettings(context: Context) {
    val tether = Intent().setClassName("com.android.settings", "com.android.settings.TetherSettings")
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    val fallbacks = listOf(Intent(Settings.ACTION_WIRELESS_SETTINGS), Intent(Settings.ACTION_SETTINGS))
    for (i in listOf(tether) + fallbacks) {
        try {
            context.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            return
        } catch (_: Exception) {
        }
    }
}

@Composable
fun AppsScreen(vm: MainViewModel) {
    val a = LocalAppColors.current
    val context = LocalContext.current
    LaunchedEffect(vm.usageAccess) { vm.loadUsage() }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            ScreenTitle("Apps & Hotspot")
            Text("Which apps used your data, and your phone's hotspot", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
        }
        item {
            AppCard {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Filled.WifiTethering, null, tint = a.accent)
                        Spacer(Modifier.width(10.dp))
                        Text("Phone hotspot", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                    }
                    Text(
                        "Share this phone's internet with other devices. Opens the system hotspot settings.",
                        fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Button(onClick = { openHotspotSettings(context) }) { Text("Open Hotspot Settings") }
                }
            }
        }
        if (!vm.usageAccess) {
            item {
                AppCard {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text("Usage access needed", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                        Text(
                            "To list which apps used data, Android needs your permission \"Usage access\". The numbers stay on this phone.",
                            fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Button(onClick = {
                            context.startActivity(Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                        }) { Text("Allow Usage Access") }
                    }
                }
            }
        } else {
            item {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    for (r in UsageRange.entries) {
                        FilterChip(colors = chipColors(), selected = vm.usageRange == r, onClick = { vm.loadUsage(r) }, label = { Text(r.label) })
                    }
                }
            }
            if (vm.usageLoading) {
                item { CircularProgressIndicator(Modifier.padding(8.dp)) }
            } else if (vm.usageRows.isEmpty()) {
                item { Text("No app data usage recorded for this period.", color = MaterialTheme.colorScheme.onSurfaceVariant) }
            } else {
                val top = vm.usageRows.first().total.coerceAtLeast(1)
                items(vm.usageRows.take(60), key = { it.packageName }) { row -> UsageRowCard(row, top) }
            }
        }
        item { Signature() }
    }
}

@Composable
private fun UsageRowCard(row: AppUsageRow, top: Long) {
    val a = LocalAppColors.current
    val context = LocalContext.current
    val icon by produceState<ImageBitmap?>(null, row.packageName) {
        value = withContext(Dispatchers.IO) {
            runCatching { context.packageManager.getApplicationIcon(row.packageName).toBitmap(96, 96).asImageBitmap() }.getOrNull()
        }
    }
    AppCard {
        Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            icon?.let { Image(it, contentDescription = null, modifier = Modifier.size(40.dp)) } ?: Spacer(Modifier.size(40.dp))
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(row.label, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(
                    "Wi-Fi ${SpeedMonitor.formatBytes(row.wifiBytes)}  •  Mobile ${SpeedMonitor.formatBytes(row.mobileBytes)}",
                    fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                androidx.compose.material3.LinearProgressIndicator(
                    progress = { row.total.toFloat() / top },
                    modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
                    color = a.accent, trackColor = a.outline,
                )
            }
            Spacer(Modifier.width(12.dp))
            Text(SpeedMonitor.formatBytes(row.total), fontWeight = FontWeight.Bold, color = a.accent)
        }
    }
}
