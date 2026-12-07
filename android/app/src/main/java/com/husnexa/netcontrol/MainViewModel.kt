package com.husnexa.netcontrol

import android.app.Application
import android.os.Build
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.husnexa.netcontrol.data.DeviceConfig
import com.husnexa.netcontrol.data.Store
import com.husnexa.netcontrol.net.AppUsage
import com.husnexa.netcontrol.net.AppUsageRow
import com.husnexa.netcontrol.net.Ping
import com.husnexa.netcontrol.net.ScanDevice
import com.husnexa.netcontrol.net.Scanner
import com.husnexa.netcontrol.net.UsageRange
import com.husnexa.netcontrol.net.WifiInfoUtil
import com.husnexa.netcontrol.net.WifiState
import com.husnexa.netcontrol.router.ActionResult
import com.husnexa.netcontrol.router.FiberHomeClient
import com.husnexa.netcontrol.router.Parental
import com.husnexa.netcontrol.router.RouterDevice
import com.husnexa.netcontrol.router.SessionLostException
import com.husnexa.netcontrol.router.WifiNetwork
import com.husnexa.netcontrol.service.KeepAliveService
import com.husnexa.netcontrol.update.Updater
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException

enum class Kind { Info, Ok, Warn, Error }

data class Status(val text: String, val kind: Kind)

/** One line of the Connected Devices tab, with the nickname / trust the user chose. */
data class DeviceRow(
    val key: String, // MAC, or the IP when Android hides the MAC
    val ip: String,
    val mac: String,
    val name: String,
    val hostname: String,
    val vendor: String,
    val role: String,
    val trust: String,
    val randomized: Boolean,
)

sealed interface UpdateState {
    data object Idle : UpdateState
    data object Checking : UpdateState
    data object UpToDate : UpdateState
    data object Failed : UpdateState
    data class Available(val info: Updater.Info) : UpdateState
    data class Downloading(val percent: Int) : UpdateState
}

class MainViewModel(app: Application) : AndroidViewModel(app) {
    val store = Store(app)

    // ---------------- theme ----------------
    var theme by mutableStateOf(store.theme)
        private set

    fun chooseTheme(name: String) {
        theme = name
        store.theme = name
    }

    // ---------------- one-line messages (the phone's "toast") ----------------
    private val _messages = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val messages = _messages.asSharedFlow()

    // ---------------- router control ----------------
    var routerUrl by mutableStateOf(store.routerUrl)
    var routerUser by mutableStateOf(store.routerUser)
    var routerPass by mutableStateOf("") // never saved
    var routerStatus by mutableStateOf(
        Status("Enter the modem (192.168.100.1) admin username & password to block / limit devices.", Kind.Info),
    )
        private set
    var loginBusy by mutableStateOf(false)
        private set
    var actionBusy by mutableStateOf(false) // true while Block / Speed Limit / Reset runs on the modem
        private set
    var loggedIn by mutableStateOf(false)
        private set
    var routerDevices by mutableStateOf<List<RouterDevice>>(emptyList())
        private set
    var limitTarget by mutableStateOf<RouterDevice?>(null)
    var blockOwnConfirm by mutableStateOf<RouterDevice?>(null)

    private var client: FiberHomeClient? = null
    private val knownMacs = store.knownMacs()
    private val routerNames = store.routerNames()
    private val genericNames = setOf("", "-", "unknown", "unnamed device", "blocked device (offline)")

    private fun setRouterStatus(text: String, kind: Kind) {
        routerStatus = Status(text, kind)
    }

    private fun normalizeUrl(raw: String): String {
        val t = raw.trim().ifEmpty { Store.DEFAULT_ROUTER_URL }
        return if (t.startsWith("http://") || t.startsWith("https://")) t else "http://$t"
    }

