package com.husnexa.netcontrol.ui

import android.content.Intent
import android.provider.Settings
import androidx.compose.foundation.Image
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
import androidx.compose.foundation.selection.toggleable
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.husnexa.netcontrol.BuildConfig
import com.husnexa.netcontrol.MainViewModel
import com.husnexa.netcontrol.R
import com.husnexa.netcontrol.UpdateState
import com.husnexa.netcontrol.data.Store

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SettingsScreen(vm: MainViewModel, onToggleNotification: (Boolean) -> Unit, onExit: () -> Unit) {
    val a = LocalAppColors.current
    val context = LocalContext.current
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item { ScreenTitle("Settings") }

        item {
            AppCard {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("Theme", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        for (t in Store.THEME_NAMES) {
                            FilterChip(colors = chipColors(), selected = vm.theme == t, onClick = { vm.chooseTheme(t) }, label = { Text(t) })
                        }
                    }
                }
            }
        }

        item {
            AppCard {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                    SwitchRow(
                        "Live speed notification",
                        "Keeps a notification with your current speed. Needed for running in the background.",
                        vm.showNotification, onToggleNotification,
                    )
                    SwitchRow(
                        "Start when phone starts",
                        "Brings the speed notification back after a reboot.",
                        vm.startOnBoot, { vm.chooseStartOnBoot(it) },
                    )
                }
            }
        }

        item {
            AppCard {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("Updates", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                    Text("Installed version ${BuildConfig.VERSION_NAME}", fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    when (val s = vm.updateState) {
                        is UpdateState.Available -> {
                            Text("Version ${s.info.version} is available.", color = a.ok, fontWeight = FontWeight.Bold)
                            Button(onClick = { vm.confirmUpdate = s.info }) { Text("Update to ${s.info.version}") }
                        }
                        is UpdateState.Downloading -> {
                            Text("Downloading ${s.percent}%")
                            LinearProgressIndicator(progress = { s.percent / 100f }, modifier = Modifier.fillMaxWidth())
                        }
                        UpdateState.Checking -> Text("Checking for updates...")
                        UpdateState.UpToDate -> Text("You have the latest version.", color = a.ok)
                        UpdateState.Failed -> Text("Could not check for updates. Check your internet connection.", color = a.danger)
                        UpdateState.Idle -> OutlinedButton(onClick = { vm.checkUpdate(silent = false) }) { Text("Check for updates") }
                    }
                }
            }
        }

        item {
            AppCard {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("Permissions", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                    Text(
                        if (vm.usageAccess) "Usage access: allowed (per-app data usage works)." else "Usage access: not allowed yet.",
                        fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    OutlinedButton(onClick = {
                        context.startActivity(Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    }) { Text("Usage access settings") }
                    OutlinedButton(onClick = onExit) { Text("Exit app") }
                }
            }
        }

        item {
            AppCard {
                Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    Image(
                        painterResource(R.drawable.hx_logo), contentDescription = "HX logo",
                        modifier = Modifier.size(width = 64.dp, height = 48.dp), contentScale = ContentScale.Fit,
                    )
                    Spacer(Modifier.width(14.dp))
                    Column {
                        Text("Husnexa Net Control", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                        Text("Version ${BuildConfig.VERSION_NAME}", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text("Crafted by M.Husnan", fontSize = 12.sp, color = a.accent)
                    }
                }
            }
        }
    }
}

@Composable
private fun SwitchRow(title: String, sub: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier.toggleable(value = checked, role = Role.Switch, onValueChange = onChange),
    ) {
        Column(Modifier.weight(1f)) {
            Text(title, fontWeight = FontWeight.SemiBold)
            Text(sub, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Spacer(Modifier.width(12.dp))
        Switch(checked = checked, onCheckedChange = null)
    }
}
