package com.husnexa.netcontrol.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.SystemUpdate
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.husnexa.netcontrol.MainViewModel
import com.husnexa.netcontrol.UpdateState

/** Shown on every tab as soon as a newer version is found, so the user never has to look for the update. */
@Composable
fun UpdateBanner(vm: MainViewModel, modifier: Modifier = Modifier) {
    val a = LocalAppColors.current
    when (val s = vm.updateState) {
        is UpdateState.Available -> Surface(color = a.primary, contentColor = a.onPrimary, modifier = modifier.fillMaxWidth()) {
            Row(Modifier.padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Filled.SystemUpdate, contentDescription = null)
                Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
                    Text("Update available", fontWeight = FontWeight.Bold, fontSize = 14.sp)
                    Text("Version ${s.info.version} is ready to install", fontSize = 12.sp)
                }
                TextButton(
                    onClick = { vm.confirmUpdate = s.info },
                    colors = androidx.compose.material3.ButtonDefaults.textButtonColors(contentColor = a.onPrimary),
                ) { Text("Update", fontWeight = FontWeight.Bold) }
            }
        }
        is UpdateState.Downloading -> Surface(color = a.primary, contentColor = a.onPrimary, modifier = modifier.fillMaxWidth()) {
            Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("Downloading update... ${s.percent}%", fontWeight = FontWeight.Bold, fontSize = 14.sp)
                LinearProgressIndicator(
                    progress = { s.percent / 100f }, modifier = Modifier.fillMaxWidth(),
                    color = a.onPrimary, trackColor = a.onPrimary.copy(alpha = 0.3f),
                )
            }
        }
        else -> {}
    }
}

/** "Update to X?" with the release notes; the Update button downloads, verifies and hands the APK to Android's installer. */
@Composable
fun UpdateDialog(vm: MainViewModel) {
    val info = vm.confirmUpdate ?: return
    AlertDialog(
        onDismissRequest = { vm.confirmUpdate = null },
        title = { Text("Update to ${info.version}?") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("The new version is downloaded, checked and then installed by Android. Your settings are kept.")
                if (info.notes.isNotEmpty()) {
                    Text("What's new", fontWeight = FontWeight.Bold)
                    Text(info.notes, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        },
        confirmButton = { Button(onClick = { vm.installUpdate(info) }) { Text("Update") } },
        dismissButton = { TextButton(colors = accentText(), onClick = { vm.confirmUpdate = null }) { Text("Not now") } },
    )
}
