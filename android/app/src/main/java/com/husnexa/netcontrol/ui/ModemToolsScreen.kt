package com.husnexa.netcontrol.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.Switch
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.RestartAlt
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.husnexa.netcontrol.MainViewModel
import com.husnexa.netcontrol.MainViewModel.SpeedTestState
import com.husnexa.netcontrol.router.WifiNetwork

// ---------------------------------------------------------------- Wi-Fi

fun LazyListScope.wifiSection(vm: MainViewModel, onAskName: (WifiNetwork) -> Unit, onAskPassword: (WifiNetwork) -> Unit, onRadio: (WifiNetwork, Boolean) -> Unit) {
    item {
        val a = LocalAppColors.current
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(
                "The Wi-Fi names this modem broadcasts.", color = MaterialTheme.colorScheme.onSurfaceVariant,
                fontSize = 13.sp, modifier = Modifier.weight(1f),
            )
            FilledTonalButton(onClick = { vm.loadWifi() }, enabled = !vm.wifiBusy, colors = tonalColors()) {
                if (vm.wifiBusy) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp, color = a.accent)
                else Icon(Icons.Filled.Refresh, null, Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp)); Text(if (vm.wifiList.isEmpty()) "Load" else "Reload")
            }
        }
        vm.wifiNote?.let {
            Text(it.text, color = kindColor(it.kind), fontSize = 13.sp, modifier = Modifier.padding(top = 8.dp))
        }
    }
    items(vm.wifiList.size, key = { vm.wifiList[it].index }) { i ->
        WifiCard(vm.wifiList[i], vm.wifiBusy, onAskName, onAskPassword, onRadio)
    }
}

@Composable
private fun WifiCard(net: WifiNetwork, busy: Boolean, onAskName: (WifiNetwork) -> Unit, onAskPassword: (WifiNetwork) -> Unit, onRadio: (WifiNetwork, Boolean) -> Unit) {
    val a = LocalAppColors.current
    var show by remember(net.index) { mutableStateOf(false) }
    AppCard {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(net.ssid, fontSize = 18.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f, fill = false))
                Tag(net.band, a.accent)
                if (!net.enabled || !net.radioOn) Tag("OFF", a.warn)
            }
            Text("Security: ${net.security.ifEmpty { "unknown" }}", fontSize = 12.sp, color = a.accent)
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    if (net.password.isEmpty()) "Password: not readable"
                    else "Password: " + if (show) net.password else "•".repeat(minOf(net.password.length, 12)),
                    fontFamily = FontFamily.Monospace, fontSize = 14.sp, modifier = Modifier.weight(1f),
                )
                if (net.password.isNotEmpty()) IconButton(onClick = { show = !show }) {
                    Icon(
                        if (show) Icons.Filled.VisibilityOff else Icons.Filled.Visibility,
                        contentDescription = if (show) "Hide the Wi-Fi password" else "Show the Wi-Fi password",
                    )
                }
            }
            Row(
                Modifier.fillMaxWidth().toggleable(value = net.radioOn, enabled = !busy, role = Role.Switch, onValueChange = { onRadio(net, it) }),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("Wi-Fi ${net.band} on", modifier = Modifier.weight(1f), fontSize = 14.sp)
                Switch(checked = net.radioOn, onCheckedChange = null, enabled = !busy)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 4.dp)) {
                FilledTonalButton(onClick = { onAskName(net) }, enabled = !busy, colors = tonalColors()) {
                    Icon(Icons.Filled.Edit, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Name")
                }
                FilledTonalButton(onClick = { onAskPassword(net) }, enabled = !busy, colors = tonalColors()) {
                    Icon(Icons.Filled.Lock, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Password")
                }
            }
        }
    }
}

