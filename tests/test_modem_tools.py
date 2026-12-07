"""Tests for the modem tools (Wi-Fi, login password, restart, parental control, speed test) against a fake modem.

Run:  python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import modem_crypto  # noqa: E402
from fake_modem import FakeModem  # noqa: E402
from router_client import FiberHomeClient  # noqa: E402


class CryptoTest(unittest.TestCase):
    def test_fips197_aes256_vector(self) -> None:
        rk = modem_crypto._expand_key(bytes(range(32)))
        pt = bytes.fromhex("00112233445566778899aabbccddeeff")
        ct = modem_crypto._encrypt_block(pt, rk)
        self.assertEqual("8ea2b7ca516745bfeafc49904b496089", ct.hex())
        self.assertEqual(pt, modem_crypto._decrypt_block(ct, rk))

    def test_reads_the_openssl_text_made_by_independent_code(self) -> None:
        # made by Node's crypto module in the OpenSSL "Salted__" format, not by this code
        key = modem_crypto.passphrase("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        self.assertEqual("6789ABCDEFGHIJKLMNOPQRS", key)
        self.assertEqual("MyWifi#2024pass", modem_crypto.decrypt("U2FsdGVkX18BAgMEBQYHCHsDf09Dkyg2011TbsKmrNI=", key))

    def test_same_salt_gives_the_same_bytes(self) -> None:
        out = modem_crypto.encrypt("MyWifi#2024pass", "6789ABCDEFGHIJKLMNOPQRS", bytes([1, 2, 3, 4, 5, 6, 7, 8]))
        self.assertEqual("U2FsdGVkX18BAgMEBQYHCHsDf09Dkyg2011TbsKmrNI=", out)

    def test_long_text_is_cut_into_64_char_pieces_joined_by_backslash_n(self) -> None:
        out = modem_crypto.encrypt("x" * 100, "6789ABCDEFGHIJKLMNOPQRS")
        self.assertIn("\\n", out)
        self.assertNotIn("\n", out)
        self.assertTrue(all(len(p) == 64 for p in out.split("\\n")[:-1]))
        self.assertEqual("x" * 100, modem_crypto.decrypt(out, "6789ABCDEFGHIJKLMNOPQRS"))

    def test_wrong_key_does_not_decrypt(self) -> None:
        out = modem_crypto.encrypt("secret-pass1", "6789ABCDEFGHIJKLMNOPQRS")
        self.assertIsNone(modem_crypto.decrypt(out, "another-key-here-xxxxxx"))


class ModemToolsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.modem = FakeModem()
        self.client = FiberHomeClient(self.modem.url)
        ok, msg = self.client.login("admin", "test1234")
        self.assertTrue(ok, msg)

    def tearDown(self) -> None:
        self.modem.stop()

    # ---- Wi-Fi ----

    def test_reads_both_wifi_names_with_passwords(self) -> None:
        nets = self.client.get_wifi()
        self.assertEqual(["Home-2G", "Home-5G"], [n.ssid for n in nets])
        self.assertEqual(["2.4 GHz", "5 GHz"], [n.band for n in nets])
        self.assertEqual(["oldpass2G!", "oldpass5G!"], [n.password for n in nets])
        self.assertEqual("WPA2", nets[0].security)

    def test_changes_the_wifi_name(self) -> None:
        self.assertTrue(self.client.set_wifi_name("SSID1", "Husnexa Home")[0])
        self.assertEqual("Husnexa Home", self.modem.wlan["SSID1"][0])
        self.assertEqual("Home-5G", self.modem.wlan["SSID5"][0])
        self.assertEqual("0", self.modem.last_wlan["bandwidth"])  # the page sends exactly this

    def test_refuses_an_empty_or_too_long_wifi_name(self) -> None:
        self.assertFalse(self.client.set_wifi_name("SSID1", "")[0])
        self.assertFalse(self.client.set_wifi_name("SSID1", "x" * 33)[0])
        self.assertEqual("Home-2G", self.modem.wlan["SSID1"][0])

    def test_changes_the_wifi_password_and_the_modem_can_decrypt_it(self) -> None:
        self.assertTrue(self.client.set_wifi_password("SSID5", "N3w#Passw0rd")[0])
        self.assertEqual("N3w#Passw0rd", self.modem.wlan["SSID5"][1])
        self.assertEqual("oldpass2G!", self.modem.wlan["SSID1"][1])
        sent = self.modem.last_wlan
        self.assertEqual("Security", sent["setType"])
        self.assertEqual("WPA2", sent["BeaconType"])
        self.assertNotIn("N3w#Passw0rd", sent["KeyPassphrase"])
        self.assertEqual("N3w#Passw0rd", self.client.wifi_now("SSID5").password)

    def test_refuses_a_wifi_password_the_modem_would_reject(self) -> None:
        self.assertFalse(self.client.set_wifi_password("SSID1", "short")[0])
        self.assertFalse(self.client.set_wifi_password("SSID1", "x" * 64)[0])
        self.assertFalse(self.client.set_wifi_password("SSID1", "with-ümlaut-1234")[0])
        self.assertEqual("oldpass2G!", self.modem.wlan["SSID1"][1])

    def test_wifi_switch_works_and_is_read_back(self) -> None:
        self.assertTrue(self.client.set_wifi_radio("SSID1", False)[0])
        self.assertFalse(self.modem.radio_on)
        self.assertFalse(self.client.get_wifi()[0].radio_on)
        self.assertTrue(self.client.set_wifi_radio("SSID1", True)[0])
        self.assertTrue(self.client.get_wifi()[0].radio_on)

    # ---- modem login password / restart ----

    def test_changes_the_login_password(self) -> None:
        ok, msg = self.client.change_login_password("test1234", "NewPass#2026")
        self.assertTrue(ok, msg)
        self.assertEqual("NewPass#2026", self.modem.password)
        self.assertFalse(self.client.logged_in)
        again = FiberHomeClient(self.modem.url)
        self.assertTrue(again.login("admin", "NewPass#2026")[0])

    def test_wrong_current_password_changes_nothing(self) -> None:
        ok, msg = self.client.change_login_password("not-the-password", "NewPass#2026")
        self.assertFalse(ok)
        self.assertIn("not correct", msg)
        self.assertEqual("test1234", self.modem.password)

    def test_refuses_a_weak_new_login_password(self) -> None:
        for weak in ("short1!", "onlyletters", "NoSymbol12345", "has space1!x"):
            self.assertFalse(self.client.change_login_password("test1234", weak)[0], weak)
        self.assertEqual("test1234", self.modem.password)

    def test_restart_ends_our_login(self) -> None:
        self.assertTrue(self.client.reboot()[0])
        self.assertTrue(self.modem.rebooted)
        self.assertFalse(self.client.logged_in)

    # ---- parental control ----

    def test_parental_schedule_from_nothing_to_a_device_with_times(self) -> None:
        self.assertFalse(self.client.get_parental().enabled)
        self.assertTrue(self.client.add_schedule("Kids")[0])
        sid = self.client.get_parental().schedules[0].index
        self.assertTrue(self.client.add_time(sid, "08:00", "20:30", {0, 1, 4})[0])
        self.assertTrue(self.client.add_parental_device(sid, "aa:bb:cc:00:00:03", "Guest Phone!")[0])
        self.assertTrue(self.client.set_parental_enabled(True)[0])

        p = self.client.get_parental()
        self.assertTrue(p.enabled)
        s = p.schedules[0]
        self.assertEqual("Kids", s.name)
        self.assertEqual("08:00", s.times[0].start)
        self.assertEqual("Mon,Tue,Fri", s.times[0].days)  # the modem's own day names
        self.assertEqual("AA:BB:CC:00:00:03", s.devices[0].mac)
        self.assertEqual("GuestPhone", s.devices[0].description)  # only letters, digits, - and _

        self.assertTrue(self.client.delete_time(sid, s.times[0].index)[0])
        self.assertTrue(self.client.remove_parental_device(s.devices[0].index)[0])
        self.assertTrue(self.client.delete_schedule(sid)[0])
        self.assertEqual([], self.client.get_parental().schedules)

    def test_parental_refuses_wrong_input_before_asking_the_modem(self) -> None:
        self.assertFalse(self.client.add_schedule("bad name")[0])
        self.assertFalse(self.client.add_schedule("")[0])
        self.assertFalse(self.client.add_time(1, "8:00", "20:00", {0})[0])
        self.assertFalse(self.client.add_time(1, "20:00", "08:00", {0})[0])
        self.assertFalse(self.client.add_time(1, "08:00", "20:00", set())[0])
        self.assertEqual([], self.modem.temps)

    # ---- speed test ----

    def test_speed_test_reports_download_then_upload(self) -> None:
        self.assertTrue(self.client.start_speed_test()[0])
        first = self.client.speed_test_step(upload=False)
        self.assertTrue(first.ok)
        self.assertFalse(first.done)
        self.assertAlmostEqual(91.25, first.now)
        second = self.client.speed_test_step(upload=False)
        self.assertTrue(second.done)
        self.assertAlmostEqual(90.10, second.average)
        self.assertIsNotNone(self.client.speed_test_step(upload=True).now)


if __name__ == "__main__":
    unittest.main()