    fun connect() {
        if (loginBusy) return
        val pw = routerPass
        if (pw.isEmpty()) {
            setRouterStatus("Please enter your router password first.", Kind.Warn)
            return
        }
        val url = normalizeUrl(routerUrl)
        val user = routerUser.trim().ifEmpty { "admin" }
        if (url.contains("192.168.1.1")) {
            setRouterStatus(
                "192.168.1.1 is the main router: it only shows a device list. Use the modem at http://192.168.100.1 to Block or limit devices.",
                Kind.Warn,
            )
            return
        }
        store.routerUrl = url
        store.routerUser = user
        loginBusy = true
        setRouterStatus("Connecting to $url ...", Kind.Info)
        viewModelScope.launch(Dispatchers.IO) {
            val wifi = WifiInfoUtil.current(getApplication())
            if (!wifi.connected) {
                withContext(Dispatchers.Main) {
                    loginBusy = false
                    setRouterStatus("This phone is not on Wi-Fi. Connect to the modem's Wi-Fi first.", Kind.Error)
                }
                return@launch
            }
            val c = FiberHomeClient(url, wifi.network)
            val r = try {
                c.login(user, pw)
            } catch (e: Exception) {
                ActionResult(false, "Login error: ${e.message ?: e.javaClass.simpleName}")
            }
            var devs: List<RouterDevice> = emptyList()
            var msg = r.message
            if (r.ok) {
                try {
                    devs = c.getDevices()
                } catch (e: Exception) {
                    msg = "Logged in, but failed to load devices: ${e.message ?: e.javaClass.simpleName}"
                }
            }
            withContext(Dispatchers.Main) {
                loginBusy = false
                if (r.ok) {
                    client = c
                    loggedIn = true
                    routerPass = "" // do not keep the password in memory longer than needed
                    routerDevices = devs
                    rememberDevices()
                    setRouterStatus(
                        if (msg.startsWith("Logged in, but")) msg else "Connected as ${c.username} — ${devs.size} device(s) loaded from router.",
                        if (msg.startsWith("Logged in, but")) Kind.Warn else Kind.Ok,
                    )
                } else {
                    setRouterStatus(msg, Kind.Error)
                }
            }
        }
    }

    fun refresh() {
        val c = client ?: return
        if (actionBusy || !loggedIn) return
        setRouterStatus("Refreshing device list from router...", Kind.Info)
        viewModelScope.launch(Dispatchers.IO) {
            val result = runCatching { c.getDevices() }
            withContext(Dispatchers.Main) {
                result.onSuccess {
                    routerDevices = it
                    rememberDevices()
                    setRouterStatus("Loaded ${it.size} device(s) from router.", Kind.Ok)
                }.onFailure {
                    if (it is SessionLostException) sessionEnded()
                    else setRouterStatus("Refresh failed: ${it.message ?: it.javaClass.simpleName}", Kind.Error)
                }
            }
        }
    }

    /** The modem dropped our login (it keeps one session and times it out): say so and show the login form instead of a dead list. */
    private fun sessionEnded() {
        client = null
        loggedIn = false
        routerDevices = emptyList()
        wifiList = emptyList()
        parental = null
        speedTest = SpeedTestState.Idle
        setRouterStatus("The modem ended your session (it logs out idle sessions). Log in again to continue.", Kind.Warn)
    }

    fun logout() {
        val c = client
        setRouterStatus("Logging out from router...", Kind.Warn)
        viewModelScope.launch(Dispatchers.IO) {
            try {
                c?.logout()
            } catch (_: Exception) {
            }
            withContext(Dispatchers.Main) {
                client = null
                loggedIn = false
                routerDevices = emptyList()
                wifiList = emptyList()
                parental = null
                speedTest = SpeedTestState.Idle
                setRouterStatus("Logged out from router. The router session is now free.", Kind.Ok)
            }
        }
    }

    // ---------------- Wi-Fi name / password ----------------
    var wifiList by mutableStateOf<List<WifiNetwork>>(emptyList())
        private set
    var wifiBusy by mutableStateOf(false)
        private set
    var wifiNote by mutableStateOf<Status?>(null)
        private set

