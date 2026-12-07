package com.husnexa.netcontrol.net

import android.app.AppOpsManager
import android.app.usage.NetworkStats
import android.app.usage.NetworkStatsManager
import android.content.Context
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.os.Process
import java.util.Calendar

/** Data one app used in the chosen period (the phone version of the desktop "PC Apps" tab). */
data class AppUsageRow(
    val uid: Int,
    val packageName: String,
    val label: String,
    val wifiBytes: Long,
    val mobileBytes: Long,
) {
    val total: Long get() = wifiBytes + mobileBytes
}

enum class UsageRange(val label: String) { TODAY("Today"), WEEK("7 days"), MONTH("30 days") }

object AppUsage {
    fun hasAccess(context: Context): Boolean {
        val ops = context.getSystemService(Context.APP_OPS_SERVICE) as AppOpsManager
        @Suppress("DEPRECATION")
        val mode = ops.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), context.packageName)
        return mode == AppOpsManager.MODE_ALLOWED
    }

    fun query(context: Context, range: UsageRange): List<AppUsageRow> {
        val nsm = context.getSystemService(Context.NETWORK_STATS_SERVICE) as NetworkStatsManager
        val cal = Calendar.getInstance()
        val end = cal.timeInMillis
        cal.set(Calendar.HOUR_OF_DAY, 0); cal.set(Calendar.MINUTE, 0); cal.set(Calendar.SECOND, 0); cal.set(Calendar.MILLISECOND, 0)
        when (range) {
            UsageRange.TODAY -> {}
            UsageRange.WEEK -> cal.add(Calendar.DAY_OF_YEAR, -6)
            UsageRange.MONTH -> cal.add(Calendar.DAY_OF_YEAR, -29)
        }
        val start = cal.timeInMillis

        val wifi = HashMap<Int, Long>()
        val mobile = HashMap<Int, Long>()
        collect(nsm, ConnectivityManager.TYPE_WIFI, start, end, wifi)
        collect(nsm, ConnectivityManager.TYPE_MOBILE, start, end, mobile)

        val pm = context.packageManager
        val rows = HashMap<String, AppUsageRow>()
        for (uid in wifi.keys + mobile.keys) {
            if (uid < 0) continue
            val pkgs = pm.getPackagesForUid(uid)
            val pkg = pkgs?.firstOrNull() ?: continue
            val label = try {
                pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0)).toString()
            } catch (_: PackageManager.NameNotFoundException) {
                pkg
            }
            val w = wifi[uid] ?: 0L
            val m = mobile[uid] ?: 0L
            if (w + m <= 0) continue
            rows[pkg] = AppUsageRow(uid, pkg, label, w, m)
        }
        return rows.values.sortedByDescending { it.total }
    }

    private fun collect(nsm: NetworkStatsManager, type: Int, start: Long, end: Long, into: MutableMap<Int, Long>) {
        try {
            val stats = nsm.querySummary(type, null, start, end)
            val bucket = NetworkStats.Bucket()
            while (stats.hasNextBucket()) {
                stats.getNextBucket(bucket)
                into[bucket.uid] = (into[bucket.uid] ?: 0L) + bucket.rxBytes + bucket.txBytes
            }
            stats.close()
        } catch (_: Exception) {
        }
    }
}
