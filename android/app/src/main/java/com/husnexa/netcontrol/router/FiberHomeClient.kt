package com.husnexa.netcontrol.router

import android.net.Network
import com.husnexa.netcontrol.net.Http
import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/** The modem answered the device list with an error: almost always because it ended our login (it allows one and times it out). */
class SessionLostException(message: String) : IOException(message)

/**
 * Client for the FiberHome SR1041E modem (`/cgi-bin/JSONAPI`), the same protocol the desktop app uses.
 * Block = Wi-Fi black list + LAN MAC filter + an 8 Kbps throttle (the lists alone do not stop 2.4 GHz clients).
 * Every call is blocking: run it off the main thread.
 */
class FiberHomeClient(baseUrl: String, private val network: Network?) {

    val baseUrl: String = baseUrl.trim().trimEnd('/')
    private var uuid = "qwertyuiopasdfghjklzxcvbnm"
    var loggedIn = false
        private set
    var username = ""
        private set
    private val cookies = LinkedHashMap<String, String>()

    // ---- transport ----

    private fun hmacHex(key: ByteArray, data: ByteArray): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(key, "HmacSHA256"))
        return mac.doFinal(data).joinToString("") { "%02x".format(it) }
    }

    private fun postJson(payload: JSONObject, sign: Boolean = true): JSONObject {
        val body = payload.toString()
        val headers = linkedMapOf(
            "Content-Type" to "application/json",
            "Accept" to "application/json, text/plain, */*",
        )
        if (sign) headers["X-XSRF-TOKEN"] = hmacHex(uuid.toByteArray(), body.toByteArray())
        if (cookies.isNotEmpty()) headers["Cookie"] = cookies.entries.joinToString("; ") { "${it.key}=${it.value}" }
        val resp = Http.request("$baseUrl/cgi-bin/JSONAPI", "POST", headers, body, 6000, network)
        resp.setCookies.forEach { c ->
            val pair = c.substringBefore(';')
            val name = pair.substringBefore('=').trim()
            if (name.isNotEmpty()) cookies[name] = pair.substringAfter('=', "").trim()
        }
        if (resp.code >= 400) return JSONObject().put("ret", -1).put("_http", resp.code) // 403 = not allowed on this firmware
        return parseBody(resp.body)
    }

    private fun cmd(name: String, vararg extra: Pair<String, Any?>, key: String = "cmdType", sign: Boolean = true): JSONObject {
        val o = JSONObject().put(key, name)
        extra.forEach { (k, v) -> o.put(k, v) }
        return postJson(o, sign)
    }

    // ---- session ----

    fun login(user: String, password: String): ActionResult {
        val pwHmac = hmacHex("fiberhome".toByteArray(), password.toByteArray())
        val data = try {
            cmd("SET_WEB_LOGIN", "username" to user, "password" to pwHmac, sign = false)
        } catch (e: IOException) {
            return ActionResult(false, "Router unreachable: ${e.message ?: e.javaClass.simpleName}")
        } catch (e: Exception) {
            return ActionResult(false, "Login error: ${e.message ?: e.javaClass.simpleName}")
        }
        if (data.isOk()) {
            uuid = data.optString("uuid", uuid).ifEmpty { uuid }
            loggedIn = true
            username = user
            return ActionResult(true, "Logged in successfully")
        }
        val code = data.opt("errCode")?.toString()?.toDoubleOrNull()?.toInt()
        val wait = data.opt("waitTime")?.toString()?.toDoubleOrNull()?.toInt()
        return when (code) {
            3 -> ActionResult(
                false,
                "This router already has someone logged in (maybe your browser tab). Log out there, close it, and retry" +
                    (if (wait != null && wait > 0) " in ${wait}s." else "."),
            )
            4 -> ActionResult(false, "This account has no permission to log in to the router.")
            7 -> ActionResult(
                false,
                "Too many wrong attempts - the router locked login. Wait " +
                    (if (wait != null && wait > 0) "${wait / 60} min" else "a few minutes") + " and retry.",
            )
            else -> ActionResult(false, "Login failed (ret=${data.opt("ret")}, errCode=$code) - wrong username/password?")
        }
    }

    /** Frees the modem's single login session (same command the web page sends). */
    fun logout() {
        if (!loggedIn) return
        try {
            cmd("SET_WEB_LOGOUT")
        } catch (_: Exception) {
        }
        loggedIn = false
    }

    // ---- reads ----

    private fun getMacFilter() = cmd("GET_MAC_FILTER")
    private fun getWlanFilter() = cmd("GET_MAP_MAC_FILTER")
    private fun getRatelimit() = cmd("GET_RATELMIT", key = "CmdType")

    private fun blockedSet(mf: JSONObject): Set<String> {
        val out = linkedSetOf<String>()
        if (mf.isOk() && mf.opt("MACFEnable").truthy() && mf.optInt("macFiterMode", 2) != 1) {
            mf.optJSONArray("macBlackLists")?.forEachObject { item ->
                val m = item.macOf()
                if (m.isNotEmpty() && item.optOrTrue("Enable")) out += m
            }
        }
        return out
    }

    private fun wlanBlockedSet(wf: JSONObject): Set<String> {
        val out = linkedSetOf<String>()
        val enabled = wf.opt("MACFEnable").let { it != null && it != JSONObject.NULL && it.truthy() }
        if (wf.isOk() && enabled && wf.optInt("macFiterMode", 1) != 2) {
            wf.optJSONArray("mapmacLists")?.forEachObject { item ->
                val m = item.macOf()
                if (m.isNotEmpty() && item.optOrTrue("Enable")) out += m
            }
        }
        return out
    }

    private fun parseRateMap(raw: String): LinkedHashMap<String, Int> {
        val out = LinkedHashMap<String, Int>()
        for (part in raw.split(",")) {
            if ('/' !in part) continue
            val k = part.substringBefore('/').trim().lowercase()
            val v = part.substringAfter('/').trim().toDoubleOrNull()?.toInt() ?: continue
            out[k] = v
        }
        return out
    }

    fun getDevices(): List<RouterDevice> {
        val topo = cmd("GET_DEVICES_TOPO")
        val rawList = topo.optJSONArray("lanDeviceLists")
        val blocked = blockedSet(getMacFilter()) + wlanBlockedSet(getWlanFilter())

        val rl = getRatelimit()
        val ds = if (rl.isOk()) parseRateMap(rl.optString("MacLimitDown", "")) else LinkedHashMap()
        val us = if (rl.isOk()) parseRateMap(rl.optString("MacLimitUp", "")) else LinkedHashMap()

        val devices = ArrayList<RouterDevice>()
        val seen = HashSet<String>()
        rawList?.forEachObject { item ->
            val mac = item.optString("MACAddress", "").uppercase()
            if (mac.isEmpty()) return@forEachObject
            seen += mac
            val devName = item.optString("DevName", "").trim()
            val hostName = item.optString("HostName", "").trim()
            val name = if (devName.isNotEmpty() && !devName.equals("unknown", true)) devName
            else hostName.ifEmpty { "Unnamed Device" }
            val access = item.optString("AccessType", "")
            val conn = when {
                access.equals("ethernet", true) -> "LAN"
                access.isNotEmpty() -> "Wi-Fi $access"
                else -> ""
            }
            devices += RouterDevice(
                index = devices.size, name = name, mac = mac, ip = item.optString("IPAddress", "-").ifEmpty { "-" },
                maxDsKbps = ds[mac.lowercase()] ?: 0, maxUsKbps = us[mac.lowercase()] ?: 0,
                isBlocked = mac in blocked, connType = conn,
            )
        }
        for (b in (blocked - seen).sorted()) {
            devices += RouterDevice(
                index = devices.size, name = "Blocked Device (Offline)", mac = b, ip = "-",
                maxDsKbps = ds[b.lowercase()] ?: 0, maxUsKbps = us[b.lowercase()] ?: 0,
                isBlocked = true, connType = "Offline",
            )
        }
        if (devices.isEmpty() && !topo.isOk()) {
            throw SessionLostException("Router did not return a device list (ret=${topo.opt("ret")}, http=${topo.opt("_http")})")
        }
        return devices
    }

    // ---- block / unblock ----

    fun blockMac(mac: String): ActionResult {
        val m = mac.uppercase().trim()
        val l = blockWlan(m)
        val w = blockWired(m)
        val t = try {
            setSpeedLimitMac(m, BLOCK_KBPS, BLOCK_KBPS)
        } catch (e: Exception) {
            ActionResult(false, "${e.javaClass.simpleName}: ${e.message}")
        }
        return if (l.ok || w.ok || t.ok) {
            ActionResult(
                true,
                "Blocked $m  [Wi-Fi list: ${if (l.ok) "OK" else "failed"}, LAN filter: ${if (w.ok) "OK" else "failed"}, " +
                    "throttle $BLOCK_KBPS Kbps: ${if (t.ok) "OK" else "failed (${t.message})"}]",
            )
        } else ActionResult(false, "${l.message} | ${w.message} | ${t.message}")
    }

    fun unblockMac(mac: String): ActionResult {
        val m = mac.uppercase().trim()
        val l = unblockWlan(m)
        val w = unblockWired(m)
        var tOk = true
        try { // remove the block throttle, but keep a speed limit the user set on purpose
            val rl = getRatelimit()
            val low = m.lowercase()
            val down = parseRateMap(rl.optString("MacLimitDown", ""))[low]
            val up = parseRateMap(rl.optString("MacLimitUp", ""))[low]
            if (down == BLOCK_KBPS || up == BLOCK_KBPS) tOk = setSpeedLimitMac(m, 0, 0).ok
        } catch (_: Exception) {
            tOk = false
        }
        return if (l.ok && w.ok && tOk) ActionResult(true, "Unblocked $m")
        else ActionResult(false, "${l.message} | ${w.message}" + if (tOk) "" else " | could not remove the block throttle")
    }

    private fun blockWlan(mac: String): ActionResult {
        var wf = getWlanFilter()
        if (!wf.isOk()) return ActionResult(false, "Wi-Fi list unreadable (ret=${wf.opt("ret")}, http=${wf.opt("_http")})")
        val enabled = wf.opt("MACFEnable").let { it != null && it != JSONObject.NULL && it.truthy() }
        if (wf.optInt("macFiterMode", 1) == 2 && enabled) {
            return ActionResult(false, "Wi-Fi MAC list is in Whitelist mode; switch to Blacklist in the modem first")
        }
        if (mac in wlanBlockedSet(wf)) return ActionResult(true, "already in Wi-Fi block list")
        if (!enabled) {
            val r = cmd("SET_MAP_MAC_FILTER_ENABLE", "MACFEnable" to true)
            if (!r.isOk()) return ActionResult(false, "Could not enable Wi-Fi MAC list (ret=${r.opt("ret")})")
            wf = getWlanFilter()
        }
        if (wf.optInt("macFiterMode", 0) != 1) cmd("SET_MAP_MAC_FILTER_MODE", "macFiterMode" to 1)
        val res = cmd("ADD_MAP_MAC_FILTER", "MAC" to mac, "macFiterMode" to 1)
        return if (mac in wlanBlockedSet(getWlanFilter())) ActionResult(true, "added to Wi-Fi block list")
        else ActionResult(false, "Wi-Fi list did not save $mac (ret=${res.opt("ret")})")
    }

    private fun unblockWlan(mac: String): ActionResult {
        val wf = getWlanFilter()
        if (!wf.isOk()) return ActionResult(false, "Wi-Fi list unreadable (ret=${wf.opt("ret")}, http=${wf.opt("_http")})")
        var idx: Any? = null
        wf.optJSONArray("mapmacLists")?.forEachObject { if (idx == null && it.macOf() == mac) idx = it.opt("index") }
        if (idx == null) return ActionResult(true, "not in Wi-Fi list")
        val res = cmd("DEL_MAP_MAC_FILTER", "index" to idx, "macFiterMode" to 1)
        val still = HashSet<String>()
        getWlanFilter().optJSONArray("mapmacLists")?.forEachObject { still += it.macOf() }
        return if (mac in still) ActionResult(false, "Wi-Fi list did not remove $mac (ret=${res.opt("ret")})")
        else ActionResult(true, "removed from Wi-Fi list")
    }

    private fun blockWired(mac: String): ActionResult {
        val mf = getMacFilter()
        if (!mf.isOk()) return ActionResult(false, "Could not read MAC filter settings (ret=${mf.opt("ret")}, http=${mf.opt("_http")}).")
        var mode = mf.optInt("macFiterMode", 2)
        if (mode == 1) return ActionResult(false, "Router MAC Filter is in Whitelist mode; switch it to Blacklist in the router first.")
        if (mac in blockedSet(mf)) return ActionResult(true, "$mac is already blocked.")
        if (mode != 2) {
            val r = cmd("SET_MAC_FILTER_MODE", "macFiterMode" to 2)
            if (!r.isOk()) return ActionResult(false, "Could not switch MAC filter to Blacklist (ret=${r.opt("ret")}).")
            mode = 2
        }
        if (!mf.opt("MACFEnable").truthy()) {
            val en = cmd("SET_MAC_FILTER_ENABLE", "MACFEnable" to true)
            if (!en.isOk()) return ActionResult(false, "Failed to enable MAC Filter (ret=${en.opt("ret")}).")
        }
        val res = cmd("ADD_MAC_FILTER", "Enable" to true, "MAC" to mac, "macFiterMode" to mode)
        return if (mac in blockedSet(getMacFilter())) ActionResult(true, "Blocked $mac")
        else ActionResult(false, "Router did not save the block for $mac (ret=${res.opt("ret")}).")
    }

    private fun unblockWired(mac: String): ActionResult {
        val mf = getMacFilter()
        if (!mf.isOk()) return ActionResult(false, "Could not read MAC filter settings (ret=${mf.opt("ret")}, http=${mf.opt("_http")}).")
        val mode = mf.optInt("macFiterMode", 2)
        var index: Any? = null
        mf.optJSONArray("macBlackLists")?.forEachObject { if (index == null && it.macOf() == mac) index = it.opt("index") }
        if (index == null) return ActionResult(true, "$mac is already unblocked.")
        val res = cmd("DEL_MAC_FILTER", "index" to index, "macFiterMode" to mode)
        val still = HashSet<String>()
        getMacFilter().optJSONArray("macBlackLists")?.forEachObject { still += it.macOf() }
        return if (mac in still) ActionResult(false, "Router did not remove $mac from the block list (ret=${res.opt("ret")}).")
        else ActionResult(true, "Unblocked $mac")
    }

    // ---- speed limit (per MAC, Kbps; the modem keeps at most 5 rules per direction) ----

    fun setSpeedLimitMac(mac: String, dlKbps: Int, ulKbps: Int): ActionResult {
        val macL = mac.lowercase().trim()
        val rl = getRatelimit()
        if (!rl.isOk()) return ActionResult(false, "Could not read speed-limit settings (ret=${rl.opt("ret")}, http=${rl.opt("_http")}).")

        if (!rl.opt("Enable").truthy() && (dlKbps > 0 || ulKbps > 0)) {
            val r = cmd("SET_RATELIMIT_ENABLE", "Enable" to true, key = "CmdType")
            if (!r.isOk()) return ActionResult(false, "Could not enable Ratelimit (ret=${r.opt("ret")}).")
        }

        for ((direction, keyMode, keyMac, want) in listOf(
            Dir(2, "ModeDown", "MacLimitDown", dlKbps),
            Dir(1, "ModeUp", "MacLimitUp", ulKbps),
        )) {
            var rates = parseRateMap(rl.optString(keyMac, ""))
            val modeIsMac = rl.opt(keyMode)?.toString() == "2"
            if (want > 0) {
                if (!modeIsMac) {
                    val r = cmd("SET_RATELIMIT_TYPE", "ratelimitDirection" to direction, "Mode" to 2, key = "CmdType")
                    if (!r.isOk()) return ActionResult(false, "Could not switch limit mode to MAC (ret=${r.opt("ret")}).")
                    rates = LinkedHashMap()
                }
                if (macL !in rates && rates.size >= 5) {
                    return ActionResult(false, "Router allows at most 5 speed-limit rules per direction; remove one first.")
                }
                rates[macL] = want
            } else {
                rates.remove(macL)
            }
            if (want <= 0 && !modeIsMac) continue
            val table = rates.entries.joinToString(",") { "${it.key}/${it.value}" }
            val r = cmd("SET_RATELIMIT", "ratelimitDirection" to direction, "Mode" to 2, "mac" to table, key = "CmdType")
            if (!r.isOk()) return ActionResult(false, "Router rejected the speed limit (ret=${r.opt("ret")}, http=${r.opt("_http")}).")
        }

        val v = getRatelimit()
        val vDown = parseRateMap(v.optString("MacLimitDown", ""))
        val vUp = parseRateMap(v.optString("MacLimitUp", ""))
        if (dlKbps > 0 && macL !in vDown) return ActionResult(false, "Router did not save the speed limit for ${mac.uppercase()}.")
        if (dlKbps <= 0 && ulKbps <= 0 && (macL in vDown || macL in vUp)) {
            return ActionResult(false, "Router did not remove the speed limit for ${mac.uppercase()}.")
        }
        return ActionResult(
            true,
            if (dlKbps > 0) "Set $dlKbps Kbps limit on ${mac.uppercase()}" else "Removed speed limit on ${mac.uppercase()}",
        )
    }

    private data class Dir(val direction: Int, val keyMode: String, val keyMac: String, val want: Int)

    // ---- Wi-Fi name / password (same commands as the modem's own Wi-Fi page) ----

    private var keyPhrase: String? = null

    /** The key the modem's page uses to hide passwords; it is published by GET_WEB_INIT_CFG. */
    private fun phrase(): String? {
        keyPhrase?.let { return it }
        val cfg = cmd("GET_WEB_INIT_CFG")
        val p = if (cfg.isOk()) ModemCrypto.passphrase(cfg.optString("acsRandom", "")) else null
        keyPhrase = p
        return p
    }

    private fun readWlan(index: String): JSONObject? {
        val r = cmd("GET_WLAN", "ssidIndex" to index)
        return if (r.isOk() && r.optString("SSID", "").isNotEmpty()) r else null
    }

    /** The Wi-Fi names the modem broadcasts (2.4 GHz is SSID1, 5 GHz is SSID5), with their current passwords. */
    fun getWifi(): List<WifiNetwork> {
        val key = phrase()
        val out = ArrayList<WifiNetwork>()
        for ((index, band) in listOf("SSID1" to "2.4 GHz", "SSID5" to "5 GHz")) {
            val w = readWlan(index) ?: continue
            val mode = authModeOf(w)
            val pass = if (key != null) ModemCrypto.decrypt(w.optString("KeyPassphrase", ""), key).orEmpty() else ""
            out += WifiNetwork(index, band, w.optString("SSID"), w.opt("Enable").truthy(), pass, mode, w.opt("RadioEnabled").let { it == null || it.truthy() })
        }
        return out
    }

    /** The page shows "11i" as "WPA2" and sends the shown name back. */
    private fun authModeOf(w: JSONObject): String = w.optString("BeaconType", "").let { if (it == "11i") "WPA2" else it }

    fun setWifiName(index: String, name: String): ActionResult {
        val bytes = name.toByteArray(Charsets.UTF_8).size
        if (bytes < 1 || bytes > 32) return ActionResult(false, "A Wi-Fi name must be 1 to 32 bytes long.")
        val w = readWlan(index) ?: return ActionResult(false, "Could not read this Wi-Fi from the modem.")
        val r = cmd(
            "SET_WLAN",
            "ssidIndex" to index, "Enable" to w.opt("Enable"), "noHiddenSSID" to w.opt("noHiddenSSID"),
            "Isolation" to w.opt("Isolation"), "Standard" to w.opt("Standard"), "bandwidth" to "0",
            "shortGI" to w.opt("shortGI"), "SSID" to name, "setType" to "Basic",
        )
        return if (r.isOk()) ActionResult(true, "Wi-Fi name changed to \"$name\".")
        else ActionResult(false, "The modem refused the new name (ret=${r.opt("ret")}).")
    }

    fun setWifiPassword(index: String, password: String): ActionResult {
        val bytes = password.toByteArray(Charsets.UTF_8).size
        if (bytes < 8 || bytes > 63) return ActionResult(false, "A Wi-Fi password must be 8 to 63 characters.")
        if (password.any { it.code !in 0x20..0x7e }) return ActionResult(false, "Use only English letters, digits and common symbols in the Wi-Fi password.")
        val key = phrase() ?: return ActionResult(false, "The modem did not give the key needed to change the password.")
        val w = readWlan(index) ?: return ActionResult(false, "Could not read this Wi-Fi from the modem.")
        val mode = authModeOf(w)
        if (mode == "None" || mode == "Basic" || mode.isEmpty()) {
            return ActionResult(false, "This Wi-Fi is open or uses old WEP security; change that in the modem's own page.")
        }
        val algorithm = w.optString("WPAEncryptionModes", "").let { if (it == "WEP" || it.isEmpty()) "AESEncryption" else it }
        val r = cmd(
            "SET_WLAN",
            "ssidIndex" to index, "BeaconType" to mode, "setType" to "Security",
            "KeyPassphrase" to ModemCrypto.encrypt(password, key),
            "WPAEncryptionModes" to algorithm, "BasicAuthenticationMode" to "",
        )
        return if (r.isOk()) ActionResult(true, "Wi-Fi password changed.")
        else ActionResult(false, "The modem refused the new password (ret=${r.opt("ret")}).")
    }

    /** Reads the Wi-Fi back to confirm a change; null when the modem is unreachable (Wi-Fi restarting). */
    fun wifiNow(index: String): WifiNetwork? = try {
        getWifi().firstOrNull { it.index == index }
    } catch (_: IOException) {
        null
    }

    // ---- the modem's own login password ----

    fun changeLoginPassword(oldPassword: String, newPassword: String): ActionResult {
        val bytes = newPassword.toByteArray(Charsets.UTF_8).size
        if (bytes < 8 || bytes > 32) return ActionResult(false, "The new password must be 8 to 32 characters.")
        if (newPassword.any { it.code !in 0x21..0x7e }) return ActionResult(false, "Use only English letters, digits and symbols, no spaces.")
        if (!newPassword.any { it.isDigit() } || !newPassword.any { it.isLetter() } || newPassword.all { it.isLetterOrDigit() }) {
            return ActionResult(false, "The modem needs a letter, a digit and a symbol (like @ or #) in the new password.")
        }
        val key = phrase() ?: return ActionResult(false, "The modem did not give the key needed to change the password.")
        val r = cmd(
            "SET_WEB_ACCOUNT_PASSWORD",
            "accountType" to 0, "newName" to "",
            "oldPassword" to ModemCrypto.encrypt(oldPassword, key), "newPassword" to ModemCrypto.encrypt(newPassword, key),
        )
        return when {
            r.isOk() -> { loggedIn = false; ActionResult(true, "Modem password changed. Log in again with the new password.") }
            (r.opt("ret") as? Number)?.toInt() == -2 -> ActionResult(false, "The current password is not correct.")
            else -> ActionResult(false, "The modem refused the change (ret=${r.opt("ret")} ${r.optString("errorMsg", "")}).".replace(" )", ")"))
        }
    }

    // ---- restart + Wi-Fi radio switch ----

    /** The modem drops the connection while it restarts, so a dropped answer counts as "started". */
    fun reboot(): ActionResult {
        val r = try {
            cmd("reboot")
        } catch (_: IOException) {
            JSONObject().put("ret", 0)
        }
        if (!r.isOk()) return ActionResult(false, "The modem refused to restart (ret=${r.opt("ret")}).")
        loggedIn = false
        return ActionResult(true, "The modem is restarting.")
    }

    /** Switches a whole Wi-Fi band on or off (the radio), like the switch on the modem's Wi-Fi page. */
    fun setWifiRadio(index: String, on: Boolean): ActionResult {
        val r = cmd("SET_WLAN", "setType" to "OnlyEnabled", "RadioEnabled" to on, "ssidIndex" to index)
        return if (r.isOk()) ActionResult(true, if (on) "Wi-Fi switched on." else "Wi-Fi switched off.")
        else ActionResult(false, "The modem refused (ret=${r.opt("ret")}).")
    }

    // ---- parental control: schedules of allowed internet time, assigned to devices ----

    fun getParental(): Parental {
        val r = cmd("GET_PARENTAL_CONTROLS")
        if (!r.isOk()) throw IOException("The modem did not return the parental control settings (ret=${r.opt("ret")}).")
        val macs = ArrayList<ParentalMac>()
        r.optJSONArray("mac_lists")?.forEachObject {
            macs += ParentalMac(it.opt("index"), it.optString("MACAddress").uppercase(), it.optString("Description"), it.opt("TemplateInst")?.toString().orEmpty())
        }
        val templates = ArrayList<ParentalTemplate>()
        r.optJSONArray("temp_lists")?.forEachObject { t ->
            val id = t.opt("index")
            val durations = ArrayList<ParentalTime>()
            t.optJSONArray("Duration")?.forEachObject {
                durations += ParentalTime(it.opt("index"), it.optString("StartTime"), it.optString("EndTime"), it.optString("RepeatDay"))
            }
            templates += ParentalTemplate(id, t.optString("Name"), durations, macs.filter { it.template == id?.toString() })
        }
        return Parental(r.opt("enable").truthy(), templates)
    }

    private fun done(r: JSONObject, ok: String) =
        if (r.isOk()) ActionResult(true, ok) else ActionResult(false, "The modem refused (ret=${r.opt("ret")}).")

    fun setParentalEnabled(on: Boolean) = done(cmd("SET_PARENTAL_CONTROLS_ENABLE", "ParctlEnable" to on), if (on) "Parental control is on." else "Parental control is off.")

    fun addSchedule(name: String): ActionResult {
        if (name.isEmpty() || !name.all { it.isLetterOrDigit() && it.code < 128 || it == '-' || it == '_' }) {
            return ActionResult(false, "Use English letters, digits, - or _ in the schedule name.")
        }
        return done(cmd("ADD_PARENTAL_CONTROLS_TEMP", "Name" to name), "Schedule \"$name\" added.")
    }

    fun deleteSchedule(index: Any?) = done(cmd("DEL_PARENTAL_CONTROLS_TEMP", "index" to index), "Schedule deleted.")

    /** [days]: 0 = Monday ... 6 = Sunday. The modem wants names such as "Mon,Tue". */
    fun addTime(schedule: Any?, start: String, end: String, days: Set<Int>): ActionResult {
        val clock = Regex("([01]\\d|2[0-3]):[0-5]\\d")
        if (!clock.matches(start) || !clock.matches(end)) return ActionResult(false, "Write the times as 24-hour HH:MM, for example 08:00.")
        if (start >= end) return ActionResult(false, "The end time must be later than the start time (a time across midnight needs two entries).")
        if (days.isEmpty()) return ActionResult(false, "Pick at least one day.")
        val names = listOf("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
        val repeat = days.sorted().joinToString(",") { names[it] }
        return done(
            cmd("ADD_PARENTAL_CONTROLS_DURATION", "StartTime" to start, "EndTime" to end, "RepeatDay" to repeat, "tindex" to schedule),
            "Time added.",
        )
    }

    fun deleteTime(schedule: Any?, index: Any?) = done(cmd("DEL_PARENTAL_CONTROLS_DURATION", "tindex" to schedule, "index" to index), "Time removed.")

    fun addParentalDevice(schedule: Any?, mac: String, description: String): ActionResult {
        val clean = description.filter { it.isLetterOrDigit() && it.code < 128 || it == '-' || it == '_' }.take(30)
        return done(
            cmd("ADD_PARENTAL_CONTROLS_MAC", "MACAddress" to mac.uppercase(), "TemplateInst" to schedule, "Description" to clean),
            "Device added.",
        )
    }

    fun removeParentalDevice(index: Any?) = done(cmd("DEL_PARENTAL_CONTROLS_MAC", "index" to index), "Device removed.")

    // ---- internet speed test run by the modem itself ----

    fun startSpeedTest(): ActionResult {
        val r = cmd("TRIGER_SPEEDTESR", "url" to "")
        return if (r.isOk()) ActionResult(true, "started") else ActionResult(false, "The modem would not start a speed test (ret=${r.opt("ret")}).")
    }

    /** One look at a running test. Speeds are in Mbps; progress 5 means that direction is finished. */
    fun speedTestStep(upload: Boolean): SpeedStep {
        val r = cmd("GET_SPEEDTEST_RESULT", "direction" to if (upload) "up" else "down")
        if (!r.isOk()) return SpeedStep(null, 0, null, false)
        val progress = r.opt("progress")?.toString()?.toDoubleOrNull()?.toInt() ?: 0
        val now = r.optString("speedvalue", "").toDoubleOrNull()
        val avg = r.optString("speedaverage", "").toDoubleOrNull()
        return SpeedStep(now, progress, avg, true)
    }

    companion object {
        const val BLOCK_KBPS = 8 // speed a "blocked" device is squeezed to
    }
}