    fun loadWifi() {
        val c = client ?: return
        if (wifiBusy) return
        wifiBusy = true
        wifiNote = Status("Reading the Wi-Fi settings from the modem...", Kind.Info)
        viewModelScope.launch(Dispatchers.IO) {
            val r = runCatching { c.getWifi() }
            withContext(Dispatchers.Main) {
                wifiBusy = false
                r.onSuccess {
                    wifiList = it
                    wifiNote = if (it.isEmpty()) Status("The modem did not return any Wi-Fi settings.", Kind.Warn) else null
                }.onFailure { wifiNote = Status("Could not read the Wi-Fi: ${it.message ?: it.javaClass.simpleName}", Kind.Error) }
            }
        }
    }

    fun changeWifiName(net: WifiNetwork, name: String) = wifiChange(net, "name") { c -> c.setWifiName(net.index, name.trim()) }

    fun changeWifiPassword(net: WifiNetwork, password: String) = wifiChange(net, "password") { c -> c.setWifiPassword(net.index, password) }

    /** Wi-Fi restarts after a change, so the answer may never arrive: then read it back before saying anything. */
    private fun wifiChange(net: WifiNetwork, what: String, send: (FiberHomeClient) -> ActionResult) {
        val c = client ?: return
        if (wifiBusy) return
        wifiBusy = true
        wifiNote = Status("Changing the Wi-Fi $what on the modem...", Kind.Warn)
        viewModelScope.launch(Dispatchers.IO) {
            var sendFailure: String? = null
            val r = try {
                send(c)
            } catch (e: IOException) {
                sendFailure = e.message ?: e.javaClass.simpleName
                ActionResult(true, "")
            } catch (e: Exception) {
                ActionResult(false, "Failed: ${e.message ?: e.javaClass.simpleName}")
            }
            if (!r.ok) {
                withContext(Dispatchers.Main) { wifiBusy = false; wifiNote = Status(r.message, Kind.Error) }
                return@launch
            }
            // read it back (the Wi-Fi needs a few seconds to restart)
            var now: WifiNetwork? = null
            repeat(6) {
                if (now == null) {
                    delay(3000)
                    now = c.wifiNow(net.index)
                }
            }
            val confirmed = now
            val ok = confirmed != null &&
                (if (what == "name") confirmed.ssid != net.ssid else confirmed.password != net.password)
            withContext(Dispatchers.Main) {
                wifiBusy = false
                if (confirmed != null) wifiList = wifiList.map { if (it.index == confirmed.index) confirmed else it }
                wifiNote = when {
                    ok -> Status(
                        "Wi-Fi $what changed. Every device on that Wi-Fi was disconnected for a moment: reconnect them" +
                            if (what == "password") " with the new password (on this phone too)." else ".",
                        Kind.Ok,
                    )
                    confirmed != null -> Status("The modem answered, but the Wi-Fi $what did not change.", Kind.Error)
                    else -> Status(
                        "The change was sent${sendFailure?.let { " (the connection dropped: $it)" } ?: ""}, but the modem could not be reached to confirm it. " +
                            "Reconnect to the Wi-Fi and open this page again to check.",
                        Kind.Warn,
                    )
                }
            }
        }
    }

    fun setWifiRadio(net: WifiNetwork, on: Boolean) {
        val c = client ?: return
        if (wifiBusy) return
        wifiBusy = true
        wifiNote = Status(if (on) "Switching the Wi-Fi on..." else "Switching the Wi-Fi off...", Kind.Warn)
        viewModelScope.launch(Dispatchers.IO) {
            val r = try { c.setWifiRadio(net.index, on) } catch (e: Exception) {
                // switching off the Wi-Fi this phone uses drops the connection: that is the expected outcome
                if (e is IOException && !on) ActionResult(true, "Wi-Fi switched off.") else ActionResult(false, "Failed: ${e.message ?: e.javaClass.simpleName}")
            }
            val now = if (r.ok) runCatching { c.wifiNow(net.index) }.getOrNull() else null
            withContext(Dispatchers.Main) {
                wifiBusy = false
                if (now != null) wifiList = wifiList.map { if (it.index == now.index) now else it }
                wifiNote = Status(r.message, if (r.ok) Kind.Ok else Kind.Error)
            }
        }
    }

    // ---------------- restart the modem ----------------
    var restartBusy by mutableStateOf(false)
        private set