@Composable
fun WifiNameDialog(net: WifiNetwork, onApply: (String) -> Unit, onDismiss: () -> Unit) {
    var text by remember(net.index) { mutableStateOf(net.ssid) }
    val bytes = text.toByteArray(Charsets.UTF_8).size
    val valid = bytes in 1..32 && text != net.ssid
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Wi-Fi name (${net.band})") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Every device on this Wi-Fi disconnects for a moment and has to join the new name again.")
                OutlinedTextField(
                    value = text, onValueChange = { text = it }, singleLine = true, label = { Text("New name") },
                    isError = bytes > 32, supportingText = { if (bytes > 32) Text("At most 32 bytes") },
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                )
            }
        },
        confirmButton = { TextButton(colors = accentText(), enabled = valid, onClick = { onApply(text); onDismiss() }) { Text("Change") } },
        dismissButton = { TextButton(colors = accentText(), onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
fun WifiPasswordDialog(net: WifiNetwork, onApply: (String) -> Unit, onDismiss: () -> Unit) {
    var pw by remember(net.index) { mutableStateOf("") }
    var again by remember(net.index) { mutableStateOf("") }
    var show by remember(net.index) { mutableStateOf(false) }
    val bytes = pw.toByteArray(Charsets.UTF_8).size
    val asciiOnly = pw.all { it.code in 0x20..0x7e }
    val error = when {
        pw.isEmpty() -> null
        bytes < 8 -> "At least 8 characters"
        bytes > 63 -> "At most 63 characters"
        !asciiOnly -> "English letters, digits and symbols only"
        else -> null
    }
    val valid = pw.isNotEmpty() && error == null && pw == again
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Wi-Fi password (${net.band})") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    "${net.ssid}: every device, this phone included, is disconnected and must join again with the new password.",
                )
                OutlinedTextField(
                    value = pw, onValueChange = { pw = it }, singleLine = true, label = { Text("New password") },
                    isError = error != null, supportingText = { error?.let { Text(it) } },
                    visualTransformation = if (show) VisualTransformation.None else PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Next),
                    trailingIcon = {
                        IconButton(onClick = { show = !show }) {
                            Icon(if (show) Icons.Filled.VisibilityOff else Icons.Filled.Visibility, if (show) "Hide" else "Show")
                        }
                    },
                )
                OutlinedTextField(
                    value = again, onValueChange = { again = it }, singleLine = true, label = { Text("Repeat it") },
                    isError = again.isNotEmpty() && again != pw, supportingText = { if (again.isNotEmpty() && again != pw) Text("Does not match") },
                    visualTransformation = if (show) VisualTransformation.None else PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
                )
            }
        },
        confirmButton = { TextButton(colors = accentText(), enabled = valid, onClick = { onApply(pw); onDismiss() }) { Text("Change") } },
        dismissButton = { TextButton(colors = accentText(), onClick = onDismiss) { Text("Cancel") } },
    )
}

// ---------------------------------------------------------------- speed test

fun LazyListScope.speedTestSection(vm: MainViewModel) {
    item {
        val a = LocalAppColors.current
        val st = vm.speedTest
        val running = st is SpeedTestState.Running
        AppCard {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                val (now, peak, label) = when (st) {
                    is SpeedTestState.Running -> Triple(st.nowMbps, maxOf(st.nowMbps, st.downMbps ?: 0.0), st.phase)
                    is SpeedTestState.Done -> Triple(st.downMbps, st.downMbps, "Download")
                    else -> Triple(0.0, 0.0, "Download")
                }
                SpeedGauge(currentBps = now * 1_000_000, peakBps = peak * 1_000_000, label = label)
                when (st) {
                    is SpeedTestState.Running -> Text(
                        if (st.phase == "Starting") "Starting the test on the modem..." else "Testing ${st.phase.lowercase()}...",
                        color = a.accent, fontSize = 14.sp,
                    )
                    is SpeedTestState.Done -> Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceEvenly) {
                        ResultStat("Download", st.downMbps)
                        ResultStat("Upload", st.upMbps)
                    }
                    is SpeedTestState.Failed -> Text(st.message, color = a.danger, fontSize = 13.sp)
                    SpeedTestState.Idle -> Text("Measures the modem's own internet line, not this phone's Wi-Fi.", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
                }
                Spacer(Modifier.height(2.dp))
                Button(onClick = { vm.startSpeedTest() }, enabled = !running, modifier = Modifier.fillMaxWidth().height(48.dp)) {
                    if (running) {
                        CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = a.onPrimary)
                        Spacer(Modifier.width(10.dp)); Text("Testing...")
                    } else {
                        Icon(Icons.Filled.PlayArrow, null); Spacer(Modifier.width(8.dp))
                        Text(if (st is SpeedTestState.Done || st is SpeedTestState.Failed) "Test again" else "Start test")
                    }
                }
            }
        }
    }
}

