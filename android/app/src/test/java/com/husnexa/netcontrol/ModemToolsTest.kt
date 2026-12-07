package com.husnexa.netcontrol

import com.husnexa.netcontrol.router.FiberHomeClient
import com.husnexa.netcontrol.router.ModemCrypto
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class ModemToolsTest {
    private lateinit var modem: FakeModem
    private lateinit var client: FiberHomeClient

    @Before fun setUp() {
        modem = FakeModem()
        client = FiberHomeClient(modem.url, null)
        assertTrue(client.login("admin", "test1234").ok)
    }

    @After fun tearDown() = modem.stop()

    // ---- crypto: the vector below was made by an independent OpenSSL-format implementation (Node), not by this code ----

    @Test fun decryptsTheOpenSslFormatTheModemPageUses() {
        val key = ModemCrypto.passphrase("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        assertEquals("6789ABCDEFGHIJKLMNOPQRS", key)
        assertEquals("MyWifi#2024pass", ModemCrypto.decrypt("U2FsdGVkX18BAgMEBQYHCHsDf09Dkyg2011TbsKmrNI=", key!!))
    }

    @Test fun encryptsToTheSameBytesForTheSameSalt() {
        val salt = byteArrayOf(1, 2, 3, 4, 5, 6, 7, 8)
        assertEquals(
            "U2FsdGVkX18BAgMEBQYHCHsDf09Dkyg2011TbsKmrNI=",
            ModemCrypto.encrypt("MyWifi#2024pass", "6789ABCDEFGHIJKLMNOPQRS", salt),
        )
    }

    @Test fun longTextIsCutIntoSixtyFourCharPiecesJoinedByBackslashN() {
        val out = ModemCrypto.encrypt("x".repeat(100), "6789ABCDEFGHIJKLMNOPQRS")
        assertTrue(out.contains("\\n"))
        assertFalse(out.contains('\n'))
        assertTrue(out.split("\\n").dropLast(1).all { it.length == 64 })
        assertEquals("x".repeat(100), ModemCrypto.decrypt(out, "6789ABCDEFGHIJKLMNOPQRS"))
    }

    @Test fun wrongKeyDoesNotDecrypt() {
        val out = ModemCrypto.encrypt("secret-pass1", "6789ABCDEFGHIJKLMNOPQRS")
        assertNull(ModemCrypto.decrypt(out, "another-key-here-xxxxxx"))
    }

    // ---- Wi-Fi ----

    @Test fun readsBothWifiNamesWithTheirPasswords() {
        val list = client.getWifi()
        assertEquals(listOf("Home-2G", "Home-5G"), list.map { it.ssid })
        assertEquals(listOf("2.4 GHz", "5 GHz"), list.map { it.band })
        assertEquals(listOf("oldpass2G!", "oldpass5G!"), list.map { it.password })
        assertEquals("WPA2", list[0].security)
    }

    @Test fun changesTheWifiName() {
        assertTrue(client.setWifiName("SSID1", "Husnexa Home").ok)
        assertEquals("Husnexa Home", modem.wlan.getValue("SSID1").ssid)
        assertEquals("Home-5G", modem.wlan.getValue("SSID5").ssid)
        assertEquals("0", modem.lastWlanRequest!!.getString("bandwidth")) // the page sends exactly this
    }

    @Test fun refusesAnEmptyOrTooLongWifiName() {
        assertFalse(client.setWifiName("SSID1", "").ok)
        assertFalse(client.setWifiName("SSID1", "x".repeat(33)).ok)
        assertEquals("Home-2G", modem.wlan.getValue("SSID1").ssid)
    }

    @Test fun changesTheWifiPasswordAndTheModemCanDecryptIt() {
        assertTrue(client.setWifiPassword("SSID5", "N3w#Passw0rd").ok)
        assertEquals("N3w#Passw0rd", modem.wlan.getValue("SSID5").password)
        assertEquals("oldpass2G!", modem.wlan.getValue("SSID1").password)
        val sent = modem.lastWlanRequest!!
        assertEquals("Security", sent.getString("setType"))
        assertEquals("WPA2", sent.getString("BeaconType"))
        assertFalse(sent.getString("KeyPassphrase").contains("N3w#Passw0rd"))
        assertEquals("N3w#Passw0rd", client.wifiNow("SSID5")!!.password)
    }

    @Test fun refusesAWifiPasswordTheModemWouldReject() {
        assertFalse(client.setWifiPassword("SSID1", "short").ok)
        assertFalse(client.setWifiPassword("SSID1", "x".repeat(64)).ok)
        assertFalse(client.setWifiPassword("SSID1", "with-ümlaut-1234").ok)
        assertEquals("oldpass2G!", modem.wlan.getValue("SSID1").password)
    }

    // ---- modem login password ----

    @Test fun changesTheLoginPassword() {
        val r = client.changeLoginPassword("test1234", "NewPass#2026")
        assertTrue(r.message, r.ok)
        assertEquals("NewPass#2026", modem.password)
        assertFalse(client.loggedIn)
        val again = FiberHomeClient(modem.url, null)
        assertTrue(again.login("admin", "NewPass#2026").ok)
    }

    @Test fun wrongCurrentPasswordChangesNothing() {
        val r = client.changeLoginPassword("not-the-password", "NewPass#2026")
        assertFalse(r.ok)
        assertTrue(r.message, r.message.contains("not correct"))
        assertEquals("test1234", modem.password)
    }

    @Test fun refusesAWeakNewLoginPassword() {
        assertFalse(client.changeLoginPassword("test1234", "short1!").ok)
        assertFalse(client.changeLoginPassword("test1234", "onlyletters").ok)
        assertFalse(client.changeLoginPassword("test1234", "NoSymbol12345").ok)
        assertFalse(client.changeLoginPassword("test1234", "has space1!x").ok)
        assertEquals("test1234", modem.password)
    }

    // ---- restart + Wi-Fi switch ----

    @Test fun restartEndsOurLogin() {
        assertTrue(client.reboot().ok)
        assertTrue(modem.rebooted)
        assertFalse(client.loggedIn)
    }

    @Test fun wifiRadioSwitchWorksAndIsReadBack() {
        assertTrue(client.setWifiRadio("SSID1", false).ok)
        assertFalse(modem.radioOn)
        assertFalse(client.getWifi().first().radioOn)
        assertTrue(client.setWifiRadio("SSID1", true).ok)
        assertTrue(client.getWifi().first().radioOn)
    }

    // ---- parental control ----

    @Test fun parentalScheduleFromNothingToADeviceWithTimes() {
        assertFalse(client.getParental().enabled)
        assertTrue(client.addSchedule("Kids").ok)
        val id = client.getParental().schedules.single().index
        assertTrue(client.addTime(id, "08:00", "20:30", setOf(0, 1, 4)).ok)
        assertTrue(client.addParentalDevice(id, "aa:bb:cc:00:00:03", "Guest Phone!").ok)
        assertTrue(client.setParentalEnabled(true).ok)

        val p = client.getParental()
        assertTrue(p.enabled)
        val s = p.schedules.single()
        assertEquals("Kids", s.name)
        assertEquals("08:00", s.times.single().start)
        assertEquals("Mon,Tue,Fri", s.times.single().days) // the modem's own day names
        assertEquals("AA:BB:CC:00:00:03", s.devices.single().mac)
        assertEquals("GuestPhone", s.devices.single().description) // the modem only takes letters, digits, - and _

        assertTrue(client.deleteTime(id, s.times.single().index).ok)
        assertTrue(client.removeParentalDevice(s.devices.single().index).ok)
        assertTrue(client.deleteSchedule(id).ok)
        assertTrue(client.getParental().schedules.isEmpty())
    }

    @Test fun parentalRefusesWrongInputBeforeAskingTheModem() {
        assertFalse(client.addSchedule("bad name").ok)
        assertFalse(client.addSchedule("").ok)
        assertFalse(client.addTime(1, "8:00", "20:00", setOf(0)).ok)
        assertFalse(client.addTime(1, "20:00", "08:00", setOf(0)).ok)
        assertFalse(client.addTime(1, "08:00", "20:00", emptySet()).ok)
        assertTrue(modem.pTemps.isEmpty())
    }

    // ---- speed test ----

    @Test fun speedTestReportsDownloadThenUpload() {
        assertTrue(client.startSpeedTest().ok)
        val first = client.speedTestStep(upload = false)
        assertTrue(first.ok)
        assertFalse(first.done)
        assertEquals(91.25, first.now!!, 0.001)
        val second = client.speedTestStep(upload = false)
        assertTrue(second.done)
        assertEquals(90.10, second.average!!, 0.001)
        assertNotNull(client.speedTestStep(upload = true).now)
    }
}
