package com.husnexa.netcontrol.ui

import androidx.compose.foundation.Image
import androidx.compose.material3.FilterChip
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableIntStateOf
import com.husnexa.netcontrol.router.WifiNetwork
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Login
import androidx.compose.material.icons.automirrored.filled.Logout
import androidx.compose.material.icons.filled.Block
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.RestartAlt
import androidx.compose.material.icons.filled.Speed
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusDirection
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.husnexa.netcontrol.MainViewModel
import com.husnexa.netcontrol.R
import com.husnexa.netcontrol.router.RouterDevice

fun fmtKbps(kbps: Int): String = if (kbps >= 1024) "${fmtNumber(kbps / 1024.0)} Mbps" else "$kbps Kbps"

/** 2.0 -> "2", 2.5 -> "2.5", 0.333 -> "0.33" (never "2.00000"). */
fun fmtNumber(v: Double): String =
    if (v == Math.floor(v)) v.toLong().toString() else "%.2f".format(java.util.Locale.US, v).trimEnd('0').trimEnd('.')

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun RouterScreen(vm: MainViewModel) {
    val a = LocalAppColors.current
    val bigText = androidx.compose.ui.platform.LocalDensity.current.fontScale > 1.3f
    val focus = LocalFocusManager.current
    var showPass by rememberSaveable { mutableStateOf(false) }
    var section by rememberSaveable { mutableIntStateOf(0) }
    var nameFor by remember { mutableStateOf<WifiNetwork?>(null) }
    var passFor by remember { mutableStateOf<WifiNetwork?>(null) }
    var modemPassDialog by remember { mutableStateOf(false) }
    var restartDialog by remember { mutableStateOf(false) }
    var radioOffFor by remember { mutableStateOf<WifiNetwork?>(null) }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            ScreenTitle("Router Control")
            Text("Names, Block & Speed Limit", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
        }

        // The drawing only on the Devices list; the other sections need the room for their own controls.
        if (vm.loggedIn && section == 0) item { RouterHero() }

        item {
            AppCard {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    // Logged in: the login form goes away and only a slim "connected" bar stays.
                    if (vm.loggedIn) {
                        Text("Connected to ${vm.routerUrl}", fontWeight = FontWeight.Bold, color = a.ok, fontSize = 14.sp)
                    }
                    if (!vm.loggedIn) OutlinedTextField(
                        value = vm.routerUrl, onValueChange = { vm.routerUrl = it },
                        label = { Text("Modem address") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Next),
                        keyboardActions = KeyboardActions(onNext = { focus.moveFocus(FocusDirection.Down) }),
                    )
                    if (!vm.loggedIn) OutlinedTextField(
                        value = vm.routerUser, onValueChange = { vm.routerUser = it },
                        label = { Text("Username") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
                        keyboardActions = KeyboardActions(onNext = { focus.moveFocus(FocusDirection.Down) }),
                    )
                    if (!vm.loggedIn) OutlinedTextField(
                        value = vm.routerPass, onValueChange = { vm.routerPass = it },
                        label = { Text("Router password") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                        visualTransformation = if (showPass) VisualTransformation.None else PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
                        keyboardActions = KeyboardActions(onDone = { focus.clearFocus(); vm.connect() }),
                        trailingIcon = {
                            IconButton(onClick = { showPass = !showPass }) {
                                Icon(
                                    if (showPass) Icons.Filled.VisibilityOff else Icons.Filled.Visibility,
                                    contentDescription = if (showPass) "Hide password" else "Show password",
                                )
                            }
                        },
                    )
                    if (!vm.loggedIn) Button(
                        onClick = { focus.clearFocus(); vm.connect() },
                        enabled = !vm.loginBusy,
                        modifier = Modifier.fillMaxWidth().height(48.dp),
                    ) {
                        if (vm.loginBusy) {
                            CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = a.onPrimary)
                            Spacer(Modifier.width(10.dp))
                            Text("Logging in...")
                        } else {
                            Icon(Icons.AutoMirrored.Filled.Login, null)
                            Spacer(Modifier.width(8.dp))
                            Text("Login & Load")
                        }
                    }
                    if (vm.loggedIn) Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                        FilledTonalButton(
                            onClick = { vm.refresh() }, enabled = vm.loggedIn && !vm.actionBusy,
                            modifier = Modifier.weight(1f), colors = tonalColors(),
                        ) { if (!bigText) { Icon(Icons.Filled.Refresh, null); Spacer(Modifier.width(6.dp)) }; Text("Refresh", maxLines = 1, softWrap = false) }
                        OutlinedButton(
                            onClick = { vm.logout() }, enabled = vm.loggedIn,
                            modifier = Modifier.weight(1f),
                            colors = ButtonDefaults.outlinedButtonColors(contentColor = a.danger),
                        ) { if (!bigText) { Icon(Icons.AutoMirrored.Filled.Logout, null); Spacer(Modifier.width(6.dp)) }; Text("Logout", maxLines = 1, softWrap = false) }
                    }
                    Text(
                        vm.routerStatus.text, color = kindColor(vm.routerStatus.kind), fontSize = 13.sp,
                        modifier = Modifier.semantics { contentDescription = "Status: ${vm.routerStatus.text}" },
                    )
                }
            }
        }

        if (!vm.loggedIn) {
            item {
                Column(Modifier.fillMaxWidth().padding(vertical = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Image(painterResource(R.drawable.app_logo), contentDescription = "Husnexa Net Control logo", modifier = Modifier.height(150.dp))
                    Text(
                        "Log in to the modem to see every device with its real name.",
                        color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp,
                        modifier = Modifier.padding(top = 8.dp),
                    )
                }
            }
        } else {
            item {
                // Wraps instead of scrolling sideways, so every section stays visible at any text size.
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    listOf("Devices", "Wi-Fi", "Speed test", "Parental", "Modem").forEachIndexed { i, label ->
                        FilterChip(selected = section == i, onClick = { section = i }, label = { Text(label) }, colors = chipColors())
                    }
                }
            }
            when (section) {
                0 -> if (vm.routerDevices.isEmpty()) {
                    item { Text("No devices returned by router.", color = MaterialTheme.colorScheme.onSurfaceVariant) }
                } else {
                    items(vm.routerDevices, key = { it.mac }) { dev -> DeviceCard(dev, vm) }
                }
                1 -> wifiSection(vm, onAskName = { nameFor = it }, onAskPassword = { passFor = it }, onRadio = { net, on -> if (on) vm.setWifiRadio(net, true) else radioOffFor = net })
                2 -> speedTestSection(vm)
                3 -> item { ParentalPanel(vm) }
                else -> modemSection(vm, onAsk = { modemPassDialog = true }, onRestart = { restartDialog = true })
            }
        }
    }

    LaunchedEffect(section, vm.loggedIn) {
        if (vm.loggedIn && section == 1 && vm.wifiList.isEmpty()) vm.loadWifi()
    }
    nameFor?.let { net -> WifiNameDialog(net, onApply = { vm.changeWifiName(net, it) }, onDismiss = { nameFor = null }) }
    passFor?.let { net -> WifiPasswordDialog(net, onApply = { vm.changeWifiPassword(net, it) }, onDismiss = { passFor = null }) }
    radioOffFor?.let { net ->
        AlertDialog(
            onDismissRequest = { radioOffFor = null },
            title = { Text("Switch off ${net.band} Wi-Fi?") },
            text = { Text("Every device on the ${net.band} Wi-Fi loses its connection, this phone too if it is on it. You can switch it back on from the modem's own page or by cable.") },
            confirmButton = { TextButton(colors = accentText(), onClick = { vm.setWifiRadio(net, false); radioOffFor = null }) { Text("Switch off", color = a.danger) } },
            dismissButton = { TextButton(colors = accentText(), onClick = { radioOffFor = null }) { Text("Cancel") } },
        )
    }
    if (restartDialog) {
        AlertDialog(
            onDismissRequest = { restartDialog = false },
            title = { Text("Restart the modem?") },
            text = { Text("The internet and Wi-Fi are gone for about 2 minutes and every device reconnects by itself. You will have to log in here again.") },
            confirmButton = { TextButton(colors = accentText(), onClick = { vm.restartModem(); restartDialog = false }) { Text("Restart", color = a.danger) } },
            dismissButton = { TextButton(colors = accentText(), onClick = { restartDialog = false }) { Text("Cancel") } },
        )
    }
    if (modemPassDialog) ModemPasswordDialog(onApply = { old, new -> vm.changeModemPassword(old, new) }, onDismiss = { modemPassDialog = false })

    // ---- dialogs ----
    vm.limitTarget?.let { dev -> LimitDialog(dev, vm) }
    vm.blockOwnConfirm?.let { dev ->
        AlertDialog(
            onDismissRequest = { vm.blockOwnConfirm = null },
            title = { Text("Block this phone?") },
            text = {
                Text(
                    "'${dev.name}' (${dev.ip}) looks like THIS phone.\n\nBlocking it will cut your own internet, and you could not unblock it from here.\n\nBlock anyway?",
                )
            },
            confirmButton = { TextButton(colors = accentText(), onClick = { vm.blockOwnConfirm = null; vm.runBlock(dev) }) { Text("Block anyway", color = a.danger) } },
            dismissButton = { TextButton(colors = accentText(), onClick = { vm.blockOwnConfirm = null }) { Text("Cancel") } },
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DeviceCard(dev: RouterDevice, vm: MainViewModel) {
    val a = LocalAppColors.current
    val limit = if (!dev.hasLimit) "Unlimited" else "Limit: ↓ ${fmtKbps(dev.maxDsKbps)} / ↑ ${fmtKbps(dev.maxUsKbps)}"
    AppCard {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    dev.name, fontSize = 16.sp, fontWeight = FontWeight.Bold,
                    color = if (dev.isBlocked) a.danger else MaterialTheme.colorScheme.onSurface,
                    modifier = Modifier.weight(1f, fill = false),
                )
                Tag(if (dev.isBlocked) "BLOCKED" else "ACTIVE", if (dev.isBlocked) a.danger else a.ok)
            }
            Text("MAC: ${dev.mac}", fontSize = 12.sp, color = a.accent, fontFamily = FontFamily.Monospace)
            Text(
                listOf("IP: ${dev.ip}", dev.connType.ifEmpty { null }, limit).filterNotNull().joinToString("  •  "),
                fontSize = 12.sp, color = a.accent,
            )
            Spacer(Modifier.height(6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                FilledTonalButton(onClick = { vm.limitTarget = dev }, enabled = !vm.actionBusy, colors = tonalColors()) {
                    Icon(Icons.Filled.Speed, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Speed Limit")
                }
                if (dev.hasLimit) {
                    OutlinedButton(onClick = { vm.resetSpeed(dev) }, enabled = !vm.actionBusy) {
                        Icon(Icons.Filled.RestartAlt, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Reset Speed")
                    }
                }
                Button(
                    onClick = { vm.toggleBlock(dev) }, enabled = !vm.actionBusy,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = if (dev.isBlocked) a.ok else Color(0xFFB91C1C),
                        contentColor = onFill(if (dev.isBlocked) a.ok else Color(0xFFB91C1C)),
                    ),
                ) {
                    Icon(if (dev.isBlocked) Icons.Filled.CheckCircle else Icons.Filled.Block, null, Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp)); Text(if (dev.isBlocked) "Unblock" else "Block")
                }
            }
        }
    }
}

@Composable
private fun LimitDialog(dev: RouterDevice, vm: MainViewModel) {
    var text by remember(dev.mac) { mutableStateOf("") }
    var error by remember(dev.mac) { mutableStateOf<String?>(null) }
    AlertDialog(
        onDismissRequest = { vm.limitTarget = null },
        title = { Text("Set speed limit") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Speed limit in Mbps for ${dev.name} (${dev.mac}). It applies to download AND upload.\nExamples: 2 = 2 Mbps, 5 = 5 Mbps, 0 = Unlimited")
                OutlinedTextField(
                    value = text, onValueChange = { text = it; error = null }, singleLine = true, label = { Text("Mbps") },
                    isError = error != null, supportingText = { error?.let { Text(it) } },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal, imeAction = ImeAction.Done),
                )
            }
        },
        confirmButton = {
            TextButton(colors = accentText(), onClick = {
                val err = vm.applyLimit(dev, text)
                if (err == null) vm.limitTarget = null else error = err
            }) { Text("Apply") }
        },
        dismissButton = { TextButton(colors = accentText(), onClick = { vm.limitTarget = null }) { Text("Cancel") } },
    )
}