    fun restartModem() {
        val c = client ?: return
        if (restartBusy) return
        restartBusy = true
        viewModelScope.launch(Dispatchers.IO) {
            val r = try { c.reboot() } catch (e: Exception) { ActionResult(false, "Failed: ${e.message ?: e.javaClass.simpleName}") }
            withContext(Dispatchers.Main) {
                restartBusy = false
                if (r.ok) {
                    client = null
                    loggedIn = false
                    routerDevices = emptyList()
                    wifiList = emptyList()
                    parental = null
                    speedTest = SpeedTestState.Idle
                    setRouterStatus("The modem is restarting. Wait about 2 minutes until the Wi-Fi is back, then log in again.", Kind.Warn)
                } else {
                    passwordNote = Status(r.message, Kind.Error)
                }
            }
        }
    }

    // ---------------- parental control ----------------
    var parental by mutableStateOf<Parental?>(null)
        private set
    var parentalBusy by mutableStateOf(false)
        private set
    var parentalNote by mutableStateOf<Status?>(null)
        private set

    fun loadParental() {
        val c = client ?: return
        if (parentalBusy) return
        parentalBusy = true
        parentalNote = Status("Reading the parental control settings...", Kind.Info)
        viewModelScope.launch(Dispatchers.IO) {
            val r = runCatching { c.getParental() }
            withContext(Dispatchers.Main) {
                parentalBusy = false
                r.onSuccess { parental = it; parentalNote = null }
                    .onFailure { parentalNote = Status(it.message ?: it.javaClass.simpleName, Kind.Error) }
            }
        }
    }

    /** Runs one change, then reads the settings back so the screen shows what the modem really holds. */
    fun parentalChange(work: (FiberHomeClient) -> ActionResult) {
        val c = client ?: return
        if (parentalBusy) return
        parentalBusy = true
        parentalNote = Status("Saving on the modem...", Kind.Warn)
        viewModelScope.launch(Dispatchers.IO) {
            val r = try { work(c) } catch (e: Exception) { ActionResult(false, "Failed: ${e.message ?: e.javaClass.simpleName}") }
            val fresh = if (r.ok) runCatching { c.getParental() }.getOrNull() else null
            withContext(Dispatchers.Main) {
                parentalBusy = false
                if (fresh != null) parental = fresh
                val note = Status(r.message, if (r.ok) Kind.Ok else Kind.Error)
                parentalNote = note
                // A success message only confirms the tap; it should not stay on screen. Errors stay.
                if (r.ok) viewModelScope.launch {
                    kotlinx.coroutines.delay(4000)
                    if (parentalNote === note) parentalNote = null
                }
            }
        }
    }

    // ---------------- modem login password ----------------
    var passwordBusy by mutableStateOf(false)
        private set
    var passwordNote by mutableStateOf<Status?>(null)
        private set

    fun changeModemPassword(old: String, new: String) {
        val c = client ?: return
        if (passwordBusy) return
        passwordBusy = true
        passwordNote = Status("Changing the modem password...", Kind.Warn)
        viewModelScope.launch(Dispatchers.IO) {
            val r = try {
                c.changeLoginPassword(old, new)
            } catch (e: Exception) {
                ActionResult(false, "Failed: ${e.message ?: e.javaClass.simpleName}")
            }
            withContext(Dispatchers.Main) {
                passwordBusy = false
                if (r.ok) {
                    // the modem ends the session after a password change, like its own web page
                    client = null
                    loggedIn = false
                    routerDevices = emptyList()
                    wifiList = emptyList()
                    parental = null
                    passwordNote = null
                    setRouterStatus(r.message, Kind.Ok)
                } else {
                    passwordNote = Status(r.message, Kind.Error)
                }
            }
        }
    }

    // ---------------- internet speed test (run by the modem) ----------------
    sealed interface SpeedTestState {
        data object Idle : SpeedTestState
        data class Running(val phase: String, val nowMbps: Double, val downMbps: Double?) : SpeedTestState
        data class Done(val downMbps: Double, val upMbps: Double?) : SpeedTestState
        data class Failed(val message: String) : SpeedTestState
    }

    var speedTest by mutableStateOf<SpeedTestState>(SpeedTestState.Idle)
        private set
    private var speedJob: Job? = null

