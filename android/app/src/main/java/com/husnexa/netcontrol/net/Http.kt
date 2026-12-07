package com.husnexa.netcontrol.net

import android.net.Network
import java.net.HttpURLConnection
import java.net.URL

/** Tiny HTTP helper. When a [Network] is given the request is sent over exactly that network (the Wi-Fi). */
object Http {
    class Response(val code: Int, val body: String, val setCookies: List<String>)

    fun request(
        url: String,
        method: String = "GET",
        headers: Map<String, String> = emptyMap(),
        body: String? = null,
        timeoutMs: Int = 6000,
        network: Network? = null,
    ): Response {
        val target = URL(url)
        val conn = (network?.openConnection(target) ?: target.openConnection()) as HttpURLConnection
        try {
            conn.connectTimeout = timeoutMs
            conn.readTimeout = timeoutMs
            conn.requestMethod = method
            conn.instanceFollowRedirects = true
            headers.forEach { (k, v) -> conn.setRequestProperty(k, v) }
            if (body != null) {
                conn.doOutput = true
                conn.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            }
            val code = conn.responseCode
            val stream = if (code >= 400) conn.errorStream else conn.inputStream
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            val cookies = conn.headerFields["Set-Cookie"] ?: emptyList()
            return Response(code, text, cookies)
        } finally {
            conn.disconnect()
        }
    }
}
