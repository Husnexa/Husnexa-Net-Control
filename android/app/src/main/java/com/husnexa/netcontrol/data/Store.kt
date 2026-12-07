package com.husnexa.netcontrol.data

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

/** Device nickname + trust flag saved by the user (Connected Devices tab). */
data class DeviceConfig(val nickname: String = "", val trust: String = "")

/**
 * Everything the app remembers, in one small preferences file. The router password is never saved.
 * Same data as the desktop app: theme, every MAC seen under a device name, router names, nicknames and trust flags.
 */
class Store(context: Context) {
    private val prefs: SharedPreferences = context.applicationContext.getSharedPreferences("husnexa", Context.MODE_PRIVATE)

    /** Midnight is the default look. The app was never published with another default, so the first launch of this build moves a saved theme to it once. */
    var theme: String
        get() {
            if (!prefs.getBoolean("midnightDefault", false)) {
                prefs.edit().putString("theme", "Midnight").putBoolean("midnightDefault", true).apply()
            }
            return prefs.getString("theme", "Midnight") ?: "Midnight"
        }
        set(v) = prefs.edit().putString("theme", v).putBoolean("midnightDefault", true).apply()

    var routerUrl: String
        get() = prefs.getString("routerUrl", DEFAULT_ROUTER_URL) ?: DEFAULT_ROUTER_URL
        set(v) = prefs.edit().putString("routerUrl", v).apply()

    var routerUser: String
        get() = prefs.getString("routerUser", "admin") ?: "admin"
        set(v) = prefs.edit().putString("routerUser", v).apply()

    var autoScan: Boolean
        get() = prefs.getBoolean("autoScan", false)
        set(v) = prefs.edit().putBoolean("autoScan", v).apply()

    var showNotification: Boolean
        get() = prefs.getBoolean("showNotification", false)
        set(v) = prefs.edit().putBoolean("showNotification", v).apply()

    var startOnBoot: Boolean
        get() = prefs.getBoolean("startOnBoot", false)
        set(v) = prefs.edit().putBoolean("startOnBoot", v).apply()

    // ---- name -> every MAC the device was seen with (a phone has one private MAC per Wi-Fi name) ----

    fun knownMacs(): MutableMap<String, MutableList<String>> {
        val out = LinkedHashMap<String, MutableList<String>>()
        val o = readObj("knownMacs")
        for (k in o.keys()) {
            val arr = o.optJSONArray(k) ?: continue
            out[k] = MutableList(arr.length()) { arr.optString(it).uppercase() }
        }
        return out
    }

    fun saveKnownMacs(map: Map<String, List<String>>) {
        val o = JSONObject()
        map.forEach { (k, v) -> o.put(k, JSONArray(v)) }
        prefs.edit().putString("knownMacs", o.toString()).apply()
    }

    // ---- MAC -> the name the router shows ----

    fun routerNames(): MutableMap<String, String> {
        val out = LinkedHashMap<String, String>()
        val o = readObj("routerNames")
        for (k in o.keys()) out[k.uppercase()] = o.optString(k)
        return out
    }

    fun saveRouterNames(map: Map<String, String>) {
        val o = JSONObject()
        map.forEach { (k, v) -> o.put(k, v) }
        prefs.edit().putString("routerNames", o.toString()).apply()
    }

    // ---- nicknames and trust flags, keyed by MAC (or by IP when the MAC is unknown) ----

    fun deviceConfig(): MutableMap<String, DeviceConfig> {
        val out = LinkedHashMap<String, DeviceConfig>()
        val o = readObj("deviceConfig")
        for (k in o.keys()) {
            val d = o.optJSONObject(k) ?: continue
            out[k] = DeviceConfig(d.optString("nickname"), d.optString("trust"))
        }
        return out
    }

    fun saveDeviceConfig(map: Map<String, DeviceConfig>) {
        val o = JSONObject()
        map.forEach { (k, v) -> o.put(k, JSONObject().put("nickname", v.nickname).put("trust", v.trust)) }
        prefs.edit().putString("deviceConfig", o.toString()).apply()
    }

    // ---- vendor names looked up online once (OUI prefix -> vendor) ----

    fun ouiCache(): MutableMap<String, String> {
        val out = LinkedHashMap<String, String>()
        val o = readObj("ouiCache")
        for (k in o.keys()) out[k] = o.optString(k)
        return out
    }

    fun saveOuiCache(map: Map<String, String>) {
        val o = JSONObject()
        map.forEach { (k, v) -> o.put(k, v) }
        prefs.edit().putString("ouiCache", o.toString()).apply()
    }

    private fun readObj(key: String): JSONObject =
        try {
            JSONObject(prefs.getString(key, "{}") ?: "{}")
        } catch (_: Exception) {
            JSONObject()
        }

    companion object {
        const val DEFAULT_ROUTER_URL = "http://192.168.100.1" // the modem: it owns the Wi-Fi, so Block / Speed Limit work here
        val THEME_NAMES = listOf("Midnight", "Dark", "Light", "Ocean", "Purple")
    }
}
