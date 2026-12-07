package com.husnexa.netcontrol.update

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.core.content.FileProvider
import com.husnexa.netcontrol.BuildConfig
import com.husnexa.netcontrol.net.Http
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * In-app update from this project's public GitHub Releases. One anonymous request, nothing about the user is sent.
 * The APK is verified (host, size, SHA-256) before Android is asked to install it.
 */
object Updater {
    const val REPO = "Husnexa/Husnexa-Net-Control"
    const val ASSET = "HusnexaNetControl.apk"
    val API_URL: String get() = BuildConfig.UPDATE_API_URL
    private val HOSTS: Set<String> get() = BuildConfig.UPDATE_HOSTS.split(",").toSet()

    data class Info(val version: String, val notes: String, val url: String, val size: Long, val sha256: String)

    fun parseVersion(text: String): List<Int> =
        Regex("\\d+").findAll(text.substringBefore('-')).map { it.value.toInt() }.toList().ifEmpty { listOf(0) }

    fun isNewer(latest: String, current: String): Boolean {
        val a = parseVersion(latest)
        val b = parseVersion(current)
        for (i in 0 until maxOf(a.size, b.size)) {
            val x = a.getOrElse(i) { 0 }
            val y = b.getOrElse(i) { 0 }
            if (x != y) return x > y
        }
        return false
    }

    /** Blocking. Returns the newer release, or null when this version is the latest. Throws when offline. */
    fun check(current: String, apiUrl: String = API_URL, hosts: Set<String> = HOSTS): Info? {
        require(URL(apiUrl).host in hosts) { "Untrusted update address" }
        val r = Http.request(apiUrl, headers = mapOf("User-Agent" to "HusnexaNetControl-updater", "Accept" to "application/vnd.github+json"), timeoutMs = 8000)
        if (r.code != 200) throw java.io.IOException("GitHub answered ${r.code}")
        val o = JSONObject(r.body)
        val tag = o.optString("tag_name")
        if (tag.isEmpty() || !isNewer(tag, current)) return null
        val assets = o.optJSONArray("assets") ?: return null
        for (i in 0 until assets.length()) {
            val a = assets.getJSONObject(i)
            if (a.optString("name") == ASSET) {
                val digest = a.optString("digest")
                return Info(
                    version = tag.trimStart('v', 'V'),
                    notes = o.optString("body").trim(),
                    url = a.optString("browser_download_url"),
                    size = a.optLong("size"),
                    sha256 = if (digest.startsWith("sha256:", true)) digest.substringAfter(':').lowercase() else "",
                )
            }
        }
        return null // a newer tag without our APK attached: nothing to install yet
    }

    /** Blocking. Downloads and verifies; the file is deleted if anything does not match. */
    fun download(context: Context, info: Info, hosts: Set<String> = HOSTS, onProgress: (Int) -> Unit): File {
        require(URL(info.url).host in hosts && (info.url.startsWith("https://") || BuildConfig.UPDATE_ALLOW_HTTP)) { "Untrusted download address" }
        val dir = File(context.cacheDir, "updates").apply { mkdirs() }
        val dest = File(dir, ASSET)
        val conn = URL(info.url).openConnection() as HttpURLConnection
        try {
            conn.connectTimeout = 15000
            conn.readTimeout = 30000
            conn.instanceFollowRedirects = true
            conn.connect()
            if (conn.url.host !in hosts) throw java.io.IOException("Download was redirected to an untrusted address")
            if (conn.responseCode != 200) throw java.io.IOException("Download failed (${conn.responseCode})")
            val total = conn.contentLengthLong.takeIf { it > 0 } ?: info.size
            val sha = MessageDigest.getInstance("SHA-256")
            var done = 0L
            var lastPct = -1
            conn.inputStream.use { input ->
                dest.outputStream().use { out ->
                    val buf = ByteArray(64 * 1024)
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        sha.update(buf, 0, n)
                        done += n
                        if (total > 0) {
                            val pct = (done * 100 / total).toInt()
                            if (pct != lastPct) { lastPct = pct; onProgress(pct) }
                        }
                    }
                }
            }
            if (info.size > 0 && done != info.size) throw java.io.IOException("Download is incomplete ($done of ${info.size} bytes).")
            val hex = sha.digest().joinToString("") { "%02x".format(it) }
            if (info.sha256.isNotEmpty() && hex != info.sha256) throw java.io.IOException("Download is corrupt: its checksum does not match the release.")
            return dest
        } catch (e: Exception) {
            dest.delete()
            throw e
        } finally {
            conn.disconnect()
        }
    }

    /** False when the user still has to allow "install unknown apps" for this app; the settings screen is opened. */
    fun install(context: Context, apk: File): Boolean {
        if (!context.packageManager.canRequestPackageInstalls()) {
            context.startActivity(
                Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            )
            return false
        }
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.files", apk)
        context.startActivity(
            Intent(Intent.ACTION_VIEW)
                .setDataAndType(uri, "application/vnd.android.package-archive")
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK),
        )
        return true
    }
}
