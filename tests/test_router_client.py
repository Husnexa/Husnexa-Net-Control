"""Block, unblock, speed limit, session and log against the fake modem."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # never the real settings or log
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import device_macs  # noqa: E402
import router_client as rc  # noqa: E402
from fake_modem import FakeModem  # noqa: E402

A, B = "AA:BB:CC:00:00:01", "AA:BB:CC:00:00:02"


class RouterClientTest(unittest.TestCase):
    def setUp(self) -> None:
        self.m = FakeModem()
        self.c = rc.FiberHomeClient(self.m.url)
        self.assertTrue(self.c.login("admin", "test1234")[0])

    def tearDown(self) -> None:
        self.m.stop()

    def device(self, mac: str) -> rc.RouterDevice:
        return next(d for d in self.c.get_devices() if d.mac == mac)

    def test_block_and_unblock(self) -> None:
        ok, msg = self.c.block_mac(A)
        self.assertTrue(ok and msg.startswith("Blocked"), msg)
        self.assertTrue(self.device(A).is_blocked)
        self.assertEqual(8, self.device(A).max_ds_kbps)
        self.assertEqual((True, f"Unblocked {A}"), self.c.unblock_mac(A))
        self.assertFalse(self.device(A).is_blocked)
        self.assertEqual(0, self.device(A).max_ds_kbps)

    def test_unblock_puts_the_earlier_limit_back(self) -> None:
        self.c.set_speed_limit_mac(A, 2048, 1024)
        self.c.block_mac(A)
        self.c.block_mac(A)
        self.assertTrue(self.c.unblock_mac(A)[0])
        d = self.device(A)
        self.assertEqual((2048, 1024), (d.max_ds_kbps, d.max_us_kbps))

    def test_block_without_a_free_throttle_slot_is_partial(self) -> None:
        for i in range(5):
            self.assertTrue(self.c.set_speed_limit_mac(f"AA:BB:CC:01:00:0{i}", 1024, 1024)[0])
        ok, msg = self.c.block_mac(A)
        self.assertTrue(ok and msg.startswith("Only partly blocked"), msg)

    def test_unblock_fails_when_the_throttle_cannot_be_read(self) -> None:
        self.c.block_mac(A)
        self.m.rates_unreadable = True
        self.assertFalse(self.c.unblock_mac(A)[0])

    def test_blacklist_mode_is_set_before_the_wifi_list_is_switched_on(self) -> None:
        self.m.wifi_filter["macFiterMode"] = 2
        self.assertTrue(self.c.block_mac(A)[0])
        cmds = self.m.commands
        self.assertLess(cmds.index("SET_MAP_MAC_FILTER_MODE"), cmds.index("SET_MAP_MAC_FILTER_ENABLE"))

    def test_unblock_never_edits_a_whitelist(self) -> None:
        self.m.wifi_filter.update(MACFEnable=True, macFiterMode=2, mapmacLists=[{"index": 1, "MAC": A}])
        self.m.lan_filter.update(MACFEnable=True, macFiterMode=1, macBlackLists=[{"index": 1, "MAC": A}])
        self.c.unblock_mac(A)
        self.assertEqual((1, 1), (len(self.m.wifi_filter["mapmacLists"]), len(self.m.lan_filter["macBlackLists"])))

    def test_flags_sent_as_text_zero_count_as_off(self) -> None:
        self.m.lan_filter.update(MACFEnable="0", macBlackLists=[{"index": 1, "MAC": A, "Enable": "1"}])
        self.assertFalse(self.device(A).is_blocked)

    def test_lost_session_is_reported_by_every_command(self) -> None:
        self.m.logged = False
        for work in (lambda: self.c.block_mac(A), lambda: self.c.unblock_mac(A), self.c.get_devices, self.c.get_wifi,
                     self.c.get_parental, self.c.reboot, lambda: self.c.set_speed_limit_mac(A, 1, 1)):
            with self.assertRaises(rc.SessionLostError):
                work()

    def test_reboot_and_logout_that_were_never_sent_are_failures(self) -> None:
        self.m.stop()
        self.assertFalse(self.c.reboot()[0])
        self.assertFalse(self.c.logout())
        self.assertTrue(self.c.logged_in)
        self.m = FakeModem()

    def test_the_log_holds_no_password(self) -> None:
        self.c.set_wifi_password("SSID1", "Brand#New2026")
        self.c.change_login_password("test1234", "Admin#New2026")
        with open(rc._LOG_PATH, encoding="utf-8") as f:
            log = f.read()
        self.assertIn("SET_WLAN", log)
        self.assertNotIn("U2FsdGVk", log)  # base64 of "Salted__", the start of every encrypted password


class DeviceMacsTest(unittest.TestCase):
    @staticmethod
    def dev(name: str, mac: str, conn: str = "Wi-Fi 5G") -> rc.RouterDevice:
        return rc.RouterDevice(0, name, mac, "192.168.100.5", 0, 0, False, conn)

    def test_other_band_of_the_same_phone_is_offered(self) -> None:
        a = self.dev("iPhone", A)
        self.assertEqual([B], device_macs.extras(a, [a], {"iphone": [A, B]}, False))
        self.assertEqual([], device_macs.extras(a, [a], {"iphone": [A, B]}, True))

    def test_two_devices_with_one_name_are_never_mixed(self) -> None:
        a, b = self.dev("iPhone", A), self.dev("iPhone", B)
        known = {"iphone": [A, B]}
        self.assertEqual([], device_macs.extras(a, [a, b], known, False))
        self.assertTrue(device_macs.remember(known, [a, b]))
        self.assertEqual({}, known)

    def test_mac_with_its_own_row_is_left_out(self) -> None:
        a = self.dev("iPhone", A)
        self.assertEqual([], device_macs.extras(a, [a, self.dev("Laptop", B)], {"iphone": [A, B]}, False))

    def test_only_the_newest_macs_are_kept(self) -> None:
        known: dict[str, list[str]] = {}
        for i in range(9):
            device_macs.remember(known, [self.dev("iPhone", f"AA:00:00:00:00:0{i}")])
        self.assertEqual(device_macs.KEEP, len(known["iphone"]))
        self.assertEqual("AA:00:00:00:00:08", known["iphone"][-1])


if __name__ == "__main__":
    unittest.main()
