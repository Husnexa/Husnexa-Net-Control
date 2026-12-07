package com.husnexa.netcontrol

import com.husnexa.netcontrol.router.ModemCrypto
import org.json.JSONArray
import org.json.JSONObject
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/** A stand-in for the FiberHome modem: same JSON commands, same HMAC rules. Test credentials only. */
class FakeModem(var password: String = "test1234") {
    val uuid = "fakeuuid1234567890"
    val acsRandom = "VAf8XIVE3jdDEL2E2HVFd5dI5zVEA"
    class Wlan(var ssid: String, var password: String)
    val wlan = mapOf("SSID1" to Wlan("Home-2G", "oldpass2G!"), "SSID5" to Wlan("Home-5G", "oldpass5G!"))
    var lastWlanRequest: JSONObject? = null
    var rebooted = false
    var radioOn = true
    var parentalOn = false
    var pNext = 0
    class PTime(val index: Int, val start: String, val end: String, val days: String)
    class PTemp(val index: Int, val name: String, val times: MutableList<PTime> = mutableListOf())
    class PMac(val index: Int, val mac: String, val tmpl: Int, val desc: String)
    val pTemps = mutableListOf<PTemp>()
    val pMacs = mutableListOf<PMac>()
    var speedPolls = 0
    var logged = false
    var loginErrCode: Int? = null // force a login failure with this errCode
    var loginWait = 0
    var rejectedRequests = 0

    var macEnabled = false
    var macMode = 2
    val macList = mutableListOf<String>()
    var wlanEnabled = false
    var wlanMode = 1
    val wlanList = mutableListOf<String>()
    var rlEnabled = false
    var down = LinkedHashMap<String, Int>()
    var up = LinkedHashMap<String, Int>()
    var modeDown = 0
    var modeUp = 0

    val devices = listOf(
        dev("Test-Laptop", "", "AA:BB:CC:00:00:01", "192.168.100.11", "5G"),
        dev("unknown", "tv-livingroom", "AA:BB:CC:00:00:02", "192.168.100.12", "2.4G"),
        dev("Desktop-PC", "", "AA:BB:CC:00:00:04", "192.168.100.14", "ethernet"),
    )

    private fun dev(name: String, host: String, mac: String, ip: String, access: String) =
        JSONObject().put("DevName", name).put("HostName", host).put("MACAddress", mac).put("IPAddress", ip).put("AccessType", access)

    private val server = MiniHttpServer { _, headers, raw ->
        val req = JSONObject(String(raw))
        val cmd = req.optString("cmdType", req.optString("CmdType"))
        val res: JSONObject? = if (cmd != "SET_WEB_LOGIN") {
            val want = hmac(uuid.toByteArray(), raw)
            if (headers["x-xsrf-token"] != want || !logged) null else handle(cmd, req)
        } else handle(cmd, req)
        if (res == null) {
            rejectedRequests++
            MiniHttpServer.Reply(403)
        } else MiniHttpServer.Reply(200, res.toString().toByteArray(), mapOf("Content-Type" to "application/json", "Set-Cookie" to "sid=abc; Path=/"))
    }
    val url: String get() = "http://127.0.0.1:${server.port}"

    private fun hmac(key: ByteArray, data: ByteArray): String {
        val m = Mac.getInstance("HmacSHA256")
        m.init(SecretKeySpec(key, "HmacSHA256"))
        return m.doFinal(data).joinToString("") { "%02x".format(it) }
    }

    fun stop() = server.stop()
    private val ok get() = JSONObject().put("ret", 0)

    private fun rate(m: Map<String, Int>) = m.entries.joinToString(",") { "${it.key}/${it.value}" }
    private fun parse(s: String?): LinkedHashMap<String, Int> {
        val out = LinkedHashMap<String, Int>()
        (s ?: "").split(",").forEach { p -> if ('/' in p) out[p.substringBefore('/').trim().lowercase()] = p.substringAfter('/').toDouble().toInt() }
        return out
    }

    private fun list(l: List<String>) = JSONArray().also { a -> l.forEachIndexed { i, m -> a.put(JSONObject().put("index", i).put("MAC", m).put("Enable", true)) } }

