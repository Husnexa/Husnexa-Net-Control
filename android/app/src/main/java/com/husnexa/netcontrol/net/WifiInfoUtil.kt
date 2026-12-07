package com.husnexa.netcontrol.net

import android.content.Context
import android.net.ConnectivityManager
import android.net.LinkProperties
import android.net.Network
import android.net.NetworkCapabilities
import android.net.wifi.WifiManager
import java.net.Inet4Address

/** What this phone knows about its Wi-Fi connection. */
data class WifiState(
    val network: Network?,
    val localIp: String,
    val prefixLength: Int,
    val gatewayIp: String,
    val linkSpeedMbps: Int,
    val rssi: Int,
) {
    val connected: Boolean get() = network != null && localIp.isNotEmpty()
}

object WifiInfoUtil {
    /** The Wi-Fi network, if the phone is on one. Requests go through it even when Wi-Fi "has no internet". */
    fun current(context: Context): WifiState {
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val wifi: Network? = cm.allNetworks.firstOrNull { n ->
            cm.getNetworkCapabilities(n)?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true
        }
        if (wifi == null) return WifiState(null, "", 24, "", 0, 0)
        val lp: LinkProperties? = cm.getLinkProperties(wifi)
        val addr = lp?.linkAddresses?.firstOrNull { it.address is Inet4Address }
        val ip = addr?.address?.hostAddress ?: ""
        val prefix = addr?.prefixLength ?: 24
        val gw = lp?.routes?.firstOrNull { it.isDefaultRoute && it.gateway is Inet4Address }?.gateway?.hostAddress ?: ""
        var speed = 0
        var rssi = 0
        try {
            @Suppress("DEPRECATION")
            val info = (context.applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager).connectionInfo
            speed = info?.linkSpeed ?: 0
            rssi = info?.rssi ?: 0
        } catch (_: Exception) {
        }
        return WifiState(wifi, ip, prefix, gw, speed, rssi)
    }
}
