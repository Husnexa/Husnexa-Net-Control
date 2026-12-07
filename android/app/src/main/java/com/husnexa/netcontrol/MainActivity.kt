package com.husnexa.netcontrol

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Apps
import androidx.compose.material.icons.filled.Devices
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Speed
import androidx.compose.material.icons.filled.Wifi
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.CenterAlignedTopAppBar
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.lifecycleScope
import com.husnexa.netcontrol.ui.AppsScreen
import com.husnexa.netcontrol.ui.DevicesScreen
import com.husnexa.netcontrol.ui.HusnexaTheme
import com.husnexa.netcontrol.ui.LocalAppColors
import com.husnexa.netcontrol.ui.RouterScreen
import com.husnexa.netcontrol.ui.SettingsScreen
import com.husnexa.netcontrol.ui.SpeedScreen
import com.husnexa.netcontrol.ui.UpdateBanner
import com.husnexa.netcontrol.ui.UpdateDialog
import com.husnexa.netcontrol.ui.colorsFor
import kotlinx.coroutines.launch

private enum class Tab(val title: String, val icon: ImageVector) {
    Router("Router", Icons.Filled.Wifi),
    Devices("Devices", Icons.Filled.Devices),
    Speed("Speed", Icons.Filled.Speed),
    Apps("Apps", Icons.Filled.Apps),
    Settings("Settings", Icons.Filled.Settings),
}

class MainActivity : ComponentActivity() {
    private val vm: MainViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            val colors = colorsFor(vm.theme)
            // system bar icons must stay readable on the chosen theme
            val barStyle = if (colors.dark) {
                SystemBarStyle.dark(Color.Transparent.toArgb())
            } else {
                SystemBarStyle.light(Color.Transparent.toArgb(), Color.Transparent.toArgb())
            }
            LaunchedEffect(vm.theme) { enableEdgeToEdge(statusBarStyle = barStyle, navigationBarStyle = barStyle) }
            HusnexaTheme(vm.theme) { AppRoot() }
        }
    }

    override fun onResume() {
        super.onResume()
        vm.onAppResumed()
    }

    @OptIn(ExperimentalMaterial3Api::class)
    @Composable
    private fun AppRoot() {
        val a = LocalAppColors.current
        var tab by rememberSaveable { mutableIntStateOf(0) }
        val snackbar = remember { SnackbarHostState() }
        val context = this
        // While logged in to the modem, Back only sends the app to the background. Closing it would log out of the
        // modem (it allows one login), so an accidental Back press no longer ends the session. Logout and Exit app still do.
        androidx.activity.compose.BackHandler(enabled = vm.loggedIn) { moveTaskToBack(true) }

        LaunchedEffect(Unit) {
            lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
                vm.messages.collect { snackbar.showSnackbar(it) }
            }
        }

        val notifPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            vm.chooseNotification(granted)
            if (!granted) lifecycleScope.launch { snackbar.showSnackbar("Notifications are blocked for this app in Android settings.") }
        }
        val onToggleNotification: (Boolean) -> Unit = { on ->
            val needs = on && Build.VERSION.SDK_INT >= 33 &&
                ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
            if (needs) notifPermission.launch(Manifest.permission.POST_NOTIFICATIONS) else vm.chooseNotification(on)
        }

        Scaffold(
            containerColor = MaterialTheme.colorScheme.background,
            topBar = {
                CenterAlignedTopAppBar(
                    title = {
                        Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                            Image(painterResource(R.drawable.app_logo), contentDescription = "Husnexa Net Control logo", modifier = Modifier.height(38.dp))
                            Spacer(Modifier.width(10.dp))
                            Text("Husnexa Net Control", fontWeight = FontWeight.Bold, fontSize = 18.sp)
                        }
                    },
                    colors = TopAppBarDefaults.centerAlignedTopAppBarColors(
                        containerColor = a.panel, titleContentColor = a.text,
                    ),
                )
            },
            bottomBar = {
                val dens = androidx.compose.ui.platform.LocalDensity.current
                androidx.compose.runtime.CompositionLocalProvider(
                    androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(dens.density, minOf(dens.fontScale, 1.3f)),
                ) {
                NavigationBar(containerColor = a.panel) {
                    Tab.entries.forEachIndexed { i, t ->
                        NavigationBarItem(
                            selected = tab == i,
                            onClick = { tab = i },
                            icon = {
                                val badge = t == Tab.Settings && vm.updateState is UpdateState.Available
                                if (badge) {
                                    BadgedBox(badge = { Badge() }) { Icon(t.icon, contentDescription = "${t.title}, update available") }
                                } else {
                                    Icon(t.icon, contentDescription = null)
                                }
                            },
                            label = { Text(t.title, fontSize = 11.sp, maxLines = 1, softWrap = false) },
                            colors = NavigationBarItemDefaults.colors(
                                selectedIconColor = a.onPrimary, selectedTextColor = a.accent,
                                indicatorColor = a.primary, unselectedIconColor = a.muted, unselectedTextColor = a.muted,
                            ),
                        )
                    }
                }
                }
            },
            snackbarHost = { SnackbarHost(snackbar) },
        ) { padding ->
            Column(Modifier.padding(padding)) {
                UpdateBanner(vm)
                Box(Modifier.weight(1f)) {
                when (Tab.entries[tab]) {
                    Tab.Router -> RouterScreen(vm)
                    Tab.Devices -> DevicesScreen(vm, onCopy = { mac ->
                        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                        cm.setPrimaryClip(ClipData.newPlainText("MAC address", mac))
                        lifecycleScope.launch { snackbar.showSnackbar("Copied $mac") }
                    })
                    Tab.Speed -> SpeedScreen(vm)
                    Tab.Apps -> AppsScreen(vm)
                    Tab.Settings -> SettingsScreen(vm, onToggleNotification, onExit = { finishAndRemoveTask() })
                }
                }
            }
        }
        UpdateDialog(vm)
    }
}
