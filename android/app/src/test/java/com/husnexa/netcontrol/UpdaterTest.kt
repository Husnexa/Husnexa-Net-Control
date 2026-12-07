package com.husnexa.netcontrol

import com.husnexa.netcontrol.update.Updater
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class UpdaterTest {
    private lateinit var server: MiniHttpServer
    private var json = "{}"
    private val api get() = "http://127.0.0.1:${server.port}/latest"
    private val hosts = setOf("127.0.0.1")

    @Before fun setUp() {
        server = MiniHttpServer { _, _, _ -> MiniHttpServer.Reply(200, json.toByteArray()) }
    }

    @After fun tearDown() = server.stop()

    private fun release(tag: String, asset: String? = "HusnexaNetControl.apk", digest: String = "sha256:ABCDEF") = """
        {"tag_name":"$tag","body":"What is new","assets":[${
        if (asset == null) "" else """{"name":"$asset","browser_download_url":"https://github.com/x/y/releases/download/$tag/$asset","size":1234,"digest":"$digest"}"""
    }]}"""

    @Test fun versionOrdering() {
        assertTrue(Updater.isNewer("v1.2.0", "1.1.1"))
        assertTrue(Updater.isNewer("1.1.2", "1.1.1"))
        assertTrue(Updater.isNewer("1.10.0", "1.9.9"))
        assertFalse(Updater.isNewer("1.1.1", "1.1.1"))
        assertFalse(Updater.isNewer("v1.0.0", "1.1.1"))
        assertTrue(Updater.isNewer("2.0", "1.9.9"))
    }

    @Test fun newerReleaseWithApkIsOffered() {
        json = release("v1.2.0")
        val info = Updater.check("1.1.1", api, hosts)
        assertNotNull(info)
        assertEquals("1.2.0", info!!.version)
        assertEquals("What is new", info.notes)
        assertEquals("abcdef", info.sha256) // digest is lower-cased and stripped of the prefix
        assertEquals(1234L, info.size)
    }

    @Test fun sameVersionOffersNothing() {
        json = release("v1.1.1")
        assertNull(Updater.check("1.1.1", api, hosts))
    }

    @Test fun olderTagOffersNothing() {
        json = release("v1.0.0")
        assertNull(Updater.check("1.1.1", api, hosts))
    }

    @Test fun newerTagWithoutApkOffersNothing() {
        json = release("v1.2.0", asset = "HusnexaNetControl.exe")
        assertNull(Updater.check("1.1.1", api, hosts))
    }

    @Test fun releaseWithoutDigestStillWorks() {
        json = release("v1.2.0", digest = "")
        assertEquals("", Updater.check("1.1.1", api, hosts)!!.sha256)
    }

    @Test fun untrustedUpdateAddressIsRefused() {
        var failed = false
        try { Updater.check("1.1.1", api, setOf("api.github.com")) } catch (e: IllegalArgumentException) { failed = true }
        assertTrue(failed)
    }

    @Test fun downloadFromUntrustedHostIsRefused() {
        val info = Updater.Info("9.9.9", "", "https://evil.example.com/HusnexaNetControl.apk", 10, "")
        var failed = false
        try { Updater.download(FakeContext.create(), info) { } } catch (e: IllegalArgumentException) { failed = true }
        assertTrue(failed)
    }

    @Test fun downloadOverPlainHttpIsRefused() {
        val info = Updater.Info("9.9.9", "", "http://github.com/x/HusnexaNetControl.apk", 10, "")
        var failed = false
        try { Updater.download(FakeContext.create(), info) { } } catch (e: IllegalArgumentException) { failed = true }
        assertTrue(failed)
    }
}
