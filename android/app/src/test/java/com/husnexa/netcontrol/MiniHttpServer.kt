package com.husnexa.netcontrol

import java.io.ByteArrayOutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import kotlin.concurrent.thread

/** Tiny local HTTP/1.1 server for tests (one request per connection). */
class MiniHttpServer(private val handler: (path: String, headers: Map<String, String>, body: ByteArray) -> Reply) {
    class Reply(val code: Int, val body: ByteArray = ByteArray(0), val headers: Map<String, String> = emptyMap())

    private val socket = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
    val port: Int get() = socket.localPort
    @Volatile private var running = true

    init {
        thread(isDaemon = true) {
            while (running) {
                val s = try { socket.accept() } catch (_: Exception) { break }
                thread(isDaemon = true) { try { serve(s) } catch (_: Exception) { } finally { runCatching { s.close() } } }
            }
        }
    }

    private fun readLine(s: Socket): String? {
        val out = ByteArrayOutputStream()
        val inp = s.getInputStream()
        while (true) {
            val b = inp.read()
            if (b < 0) return if (out.size() == 0) null else out.toString("ISO-8859-1")
            if (b == '\n'.code) return out.toString("ISO-8859-1").trimEnd('\r')
            out.write(b)
        }
    }

    private fun serve(s: Socket) {
        val request = readLine(s) ?: return
        val path = request.split(" ").getOrElse(1) { "/" }
        val headers = LinkedHashMap<String, String>()
        while (true) {
            val line = readLine(s) ?: break
            if (line.isEmpty()) break
            headers[line.substringBefore(':').trim().lowercase()] = line.substringAfter(':').trim()
        }
        val len = headers["content-length"]?.toIntOrNull() ?: 0
        val body = ByteArray(len)
        var read = 0
        val inp = s.getInputStream()
        while (read < len) { val n = inp.read(body, read, len - read); if (n < 0) break; read += n }
        val r = handler(path, headers, body)
        val head = StringBuilder("HTTP/1.1 ${r.code} X\r\nContent-Length: ${r.body.size}\r\nConnection: close\r\n")
        r.headers.forEach { (k, v) -> head.append("$k: $v\r\n") }
        head.append("\r\n")
        val o = s.getOutputStream()
        o.write(head.toString().toByteArray(Charsets.ISO_8859_1)); o.write(r.body); o.flush()
    }

    fun stop() { running = false; runCatching { socket.close() } }
}
