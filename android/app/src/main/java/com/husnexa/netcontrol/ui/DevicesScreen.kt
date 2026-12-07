package com.husnexa.netcontrol.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.husnexa.netcontrol.DeviceRow
import com.husnexa.netcontrol.MainViewModel

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun DevicesScreen(vm: MainViewModel, onCopy: (String) -> Unit) {
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            ScreenTitle("Connected Devices")
            Text("Names, MAC & vendor of everything on your Wi-Fi", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
        }
        item {
            AppCard {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Button(onClick = { vm.scan() }, enabled = !vm.scanning, modifier = Modifier.weight(1f)) {
                            Icon(Icons.Filled.Search, null, Modifier.size(18.dp))
                            Spacer(Modifier.width(8.dp))
                            Text(if (vm.scanning) "Scanning..." else "Scan Network")
                        }
                        Spacer(Modifier.width(14.dp))
                        // One toggleable row so a screen reader says "Auto-scan (30s), switch, on/off".
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier.toggleable(
                                value = vm.autoScan, role = Role.Switch, onValueChange = { vm.chooseAutoScan(it) },
                            ),
                        ) {
                            Text("Auto-scan (30s)", fontSize = 12.sp)
                            Spacer(Modifier.width(6.dp))
                            Switch(checked = vm.autoScan, onCheckedChange = null)
                        }
                    }
                    if (vm.scanning) LinearProgressIndicator(progress = { vm.scanProgress }, modifier = Modifier.fillMaxWidth())
                    Text(vm.scanStatus, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        if (vm.deviceRows.isEmpty() && !vm.scanning) {
            item { Text("No devices found yet. Tap 'Scan Network' to discover devices.", color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
        items(vm.deviceRows, key = { it.ip }) { row -> DeviceRowCard(row, vm, onCopy) }
        item { Signature() }
    }

    vm.renameTarget?.let { row ->
        var text by remember(row.key) { mutableStateOf(row.name) }
        AlertDialog(
            onDismissRequest = { vm.renameTarget = null },
            title = { Text("Rename device") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("Nickname for ${row.ip}${if (row.mac.isNotEmpty()) " (${row.mac})" else ""}:")
                    OutlinedTextField(
                        value = text, onValueChange = { text = it }, singleLine = true,
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                    )
                }
            },
            confirmButton = { TextButton(colors = accentText(), onClick = { vm.rename(row, text); vm.renameTarget = null }) { Text("Save") } },
            dismissButton = { TextButton(colors = accentText(), onClick = { vm.renameTarget = null }) { Text("Cancel") } },
        )
    }
}

/** False for empty text and for the lone "-" placeholders the scanner uses for "unknown". */
private fun String.isMeaningful() = isNotBlank() && trim() != "-"

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DeviceRowCard(row: DeviceRow, vm: MainViewModel, onCopy: (String) -> Unit) {
    val a = LocalAppColors.current
    val roleColor: Color = when (row.role) {
        "Router" -> a.accent
        "This phone" -> a.ok
        else -> a.muted
    }
    val trustColor = when (row.trust) {
        "Trusted" -> a.ok
        "Blocked-Note" -> a.danger
        else -> a.warn
    }
    AppCard {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                // The role tag is skipped when it would only repeat the name ("Router" next to "Router").
                if (!row.name.equals(row.role, ignoreCase = true)) Tag(row.role, roleColor)
                Text(row.name, fontSize = 16.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f, fill = false))
            }
            val vendor = row.vendor.takeIf { it.isMeaningful() }
            val details = listOfNotNull(vendor, if (row.randomized) "private address" else null).joinToString("  •  ")
            if (details.isNotEmpty()) {
                Text(details, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            // No MAC: the status card above already explains why, so the card stays quiet.
            if (row.mac.isNotEmpty()) {
                Text("MAC: ${row.mac}", fontSize = 12.sp, color = a.accent, fontFamily = FontFamily.Monospace)
            }
            val net = row.hostname.takeIf { it.isMeaningful() }
            Text(listOfNotNull("IP: ${row.ip}", net?.let { "Net name: $it" }).joinToString("  •  "), fontSize = 12.sp, color = a.accent)
            Spacer(Modifier.size(6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Button(
                    onClick = { vm.cycleTrust(row) },
                    colors = ButtonDefaults.buttonColors(containerColor = trustColor, contentColor = onFill(trustColor)),
                    contentPadding = PaddingValues(horizontal = 14.dp),
                    modifier = Modifier.semantics { contentDescription = "Trust level: ${row.trust}. Tap to change." },
                ) { Text("Trust: ${row.trust}", fontWeight = FontWeight.Bold, fontSize = 13.sp) }
                TextButton(colors = accentText(), onClick = { vm.renameTarget = row }) {
                    Icon(Icons.Filled.Edit, null, Modifier.size(16.dp)); Spacer(Modifier.width(6.dp)); Text("Rename")
                }
                if (row.mac.isNotEmpty()) {
                    TextButton(colors = accentText(), onClick = { onCopy(row.mac) }) {
                        Icon(Icons.Filled.ContentCopy, null, Modifier.size(16.dp)); Spacer(Modifier.width(6.dp)); Text("Copy MAC")
                    }
                }
            }
        }
    }
}