    private fun handle(cmd: String, r: JSONObject): JSONObject = when (cmd) {
        "SET_WEB_LOGIN" -> when {
            loginErrCode != null -> JSONObject().put("ret", 1).put("errCode", loginErrCode).put("waitTime", loginWait)
            r.optString("password") != hmac("fiberhome".toByteArray(), password.toByteArray()) -> JSONObject().put("ret", 1).put("errCode", 1)
            else -> { logged = true; ok.put("uuid", uuid) }
        }
        "SET_WEB_LOGOUT" -> { logged = false; ok }
        "GET_WEB_INIT_CFG" -> ok.put("acsRandom", acsRandom)
        "GET_WLAN" -> wlan[r.optString("ssidIndex")]?.let { w ->
            ok.put("SSID", w.ssid).put("Enable", true).put("noHiddenSSID", true).put("Isolation", false).put("Standard", "bgn")
                .put("shortGI", 4).put("RadioEnabled", radioOn).put("BeaconType", "11i").put("WPAEncryptionModes", "AESEncryption")
                .put("KeyPassphrase", ModemCrypto.encrypt(w.password, ModemCrypto.passphrase(acsRandom)!!))
        } ?: JSONObject().put("ret", -1)
        "SET_WLAN" -> {
            val w = wlan[r.optString("ssidIndex")]
            when {
                w == null -> JSONObject().put("ret", -1)
                r.optString("setType") == "OnlyEnabled" -> { radioOn = r.getBoolean("RadioEnabled"); ok }
                r.optString("setType") == "Basic" -> { w.ssid = r.getString("SSID"); lastWlanRequest = r; ok }
                r.optString("setType") == "Security" -> {
                    lastWlanRequest = r
                    val plain = ModemCrypto.decrypt(r.getString("KeyPassphrase"), ModemCrypto.passphrase(acsRandom)!!)
                    if (plain == null) JSONObject().put("ret", -1) else { w.password = plain; ok }
                }
                else -> JSONObject().put("ret", -1)
            }
        }
        "SET_WEB_ACCOUNT_PASSWORD" -> {
            val key = ModemCrypto.passphrase(acsRandom)!!
            val old = ModemCrypto.decrypt(r.getString("oldPassword"), key)
            if (old != password) JSONObject().put("ret", -2)
            else { password = ModemCrypto.decrypt(r.getString("newPassword"), key)!!; logged = false; ok }
        }
        "reboot" -> { rebooted = true; logged = false; ok }
        "GET_PARENTAL_CONTROLS" -> ok.put("enable", parentalOn)
            .put("host_data", JSONArray())
            .put("mac_lists", JSONArray().also { a -> pMacs.forEach { m -> a.put(JSONObject().put("index", m.index).put("MACAddress", m.mac).put("Description", m.desc).put("TemplateInst", m.tmpl)) } })
            .put("temp_lists", JSONArray().also { a ->
                pTemps.forEach { t ->
                    a.put(JSONObject().put("index", t.index).put("Name", t.name).put("Duration", JSONArray().also { d ->
                        t.times.forEach { x -> d.put(JSONObject().put("index", x.index).put("StartTime", x.start).put("EndTime", x.end).put("RepeatDay", x.days)) }
                    }))
                }
            })
        "SET_PARENTAL_CONTROLS_ENABLE" -> { parentalOn = r.optBoolean("ParctlEnable"); ok }
        "ADD_PARENTAL_CONTROLS_TEMP" -> { pNext++; pTemps += PTemp(pNext, r.getString("Name")); ok.put("index", pNext) }
        "DEL_PARENTAL_CONTROLS_TEMP" -> { pTemps.removeAll { it.index == r.getInt("index") }; pMacs.removeAll { it.tmpl == r.getInt("index") }; ok }
        "ADD_PARENTAL_CONTROLS_DURATION" -> {
            pNext++
            pTemps.first { it.index == r.getInt("tindex") }.times += PTime(pNext, r.getString("StartTime"), r.getString("EndTime"), r.getString("RepeatDay")); ok
        }
        "DEL_PARENTAL_CONTROLS_DURATION" -> { pTemps.first { it.index == r.getInt("tindex") }.times.removeAll { it.index == r.getInt("index") }; ok }
        "ADD_PARENTAL_CONTROLS_MAC" -> { pNext++; pMacs += PMac(pNext, r.getString("MACAddress"), r.getInt("TemplateInst"), r.getString("Description")); ok }
        "DEL_PARENTAL_CONTROLS_MAC" -> { pMacs.removeAll { it.index == r.getInt("index") }; ok }
        "TRIGER_SPEEDTESR" -> { speedPolls = 0; ok }
        "GET_SPEEDTEST_RESULT" -> {
            speedPolls++
            val up = r.optString("direction") == "up"
            val done = speedPolls >= 2
            ok.put("speedvalue", if (up) "20.50" else "91.25").put("progress", if (done) 5 else 2)
                .put("speedaverage", if (done) (if (up) "19.80" else "90.10") else "")
        }
        "GET_DEVICES_TOPO" -> ok.put("lanDeviceLists", JSONArray(devices))
        "GET_MAC_FILTER" -> ok.put("MACFEnable", macEnabled).put("macFiterMode", macMode).put("macBlackLists", list(macList))
        "SET_MAC_FILTER_ENABLE" -> { macEnabled = r.optBoolean("MACFEnable"); ok }
        "SET_MAC_FILTER_MODE" -> { macMode = r.optInt("macFiterMode"); ok }
        "ADD_MAC_FILTER" -> { macList += r.getString("MAC"); ok }
        "DEL_MAC_FILTER" -> { macList.removeAt(r.getInt("index")); ok }
        "GET_MAP_MAC_FILTER" -> ok.put("MACFEnable", wlanEnabled).put("macFiterMode", wlanMode).put("mapmacLists", list(wlanList))
        "SET_MAP_MAC_FILTER_ENABLE" -> { wlanEnabled = r.optBoolean("MACFEnable"); ok }
        "SET_MAP_MAC_FILTER_MODE" -> { wlanMode = r.optInt("macFiterMode"); ok }
        "ADD_MAP_MAC_FILTER" -> { wlanList += r.getString("MAC"); ok }
        "DEL_MAP_MAC_FILTER" -> { wlanList.removeAt(r.getInt("index")); ok }
        "GET_RATELMIT" -> ok.put("Enable", rlEnabled).put("ModeDown", modeDown).put("ModeUp", modeUp)
            .put("MacLimitDown", rate(down)).put("MacLimitUp", rate(up))
        "SET_RATELIMIT_ENABLE" -> { rlEnabled = r.optBoolean("Enable"); ok }
        "SET_RATELIMIT_TYPE" -> { if (r.getInt("ratelimitDirection") == 2) { modeDown = r.getInt("Mode"); down = LinkedHashMap() } else { modeUp = r.getInt("Mode"); up = LinkedHashMap() }; ok }
        "SET_RATELIMIT" -> { val t = parse(r.optString("mac")); if (r.getInt("ratelimitDirection") == 2) { down = t; modeDown = 2 } else { up = t; modeUp = 2 }; ok }
        else -> JSONObject().put("ret", -1)
    }
}