    fun startSpeedTest() {
        val c = client ?: return
        if (speedTest is SpeedTestState.Running) return
        speedTest = SpeedTestState.Running("Starting", 0.0, null)
        speedJob = viewModelScope.launch(Dispatchers.IO) {
            val result: SpeedTestState = try {
                val started = c.startSpeedTest()
                if (!started.ok) SpeedTestState.Failed(started.message) else runSpeedTest(c)
            } catch (e: SessionLostException) {
                SpeedTestState.Failed("The modem ended your session.")
            } catch (e: Exception) {
                SpeedTestState.Failed("The speed test stopped: ${e.message ?: e.javaClass.simpleName}")
            }
            withContext(Dispatchers.Main) { speedTest = result }
        }
    }

    private suspend fun runSpeedTest(c: FiberHomeClient): SpeedTestState {
        var down: Double? = null
        for (upload in listOf(false, true)) {
            val phase = if (upload) "Upload" else "Download"
            var finished = false
            var average: Double? = null
            var last = 0.0
            val deadline = System.currentTimeMillis() + 45_000
            while (!finished && System.currentTimeMillis() < deadline) {
                delay(1000)
                val s = c.speedTestStep(upload)
                if (!s.ok) continue
                s.now?.let { last = it }
                average = s.average ?: average
                finished = s.done
                val shown = last
                val d = down
                withContext(Dispatchers.Main) { speedTest = SpeedTestState.Running(phase, shown, d) }
            }
            if (!finished) {
                return if (upload && down != null) SpeedTestState.Done(down, null)
                else SpeedTestState.Failed("The modem did not finish the $phase test in time. Check that its internet is working.")
            }
            val value = average ?: last
            if (upload) return SpeedTestState.Done(down ?: 0.0, value) else down = value
        }
        return SpeedTestState.Failed("The speed test did not finish.")
    }

    // ---- remember every MAC a named device was seen with (a phone has one private MAC per Wi-Fi name) ----

    private fun nameKey(dev: RouterDevice): String {
        val k = dev.name.trim().lowercase()
        return if (k in genericNames) "" else k
    }

    private fun rememberDevices() {
        var macsChanged = false
        var namesChanged = false
        for (dev in routerDevices) {
            val key = nameKey(dev)
            val mac = dev.mac.uppercase()
            if (key.isEmpty() || dev.connType == "Offline") continue
            val list = knownMacs.getOrPut(key) { mutableListOf() }
            if (mac !in list) { list += mac; macsChanged = true }
            if (routerNames[mac] != dev.name) { routerNames[mac] = dev.name; namesChanged = true }
        }
        if (macsChanged) store.saveKnownMacs(knownMacs)
        if (namesChanged) {
            store.saveRouterNames(routerNames)
            if (scanRaw.isNotEmpty()) rebuildRows() // show the real names in Connected Devices
        }
    }

    private fun allMacs(dev: RouterDevice): List<String> {
        val macs = mutableListOf(dev.mac.uppercase())
        val key = nameKey(dev)
        if (key.isNotEmpty() && !isThisPhone(dev)) knownMacs[key]?.forEach { if (it !in macs) macs += it }
        return macs
    }

    fun isThisPhone(dev: RouterDevice): Boolean = dev.ip == WifiInfoUtil.current(getApplication()).localIp

    private fun applyToMacs(fn: (String) -> ActionResult, macs: List<String>, name: String): ActionResult {
        val first = fn(macs[0])
        if (macs.size == 1) return first
        var extraOk = 0
        for (m in macs.drop(1)) {
            val ok = try { fn(m).ok } catch (_: Exception) { false }
            if (ok) extraOk++
        }
        return ActionResult(first.ok, first.message + "  (+$extraOk/${macs.size - 1} other MAC(s) of $name, e.g. its other Wi-Fi band)")
    }

    // ---- Block / Unblock / Speed Limit / Reset ----

    private fun startAction(): Boolean {
        if (actionBusy) {
            setRouterStatus("Please wait, the previous action is still running on the modem.", Kind.Warn)
            return false
        }
        actionBusy = true
        return true
    }

