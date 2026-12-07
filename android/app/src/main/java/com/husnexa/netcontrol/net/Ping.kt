package com.husnexa.netcontrol.net

import java.util.concurrent.TimeUnit

object Ping {
    /** Round-trip time in ms using the system `ping`, or null when the host did not answer. */
    fun ms(host: String, timeoutSec: Int = 2): Double? {
        if (host.isBlank()) return null
        return try {
            val p = ProcessBuilder("/system/bin/ping", "-c", "1", "-W", timeoutSec.toString(), host)
                .redirectErrorStream(true).start()
            val out = p.inputStream.bufferedReader().readText()
            p.waitFor(timeoutSec + 2L, TimeUnit.SECONDS)
            Regex("time[=<]([0-9.]+)").find(out)?.groupValues?.get(1)?.toDoubleOrNull()
        } catch (_: Exception) {
            null
        }
    }

    fun reachable(host: String): Boolean = ms(host, 1) != null
}