@Composable
private fun ResultStat(label: String, mbps: Double?) {
    val a = LocalAppColors.current
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Text(label, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(if (mbps == null) "-" else "%.2f".format(java.util.Locale.US, mbps), fontSize = 26.sp, fontWeight = FontWeight.Bold, color = a.primary)
        Text("Mbps", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

// ---------------------------------------------------------------- modem: restart + login password

fun LazyListScope.modemSection(vm: MainViewModel, onAsk: () -> Unit, onRestart: () -> Unit) {
    item {
        AppCard {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Restart modem", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                Text(
                    "Fixes most slow or stuck connections. The internet and Wi-Fi are gone for about 2 minutes.",
                    color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp,
                )
                FilledTonalButton(onClick = onRestart, enabled = !vm.restartBusy, colors = tonalColors()) {
                    if (vm.restartBusy) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
                    else Icon(Icons.Filled.RestartAlt, null, Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp)); Text("Restart")
                }
            }
        }
    }
    item {
        AppCard {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Modem login password", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                Text(
                    "This is the password you type to log in here and on the modem's web page. " +
                        "Change it if it is still the default one on the modem's sticker.",
                    color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp,
                )
                vm.passwordNote?.let { Text(it.text, color = kindColor(it.kind), fontSize = 13.sp) }
                FilledTonalButton(onClick = onAsk, enabled = !vm.passwordBusy, colors = tonalColors()) {
                    if (vm.passwordBusy) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
                    else Icon(Icons.Filled.Lock, null, Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp)); Text("Change password")
                }
            }
        }
    }
}

@Composable
fun ModemPasswordDialog(onApply: (old: String, new: String) -> Unit, onDismiss: () -> Unit) {
    var old by remember { mutableStateOf("") }
    var pw by remember { mutableStateOf("") }
    var again by remember { mutableStateOf("") }
    var show by remember { mutableStateOf(false) }
    val bytes = pw.toByteArray(Charsets.UTF_8).size
    val error = when {
        pw.isEmpty() -> null
        bytes < 8 -> "At least 8 characters"
        bytes > 32 -> "At most 32 characters"
        pw.any { it.code !in 0x21..0x7e } -> "English letters, digits and symbols, no spaces"
        !pw.any { it.isLetter() } || !pw.any { it.isDigit() } || pw.all { it.isLetterOrDigit() } -> "Needs a letter, a digit and a symbol like @ or #"
        else -> null
    }
    val valid = old.isNotEmpty() && pw.isNotEmpty() && error == null && pw == again
    val hide: VisualTransformation = if (show) VisualTransformation.None else PasswordVisualTransformation()
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Change modem password") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("After the change the modem logs you out. Write the new password down first: you need it to log in again.")
                OutlinedTextField(
                    value = old, onValueChange = { old = it }, singleLine = true, label = { Text("Current password") },
                    visualTransformation = hide,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Next),
                )
                OutlinedTextField(
                    value = pw, onValueChange = { pw = it }, singleLine = true, label = { Text("New password") },
                    isError = error != null, supportingText = { error?.let { Text(it) } },
                    visualTransformation = hide,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Next),
                    trailingIcon = {
                        IconButton(onClick = { show = !show }) {
                            Icon(if (show) Icons.Filled.VisibilityOff else Icons.Filled.Visibility, if (show) "Hide" else "Show")
                        }
                    },
                )
                OutlinedTextField(
                    value = again, onValueChange = { again = it }, singleLine = true, label = { Text("Repeat the new password") },
                    isError = again.isNotEmpty() && again != pw, supportingText = { if (again.isNotEmpty() && again != pw) Text("Does not match") },
                    visualTransformation = hide,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
                )
            }
        },
        confirmButton = { TextButton(colors = accentText(), enabled = valid, onClick = { onApply(old, pw); onDismiss() }) { Text("Change") } },
        dismissButton = { TextButton(colors = accentText(), onClick = onDismiss) { Text("Cancel") } },
    )
}