    fun toggleBlock(dev: RouterDevice) {
        if (client == null || actionBusy) { if (actionBusy) startAction(); return }
        if (!dev.isBlocked && isThisPhone(dev)) {
            blockOwnConfirm = dev // would cut this phone's own internet
            return
        }
        runBlock(dev)
    }

    fun runBlock(dev: RouterDevice) {
        val c = client ?: return
        if (!startAction()) return
        val action = if (dev.isBlocked) "Unblocking" else "Blocking"
        setRouterStatus("$action ${dev.name} (${dev.mac})...", Kind.Warn)
        val macs = allMacs(dev)
        runAction(action) {
            applyToMacs({ if (dev.isBlocked) c.unblockMac(it) else c.blockMac(it) }, macs, dev.name)
        }
    }

    /** mbps = 0 means unlimited. Returns an error text when the number is not valid. */
    fun applyLimit(dev: RouterDevice, text: String): String? {
        val mbps = text.trim().replace(',', '.').toDoubleOrNull()
        if (mbps == null || !mbps.isFinite() || mbps < 0) return "Enter a positive number such as 2 or 5, or 0 for unlimited."
        val kbps = if (mbps > 0) maxOf(1, (mbps * 1024).toInt()) else 0
        val c = client ?: return "Not logged in."
        if (!startAction()) return null
        setRouterStatus(
            if (kbps == 0) "Removing the speed limit of ${dev.name}..." else "Applying ${com.husnexa.netcontrol.ui.fmtNumber(mbps)} Mbps (download and upload) to ${dev.name}...",
            Kind.Warn,
        )
        val macs = allMacs(dev)
        runAction("Speed limit") { applyToMacs({ c.setSpeedLimitMac(it, kbps, kbps) }, macs, dev.name) }
        return null
    }

    fun resetSpeed(dev: RouterDevice) {
        val c = client ?: return
        if (!startAction()) return
        setRouterStatus("Resetting speed limit of ${dev.name}...", Kind.Warn)
        val macs = allMacs(dev)
        runAction("Reset") { applyToMacs({ c.setSpeedLimitMac(it, 0, 0) }, macs, dev.name) }
    }

    private fun runAction(label: String, work: () -> ActionResult) {
        val c = client
        viewModelScope.launch(Dispatchers.IO) {
            val result = try {
                work()
            } catch (e: Exception) {
                ActionResult(false, "$label failed: ${e.javaClass.simpleName}: ${e.message}")
            }
            if (!result.ok) {
                withContext(Dispatchers.Main) {
                    actionBusy = false
                    setRouterStatus(result.message, Kind.Error)
                }
                return@launch
            }
            withContext(Dispatchers.Main) { setRouterStatus("${result.message}  Updating the list...", Kind.Ok) }
            val list = runCatching { c?.getDevices() ?: emptyList() }
            withContext(Dispatchers.Main) {
                actionBusy = false
                list.onSuccess {
                    routerDevices = it
                    rememberDevices()
                    setRouterStatus(result.message, Kind.Ok)
                }.onFailure {
                    if (it is SessionLostException) { sessionEnded(); return@onFailure }
                    // the action worked, but the cards still show the old state: say so instead of looking finished
                    setRouterStatus(
                        "${result.message}  The list could not be refreshed (${it.javaClass.simpleName}: ${it.message}). Pull down or press Refresh.",
                        Kind.Warn,
                    )
                }
            }
        }
    }

    // ---------------- connected devices ----------------
    private var scanRaw: List<ScanDevice> = emptyList()
    var deviceRows by mutableStateOf<List<DeviceRow>>(emptyList())
        private set
    var scanning by mutableStateOf(false)
        private set
    var scanProgress by mutableStateOf(0f)
        private set
    var scanStatus by mutableStateOf("Tap Scan to find the devices on your Wi-Fi.")
        private set
    var autoScan by mutableStateOf(store.autoScan)
        private set
    var renameTarget by mutableStateOf<DeviceRow?>(null)
    private var autoJob: Job? = null

