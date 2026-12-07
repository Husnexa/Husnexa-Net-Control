package com.husnexa.netcontrol.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.husnexa.netcontrol.MainViewModel
import com.husnexa.netcontrol.router.ParentalTemplate

/** A removal waiting for the user's yes. */
private class Removal(val title: String, val text: String, val run: () -> Unit)

private val DAY_NAMES =listOf("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ParentalPanel(vm: MainViewModel) {
    val a = LocalAppColors.current
    val data = vm.parental
    var newSchedule by remember { mutableStateOf(false) }
    var addTimeTo by remember { mutableStateOf<ParentalTemplate?>(null) }
    var addDeviceTo by remember { mutableStateOf<ParentalTemplate?>(null) }
    var deleting by remember { mutableStateOf<ParentalTemplate?>(null) }
    var removal by remember { mutableStateOf<Removal?>(null) }

    LaunchedEffect(vm.loggedIn) { if (vm.loggedIn && vm.parental == null) vm.loadParental() }

    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        AppCard {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(
                    Modifier.fillMaxWidth().toggleable(
                        value = data?.enabled == true, enabled = data != null && !vm.parentalBusy, role = Role.Switch,
                        onValueChange = { on -> vm.parentalChange { it.setParentalEnabled(on) } },
                    ),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(Modifier.weight(1f)) {
                        Text("Parental control", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                        Text(
                            "Devices in a schedule can use the internet only at the times listed for it.",
                            color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp,
                        )
                    }
                    if (vm.parentalBusy) CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp, color = a.accent)
                    else Switch(checked = data?.enabled == true, onCheckedChange = null, enabled = data != null)
                }
                vm.parentalNote?.let { Text(it.text, color = kindColor(it.kind), fontSize = 13.sp) }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilledTonalButton(onClick = { newSchedule = true }, enabled = data != null && !vm.parentalBusy, colors = tonalColors()) {
                        Icon(Icons.Filled.Add, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("New schedule")
                    }
                    if (data == null && !vm.parentalBusy) TextButton(colors = accentText(), onClick = { vm.loadParental() }) { Text("Load again") }
                }
            }
        }

        data?.schedules?.forEach { s ->
            AppCard {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(s.name, fontSize = 18.sp, fontWeight = FontWeight.Bold)
                    Text("Internet allowed at", fontSize = 12.sp, color = a.accent)
                    if (s.times.isEmpty()) Text("No time yet: these devices would have no internet.", fontSize = 13.sp, color = a.warn)
                    s.times.forEach { t ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("${t.start}-${t.end}   ${t.days}", fontFamily = FontFamily.Monospace, fontSize = 13.sp, modifier = Modifier.weight(1f))
                            IconButton(
                                onClick = {
                                    removal = Removal(
                                        "Remove ${t.start}-${t.end}?",
                                        "Devices in \"${s.name}\" lose internet during this time slot (${t.days}).",
                                    ) { vm.parentalChange { it.deleteTime(s.index, t.index) } }
                                },
                                enabled = !vm.parentalBusy,
                            ) {
                                Icon(Icons.Filled.Delete, contentDescription = "Remove ${t.start} to ${t.end}", tint = a.danger)
                            }
                        }
                    }
                    FilledTonalButton(onClick = { addTimeTo = s }, enabled = !vm.parentalBusy && s.times.size < 8, colors = tonalColors()) {
                        Icon(Icons.Filled.Add, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Add time")
                    }
                    Text("Devices", fontSize = 12.sp, color = a.accent, modifier = Modifier.padding(top = 6.dp))
                    if (s.devices.isEmpty()) Text("No device yet.", fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    s.devices.forEach { d ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text(d.description.ifEmpty { "Device" }, fontSize = 14.sp)
                                Text(d.mac, fontFamily = FontFamily.Monospace, fontSize = 12.sp, color = a.accent)
                            }
                            IconButton(
                                onClick = {
                                    val who = d.description.ifEmpty { d.mac }
                                    removal = Removal(
                                        "Stop limiting $who?",
                                        "$who leaves \"${s.name}\" and gets internet all day, with no time limit.",
                                    ) { vm.parentalChange { it.removeParentalDevice(d.index) } }
                                },
                                enabled = !vm.parentalBusy,
                            ) {
                                Icon(Icons.Filled.Delete, contentDescription = "Remove ${d.description.ifEmpty { d.mac }}", tint = a.danger)
                            }
                        }
                    }
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        FilledTonalButton(onClick = { addDeviceTo = s }, enabled = !vm.parentalBusy && s.devices.size < 8, colors = tonalColors()) {
                            Icon(Icons.Filled.Add, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Add device")
                        }
                        OutlinedButton(onClick = { deleting = s }, enabled = !vm.parentalBusy) { Text("Delete schedule", color = a.danger) }
                    }
                }
            }
        }
    }

    if (newSchedule) NewScheduleDialog(
        taken = data?.schedules?.map { it.name }.orEmpty(),
        onApply = { name -> vm.parentalChange { it.addSchedule(name) } },
        onDismiss = { newSchedule = false },
    )
    addTimeTo?.let { s -> AddTimeDialog(s.name, onApply = { st, en, days -> vm.parentalChange { it.addTime(s.index, st, en, days) } }, onDismiss = { addTimeTo = null }) }
    addDeviceTo?.let { s ->
        val used = data?.schedules?.flatMap { it.devices }?.map { it.mac }?.toSet().orEmpty()
        val choices = vm.routerDevices.filter { it.mac.uppercase() !in used && it.connType != "Offline" }
        AlertDialog(
            onDismissRequest = { addDeviceTo = null },
            title = { Text("Add a device to ${s.name}") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    if (choices.isEmpty()) Text("Every connected device is already in a schedule.")
                    choices.forEach { d ->
                        TextButton(
                            onClick = { vm.parentalChange { it.addParentalDevice(s.index, d.mac, d.name) }; addDeviceTo = null },
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(Modifier.fillMaxWidth()) {
                                Text(d.name, color = MaterialTheme.colorScheme.onSurface)
                                Text(d.mac, fontFamily = FontFamily.Monospace, fontSize = 11.sp, color = LocalAppColors.current.accent)
                            }
                        }
                    }
                }
            },
            confirmButton = {},
            dismissButton = { TextButton(colors = accentText(), onClick = { addDeviceTo = null }) { Text("Cancel") } },
        )
    }
    removal?.let { r ->
        AlertDialog(
            onDismissRequest = { removal = null },
            title = { Text(r.title) },
            text = { Text(r.text) },
            confirmButton = { TextButton(colors = accentText(), onClick = { r.run(); removal = null }) { Text("Remove", color = a.danger) } },
            dismissButton = { TextButton(colors = accentText(), onClick = { removal = null }) { Text("Cancel") } },
        )
    }
    deleting?.let { s ->
        AlertDialog(
            onDismissRequest = { deleting = null },
            title = { Text("Delete \"${s.name}\"?") },
            text = { Text("Its devices go back to having internet all day.") },
            confirmButton = { TextButton(colors = accentText(), onClick = { vm.parentalChange { it.deleteSchedule(s.index) }; deleting = null }) { Text("Delete", color = a.danger) } },
            dismissButton = { TextButton(colors = accentText(), onClick = { deleting = null }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun NewScheduleDialog(taken: List<String>, onApply: (String) -> Unit, onDismiss: () -> Unit) {
    var name by remember { mutableStateOf("") }
    val bad = name.isNotEmpty() && !name.all { it.isLetterOrDigit() && it.code < 128 || it == '-' || it == '_' }
    val dup = taken.any { it.equals(name, true) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("New schedule") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Give it a short name such as Kids. You add the allowed times and the devices next.")
                OutlinedTextField(
                    value = name, onValueChange = { name = it.take(30) }, singleLine = true, label = { Text("Name") },
                    isError = bad || dup,
                    supportingText = { if (bad) Text("English letters, digits, - and _ only") else if (dup) Text("This name is already used") },
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                )
            }
        },
        confirmButton = { TextButton(colors = accentText(), enabled = name.isNotEmpty() && !bad && !dup, onClick = { onApply(name); onDismiss() }) { Text("Add") } },
        dismissButton = { TextButton(colors = accentText(), onClick = onDismiss) { Text("Cancel") } },
    )
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun AddTimeDialog(schedule: String, onApply: (String, String, Set<Int>) -> Unit, onDismiss: () -> Unit) {
    var start by remember { mutableStateOf("08:00") }
    var end by remember { mutableStateOf("20:00") }
    var days by remember { mutableStateOf(setOf(0, 1, 2, 3, 4, 5, 6)) }
    val clock = Regex("([01]\\d|2[0-3]):[0-5]\\d")
    val okTimes = clock.matches(start) && clock.matches(end) && start < end
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Internet time for $schedule") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Devices in this schedule get internet between these times (24-hour clock).")
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedTextField(
                        value = start, onValueChange = { start = it.take(5) }, singleLine = true, label = { Text("From") },
                        isError = !clock.matches(start), modifier = Modifier.weight(1f),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
                    )
                    OutlinedTextField(
                        value = end, onValueChange = { end = it.take(5) }, singleLine = true, label = { Text("To") },
                        isError = !clock.matches(end), modifier = Modifier.weight(1f),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                    )
                }
                if (clock.matches(start) && clock.matches(end) && start >= end) {
                    Text("The end must be after the start. For a time across midnight add two entries.", color = LocalAppColors.current.warn, fontSize = 12.sp)
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    DAY_NAMES.forEachIndexed { i, n ->
                        FilterChip(
                            selected = i in days, onClick = { days = if (i in days) days - i else days + i },
                            label = { Text(n) }, colors = chipColors(),
                        )
                    }
                }
            }
        },
        confirmButton = { TextButton(colors = accentText(), enabled = okTimes && days.isNotEmpty(), onClick = { onApply(start, end, days); onDismiss() }) { Text("Add") } },
        dismissButton = { TextButton(colors = accentText(), onClick = onDismiss) { Text("Cancel") } },
    )
}
