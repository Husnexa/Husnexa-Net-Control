package com.husnexa.netcontrol.net

import android.net.Network
import com.husnexa.netcontrol.data.Store
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.SocketTimeoutException
import java.util.concurrent.atomic.AtomicInteger

/** A device found on the Wi-Fi. [mac] is empty when Android hides it and the router did not report it either. */
data class ScanDevice(
    val ip: String,
    val mac: String,
    val hostname: String,
    val vendor: String,
    val role: String, // "Router", "This phone", "Device"
    val randomized: Boolean,
)

/**
 * Ping sweep of the /24 + names (reverse DNS, NetBIOS, SSDP). Android 10+ blocks reading other devices' MACs
 * (no ARP table for apps), so MACs come from the router login when there is one.
 */
object Scanner {

    suspend fun scan(
        wifi: WifiState,
        routerMacsByIp: Map<String, String>,
        store: Store,
        onProgress: (done: Int, total: Int) -> Unit,
    ): List<ScanDevice> = withContext(Dispatchers.IO) {
        val local = wifi.localIp
        val parts = local.split(".")
        require(parts.size == 4) { "Not connected to Wi-Fi" }
        val base = parts.take(3).joinToString(".")
        val hosts = (1..254).map { "$base.$it" }

        val alive = java.util.Collections.synchronizedSet(LinkedHashSet<String>())
        val done = AtomicInteger(0)
        val gate = Semaphore(48)
        coroutineScope {
            hosts.map { ip ->
                async {
                    gate.withPermit { if (ip != local && Ping.reachable(ip)) alive += ip }
                    val d = done.incrementAndGet()
                    if (d % 8 == 0 || d == hosts.size) onProgress(d, hosts.size)
                }
            }.awaitAll()
        }

        val arp = readArpTable()
        val ips = LinkedHashSet<String>().apply {
            addAll(alive)
            addAll(arp.keys.filter { it.startsWith("$base.") })
            addAll(routerMacsByIp.keys.filter { it.startsWith("$base.") })
            add(local)
            if (wifi.gatewayIp.startsWith("$base.")) add(wifi.gatewayIp)
        }

        val ssdp = ssdpNames(wifi.network)
        val rows = coroutineScope {
            ips.map { ip ->
                async {
                    val mac = (arp[ip] ?: routerMacsByIp[ip] ?: "").uppercase()
                    val role = when (ip) {
                        wifi.gatewayIp -> "Router"
                        local -> "This phone"
                        else -> "Device"
                    }
                    val name = if (role == "This phone") android.os.Build.MODEL
                    else resolveName(ip, wifi.network).ifEmpty { ssdp[ip].orEmpty() }
                    ScanDevice(
                        ip = ip,
                        mac = mac,
                        hostname = name,
                        vendor = if (role == "This phone" && mac.isEmpty()) android.os.Build.MANUFACTURER.replaceFirstChar { it.uppercase() }
                        else Vendors.lookup(mac, store),
                        role = role,
                        randomized = mac.isNotEmpty() && Vendors.isRandomized(mac),
                    )
                }
            }.awaitAll()
        }
        rows.sortedWith(compareBy({ rank(it.role) }, { it.ip.split(".").map { n -> n.toInt() }.fold(0L) { a, n -> a * 256 + n } }))
    }

    private fun rank(role: String) = when (role) {
        "Router" -> 0
        "This phone" -> 1
        else -> 2
    }

    /** Works on older Android and some ROMs; on Android 10+ it is empty and we rely on the router login. */
    private fun readArpTable(): Map<String, String> {
        val out = LinkedHashMap<String, String>()
        try {
            File("/proc/net/arp").readLines().drop(1).forEach { line ->
                val c = line.trim().split(Regex("\\s+"))
                if (c.size >= 4 && c[2] != "0x0" && c[3] != "00:00:00:00:00:00") out[c[0]] = c[3].uppercase()
            }
        } catch (_: Exception) {
        }
        return out
    }

    private suspend fun resolveName(ip: String, network: Network?): String {
        val dns = withTimeoutOrNull(1200) {
            withContext(Dispatchers.IO) {
                try {
                    val h = InetAddress.getByName(ip).canonicalHostName
                    if (h == ip) "" else h.substringBefore('.')
                } catch (_: Exception) {
                    ""
                }
            }
        }.orEmpty()
        if (dns.isNotEmpty()) return dns
        return netbiosName(ip, network)
    }

    /** NetBIOS node status query (UDP 137): Windows PCs, printers and many TVs answer with their name. */
    private fun netbiosName(ip: String, network: Network?): String {
        val query = ByteArray(50)
        query[0] = 0x13; query[1] = 0x37 // transaction id
        query[5] = 1 // one question
        query[12] = 0x20
        query[13] = 'C'.code.toByte(); query[14] = 'K'.code.toByte()
        for (i in 15..44) query[i] = 'A'.code.toByte()
        query[47] = 0x21 // type NBSTAT (bytes 46-47), class IN (bytes 48-49)
        query[49] = 1
        var socket: DatagramSocket? = null
        return try {
            socket = DatagramSocket()
            network?.bindSocket(socket)
            socket.soTimeout = 400
            socket.send(DatagramPacket(query, query.size, InetAddress.getByName(ip), 137))
            val buf = ByteArray(1024)
            val pkt = DatagramPacket(buf, buf.size)
            socket.receive(pkt)
            if (pkt.length < 57) return ""
            val count = buf[56].toInt() and 0xFF
            for (i in 0 until count) {
                val off = 57 + i * 18
                if (off + 18 > pkt.length) break
                val suffix = buf[off + 15].toInt() and 0xFF
                val flags = ((buf[off + 16].toInt() and 0xFF) shl 8) or (buf[off + 17].toInt() and 0xFF)
                if (suffix == 0 && flags and 0x8000 == 0) return String(buf, off, 15, Charsets.US_ASCII).trim()
            }
            ""
        } catch (_: SocketTimeoutException) {
            ""
        } catch (_: Exception) {
            ""
        } finally {
            socket?.close()
        }
    }

    /** Quick SSDP/UPnP discovery: TVs, speakers and consoles answer with a SERVER banner. */
    private fun ssdpNames(network: Network?): Map<String, String> {
        val out = LinkedHashMap<String, String>()
        var socket: DatagramSocket? = null
        try {
            socket = DatagramSocket()
            network?.bindSocket(socket)
            socket.soTimeout = 300
            val msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 1\r\nST: ssdp:all\r\n\r\n")
                .toByteArray()
            socket.send(DatagramPacket(msg, msg.size, InetAddress.getByName("239.255.255.250"), 1900))
            val end = System.currentTimeMillis() + 1500
            val buf = ByteArray(2048)
            while (System.currentTimeMillis() < end) {
                try {
                    val pkt = DatagramPacket(buf, buf.size)
                    socket.receive(pkt)
                    val ip = pkt.address.hostAddress ?: continue
                    val text = String(pkt.data, 0, pkt.length, Charsets.UTF_8)
                    val server = Regex("(?im)^SERVER:\\s*(.+)$").find(text)?.groupValues?.get(1)?.trim().orEmpty()
                    if (server.isNotEmpty() && ip !in out) out[ip] = server.take(40)
                } catch (_: SocketTimeoutException) {
                }
            }
        } catch (_: Exception) {
        } finally {
            socket?.close()
        }
        return out
    }
}