    fun chooseAutoScan(on: Boolean) {
        autoScan = on
        store.autoScan = on
        autoJob?.cancel()
        if (on) {
            autoJob = viewModelScope.launch {
                while (isActive) {
                    if (!scanning) scan()
                    delay(30_000)
                }
            }
        }
    }

    fun scan() {
        if (scanning) return
        val wifi: WifiState = WifiInfoUtil.current(getApplication())
        if (!wifi.connected) {
            scanStatus = "This phone is not on Wi-Fi. Connect to your Wi-Fi and scan again."
            return
        }
        scanning = true
        scanProgress = 0f
        scanStatus = "Scanning ${wifi.localIp.substringBeforeLast('.')}.1-254 ..."
        val routerMacs = routerDevices.filter { it.ip != "-" && it.ip.isNotEmpty() }.associate { it.ip to it.mac.uppercase() }
        viewModelScope.launch {
            val result = runCatching {
                Scanner.scan(wifi, routerMacs, store) { done, total -> scanProgress = done.toFloat() / total }
            }
            scanning = false
            result.onSuccess {
                scanRaw = it
                rebuildRows()
                val unknown = deviceRows.count { r -> r.trust == "Unknown" && r.role == "Device" }
                scanStatus = "Found ${deviceRows.size} device(s) online  •  Unknown/Unverified: $unknown" +
                    if (it.any { d -> d.mac.isEmpty() }) "\nAndroid hides other devices' MAC addresses. Log in to the modem (Router tab) to see them." else ""
            }.onFailure { scanStatus = "Scan failed: ${it.message ?: it.javaClass.simpleName}" }
        }
    }

    private fun rebuildRows() {
        val config = store.deviceConfig()
        deviceRows = scanRaw.map { d ->
            val key = d.mac.ifEmpty { d.ip }
            val saved = config[key]
            val routerName = routerNames[d.mac.uppercase()].orEmpty()
            val macTail = d.mac.takeLast(5).replace(":", "")
            val default = when {
                d.role == "Router" -> "Router"
                d.role == "This phone" -> Build.MODEL
                routerName.isNotEmpty() -> routerName
                d.hostname.isNotEmpty() -> d.hostname
                macTail.isNotEmpty() -> "${d.vendor} ($macTail)"
                else -> "Device ${d.ip.substringAfterLast('.')}"
            }
            val nickname = saved?.nickname.orEmpty().ifEmpty { default }
            val trust = saved?.trust.orEmpty().ifEmpty { if (d.role == "Device") "Unknown" else "Trusted" }
            DeviceRow(key, d.ip, d.mac, nickname, d.hostname.ifEmpty { "-" }, d.vendor, d.role, trust, d.randomized)
        }
    }

    fun cycleTrust(row: DeviceRow) {
        val order = listOf("Trusted", "Unknown", "Blocked-Note")
        val next = order[(order.indexOf(row.trust).let { if (it < 0) -1 else it } + 1) % order.size]
        val config = store.deviceConfig()
        config[row.key] = DeviceConfig(config[row.key]?.nickname ?: "", next)
        store.saveDeviceConfig(config)
        rebuildRows()
    }

    fun rename(row: DeviceRow, name: String) {
        val clean = name.trim()
        if (clean.isEmpty()) return
        val config = store.deviceConfig()
        config[row.key] = DeviceConfig(clean, config[row.key]?.trust ?: "")
        store.saveDeviceConfig(config)
        rebuildRows()
    }

    // ---------------- live speed ----------------
    var inetPingMs by mutableStateOf<Double?>(null)
        private set
    var gatewayPingMs by mutableStateOf<Double?>(null)
        private set
    var pingKnown by mutableStateOf(false)
        private set
    var wifi by mutableStateOf(WifiInfoUtil.current(app))
        private set

    suspend fun pingOnce() {
        val w = WifiInfoUtil.current(getApplication())
        val (inet, gw) = withContext(Dispatchers.IO) {
            Ping.ms("8.8.8.8") to (if (w.gatewayIp.isNotEmpty()) Ping.ms(w.gatewayIp) else null)
        }
        wifi = w
        inetPingMs = inet
        gatewayPingMs = gw
        pingKnown = true
    }