data class WifiNetwork(
    val index: String, // SSID1 / SSID5
    val band: String,
    val ssid: String,
    val enabled: Boolean,
    val password: String,
    val security: String,
    val radioOn: Boolean = true,
)

data class ParentalTime(val index: Any?, val start: String, val end: String, val days: String)
data class ParentalMac(val index: Any?, val mac: String, val description: String, val template: String)
data class ParentalTemplate(val index: Any?, val name: String, val times: List<ParentalTime>, val devices: List<ParentalMac>)
data class Parental(val enabled: Boolean, val schedules: List<ParentalTemplate>)

data class SpeedStep(val now: Double?, val progress: Int, val average: Double?, val ok: Boolean) {
    val done get() = progress >= 5
}

// ---- JSON helpers (same tolerance as the desktop client) ----

internal fun parseBody(input: String): JSONObject {
    var raw = input.replace("_point_", ".")
    val head = "Content-type: application/json"
    val pos = raw.indexOf(head)
    if (pos >= 0) raw = raw.substring(pos + head.length)
    raw = raw.trim()
    if (raw.isEmpty()) return JSONObject()
    try {
        return JSONObject(raw)
    } catch (_: JSONException) {
    }
    val start = raw.indexOf('{')
    val end = raw.lastIndexOf('}')
    if (start >= 0 && end > start) {
        try {
            return JSONObject(raw.substring(start, end + 1))
        } catch (_: JSONException) {
        }
    }
    return JSONObject().put("_unparsed", raw.take(300))
}

internal fun JSONObject.isOk(): Boolean = (opt("ret") as? Number)?.toInt() == 0

internal fun Any?.truthy(): Boolean = when (this) {
    null, JSONObject.NULL -> false
    is Boolean -> this
    is Number -> this.toDouble() != 0.0
    is String -> this.isNotEmpty() && this != "0" && !this.equals("false", ignoreCase = true)
    else -> true
}

internal fun JSONObject.optOrTrue(key: String): Boolean = if (has(key)) opt(key).truthy() else true

internal fun JSONObject.macOf(): String =
    (optString("MAC", "").ifEmpty { optString("MACAddress", "") }).uppercase()

internal inline fun org.json.JSONArray.forEachObject(block: (JSONObject) -> Unit) {
    for (i in 0 until length()) optJSONObject(i)?.let(block)
}
