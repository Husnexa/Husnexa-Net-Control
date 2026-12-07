package com.husnexa.netcontrol.net

import android.net.TrafficStats
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/** One second of phone traffic. Bits per second. */
data class SpeedSample(val dlBps: Double = 0.0, val ulBps: Double = 0.0)

data class SpeedState(
    val current: SpeedSample = SpeedSample(),
    val history: List<SpeedSample> = emptyList(),
    val sessionBytes: Long = 0,
    val peakDlBps: Double = 0.0,
    val peakUlBps: Double = 0.0,
)

/**
 * Samples this phone's total traffic once a second (like the desktop "Live Speed" tab).
 * Shared by the Speed tab and the notification: it only runs while somebody is using it.
 */
object SpeedMonitor {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private val _state = MutableStateFlow(SpeedState())
    val state: StateFlow<SpeedState> = _state.asStateFlow()

    private var users = 0
    private var job: Job? = null
    private const val HISTORY = 60

    @Synchronized
    fun acquire() {
        users++
        if (job?.isActive == true) return
        job = scope.launch {
            var lastRx = TrafficStats.getTotalRxBytes()
            var lastTx = TrafficStats.getTotalTxBytes()
            var lastT = System.nanoTime()
            var total = 0L
            var peakDl = 0.0
            var peakUl = 0.0
            val history = ArrayDeque<SpeedSample>()
            while (isActive) {
                delay(1000)
                val rx = TrafficStats.getTotalRxBytes()
                val tx = TrafficStats.getTotalTxBytes()
                val now = System.nanoTime()
                val dt = (now - lastT) / 1e9
                if (rx != TrafficStats.UNSUPPORTED.toLong() && tx != TrafficStats.UNSUPPORTED.toLong() && dt > 0) {
                    val dRx = (rx - lastRx).coerceAtLeast(0)
                    val dTx = (tx - lastTx).coerceAtLeast(0)
                    val s = SpeedSample(dRx * 8 / dt, dTx * 8 / dt)
                    total += dRx + dTx
                    peakDl = maxOf(peakDl, s.dlBps)
                    peakUl = maxOf(peakUl, s.ulBps)
                    history.addLast(s)
                    while (history.size > HISTORY) history.removeFirst()
                    _state.value = SpeedState(s, history.toList(), total, peakDl, peakUl)
                }
                lastRx = rx
                lastTx = tx
                lastT = now
            }
        }
    }

    @Synchronized
    fun release() {
        users = (users - 1).coerceAtLeast(0)
        if (users == 0) {
            job?.cancel()
            job = null
        }
    }

    fun format(bps: Double): String = when {
        bps >= 1e9 -> "%.2f Gbps".format(bps / 1e9)
        bps >= 1e6 -> "%.2f Mbps".format(bps / 1e6)
        bps >= 1e3 -> "%.0f Kbps".format(bps / 1e3)
        else -> "%.0f bps".format(bps)
    }

    fun formatBytes(b: Long): String = when {
        b >= 1L shl 30 -> "%.2f GB".format(b / (1024.0 * 1024 * 1024))
        b >= 1L shl 20 -> "%.1f MB".format(b / (1024.0 * 1024))
        b >= 1L shl 10 -> "%.0f KB".format(b / 1024.0)
        else -> "$b B"
    }
}