    // ---------------- apps (data usage per app) ----------------
    var usageRange by mutableStateOf(UsageRange.TODAY)
        private set
    var usageRows by mutableStateOf<List<AppUsageRow>>(emptyList())
        private set
    var usageAccess by mutableStateOf(AppUsage.hasAccess(app))
        private set
    var usageLoading by mutableStateOf(false)
        private set

    fun loadUsage(range: UsageRange = usageRange) {
        usageRange = range
        usageAccess = AppUsage.hasAccess(getApplication())
        if (!usageAccess) {
            usageRows = emptyList()
            return
        }
        usageLoading = true
        viewModelScope.launch {
            val rows = withContext(Dispatchers.IO) { runCatching { AppUsage.query(getApplication(), range) }.getOrDefault(emptyList()) }
            usageRows = rows
            usageLoading = false
        }
    }

    // ---------------- notification + boot ----------------
    var showNotification by mutableStateOf(store.showNotification)
        private set
    var startOnBoot by mutableStateOf(store.startOnBoot)
        private set

    fun chooseNotification(on: Boolean) {
        showNotification = on
        store.showNotification = on
        if (on) KeepAliveService.start(getApplication()) else KeepAliveService.stop(getApplication())
    }

    /** The service can stop itself from its "Stop" button; keep the switch honest when the user comes back. */
    fun syncNotificationFlag() {
        showNotification = store.showNotification
    }

    /** Called when the user comes back to the app (e.g. from the Usage access settings). */
    fun onAppResumed() {
        syncNotificationFlag()
        usageAccess = AppUsage.hasAccess(getApplication())
    }

    fun chooseStartOnBoot(on: Boolean) {
        startOnBoot = on
        store.startOnBoot = on
    }

    // ---------------- updates ----------------
    var updateState by mutableStateOf<UpdateState>(UpdateState.Idle)
        private set
    var confirmUpdate by mutableStateOf<Updater.Info?>(null)

    fun checkUpdate(silent: Boolean) {
        if (updateState is UpdateState.Checking || updateState is UpdateState.Downloading) return
        if (!silent) updateState = UpdateState.Checking
        viewModelScope.launch(Dispatchers.IO) {
            val result = runCatching { Updater.check(BuildConfig.VERSION_NAME) }
            withContext(Dispatchers.Main) {
                val info = result.getOrNull()
                updateState = when {
                    info != null -> UpdateState.Available(info)
                    silent -> UpdateState.Idle
                    result.isFailure -> UpdateState.Failed
                    else -> UpdateState.UpToDate
                }
                if (!silent && info == null) {
                    delay(4000)
                    if (updateState is UpdateState.UpToDate || updateState is UpdateState.Failed) updateState = UpdateState.Idle
                }
            }
        }
    }

    fun installUpdate(info: Updater.Info) {
        confirmUpdate = null
        updateState = UpdateState.Downloading(0)
        viewModelScope.launch(Dispatchers.IO) {
            val result = runCatching {
                Updater.download(getApplication(), info) { p -> updateState = UpdateState.Downloading(p) }
            }
            withContext(Dispatchers.Main) {
                result.onSuccess { file ->
                    runCatching { client?.logout() } // free the modem's single login before the app is replaced
                    val started = Updater.install(getApplication(), file)
                    updateState = UpdateState.Available(info)
                    if (!started) _messages.tryEmit("Allow \"Install unknown apps\" for Husnexa Net Control, then press Update again.")
                }.onFailure {
                    updateState = UpdateState.Available(info)
                    _messages.tryEmit("Update failed: ${(it.message ?: it.javaClass.simpleName).trimEnd('.')}. The current version is unchanged.")
                }
            }
        }
    }

    init {
        if (autoScan) chooseAutoScan(true)
        if (store.showNotification) runCatching { KeepAliveService.start(app) }
        viewModelScope.launch {
            delay(4000) // quiet check shortly after start, like the desktop app
            checkUpdate(silent = true)
        }
    }

    override fun onCleared() {
        // free the modem's single login session when the app is closed (same as the desktop app does)
        val c = client
        if (c != null && c.loggedIn) Thread { runCatching { c.logout() } }.start()
        super.onCleared()
    }
}
