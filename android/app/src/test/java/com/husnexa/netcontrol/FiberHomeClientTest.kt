package com.husnexa.netcontrol

import com.husnexa.netcontrol.router.FiberHomeClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class FiberHomeClientTest {
    private lateinit var modem: FakeModem
    private lateinit var client: FiberHomeClient
    private val laptop = "AA:BB:CC:00:00:01"
    private val tv = "AA:BB:CC:00:00:02"

    @Before fun setUp() {
        modem = FakeModem()
        client = FiberHomeClient(modem.url, null)
    }

    @After fun tearDown() = modem.stop()

    private fun login() = assertTrue(client.login("admin", "test1234").ok)

    @Test fun loginWithRightPasswordWorks() {
        val r = client.login("admin", "test1234")
        assertTrue(r.message, r.ok)
        assertTrue(client.loggedIn)
    }

    @Test fun wrongPasswordIsRefusedAndNeverLogsIn() {
        val r = client.login("admin", "wrong")
        assertFalse(r.ok)
        assertTrue(r.message, r.message.contains("wrong username/password"))
        assertFalse(client.loggedIn)
    }

    @Test fun someoneElseLoggedInMessage() {
        modem.loginErrCode = 3; modem.loginWait = 30
        val r = client.login("admin", "test1234")
        assertFalse(r.ok)
        assertTrue(r.message, r.message.contains("already has someone logged in") && r.message.contains("30s"))
    }

    @Test fun lockedLoginMessage() {
        modem.loginErrCode = 7; modem.loginWait = 300
        val r = client.login("admin", "x")
        assertTrue(r.message, r.message.contains("Too many wrong attempts") && r.message.contains("5 min"))
    }

    @Test fun unreachableModemGivesReadableError() {
        val dead = FiberHomeClient("http://127.0.0.1:1", null)
        val r = dead.login("admin", "test1234")
        assertFalse(r.ok)
        assertTrue(r.message, r.message.startsWith("Router unreachable"))
    }

    @Test fun requestsAreSignedCorrectly() {
        login()
        client.getDevices()
        assertEquals("a bad HMAC would have been rejected with 403", 0, modem.rejectedRequests)
    }

    @Test fun deviceListNamesAndTypes() {
        login()
        val d = client.getDevices()
        assertEquals(3, d.size)
        assertEquals("Test-Laptop", d[0].name)
        assertEquals("Wi-Fi 5G", d[0].connType)
        assertEquals("tv-livingroom", d[1].name) // DevName "unknown" falls back to HostName
        assertEquals("LAN", d[2].connType)
        assertTrue(d.none { it.isBlocked })
    }

    @Test fun blockPutsDeviceOnWifiListLanFilterAndThrottle() {
        login()
        val r = client.blockMac(laptop)
        assertTrue(r.message, r.ok)
        assertEquals(listOf(laptop), modem.wlanList)
        assertEquals(listOf(laptop), modem.macList)
        assertEquals(8, modem.down[laptop.lowercase()])
        assertEquals(8, modem.up[laptop.lowercase()])
        assertTrue(client.getDevices().first { it.mac == laptop }.isBlocked)
    }

    @Test fun blockingTwiceDoesNotDuplicate() {
        login()
        client.blockMac(laptop); client.blockMac(laptop)
        assertEquals(1, modem.wlanList.size)
        assertEquals(1, modem.macList.size)
    }

    @Test fun unblockRemovesEverything() {
        login()
        client.blockMac(laptop)
        val r = client.unblockMac(laptop)
        assertTrue(r.message, r.ok)
        assertTrue(modem.wlanList.isEmpty() && modem.macList.isEmpty())
        assertTrue(modem.down.isEmpty() && modem.up.isEmpty())
        assertFalse(client.getDevices().first { it.mac == laptop }.isBlocked)
    }

    @Test fun unblockKeepsAnIntentionalSpeedLimit() {
        login()
        client.blockMac(tv)
        client.setSpeedLimitMac(tv, 2048, 2048) // user changes the limit while blocked
        client.unblockMac(tv)
        assertEquals(2048, modem.down[tv.lowercase()])
    }

    @Test fun speedLimitIsSetAndReported() {
        login()
        val r = client.setSpeedLimitMac(laptop, 2048, 2048)
        assertTrue(r.message, r.ok)
        val dev = client.getDevices().first { it.mac == laptop }
        assertEquals(2048, dev.maxDsKbps)
        assertEquals(2048, dev.maxUsKbps)
        assertTrue(dev.hasLimit)
    }

    @Test fun resetSpeedRemovesOnlyThatDevice() {
        login()
        client.setSpeedLimitMac(laptop, 1024, 1024)
        client.setSpeedLimitMac(tv, 2048, 2048)
        assertTrue(client.setSpeedLimitMac(laptop, 0, 0).ok)
        assertFalse(modem.down.containsKey(laptop.lowercase()))
        assertEquals(2048, modem.down[tv.lowercase()])
    }

    @Test fun sixthRuleIsRefusedWithAClearMessage() {
        login()
        for (i in 1..5) assertTrue(client.setSpeedLimitMac("AA:BB:CC:01:00:0$i", 1024, 1024).ok)
        val r = client.setSpeedLimitMac("AA:BB:CC:01:00:09", 1024, 1024)
        assertFalse(r.ok)
        assertTrue(r.message, r.message.contains("at most 5"))
        assertEquals(5, modem.down.size)
    }

    @Test fun whitelistModeIsNotTouched() {
        login()
        modem.macMode = 1
        val r = client.blockMac(laptop)
        // the Wi-Fi list and the throttle still work, but the LAN whitelist must stay untouched
        assertTrue(modem.macList.isEmpty())
        assertEquals(1, modem.macMode)
        assertTrue(r.message, r.message.contains("LAN filter: failed"))
    }

    @Test fun afterLogoutTheModemRefusesCommands() {
        login()
        client.logout()
        assertFalse(modem.logged)
        assertFalse(client.loggedIn)
    }

    @Test fun commandsWithoutLoginAreRefusedNotCrashing() {
        val r = client.setSpeedLimitMac(laptop, 1024, 1024)
        assertFalse(r.ok)
        assertTrue(r.message, r.message.contains("Could not read speed-limit settings"))
    }
}
