"""The real window against the fake modem: what happens when logout, login and running actions overlap.

Skipped where there is no desktop or customtkinter. No scan, ping, tray icon or update check is started.
"""

from __future__ import annotations

import gc
import os
import sys
import tempfile
import time
import unittest

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # never the real settings or log
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

try:
    import app as A

    A.ctk.CTk().destroy()
except Exception as exc:  # noqa: BLE001
    raise unittest.SkipTest(f"no window possible here: {exc}")

from tkinter import messagebox  # noqa: E402
from typing import Any, Callable  # noqa: E402

from fake_modem import FakeModem  # noqa: E402

LAPTOP = "AA:BB:CC:00:00:01"


class TestApp(A.StormFiberApp):
    _start_scan = _tick_ping = _start_tray_icon = lambda self: None

    def _check_update(self, silent: bool) -> None:
        pass


class AppSessionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.asked: list[str] = []
        self.answer: Any = True
        for name in ("askyesno", "askyesnocancel", "showerror"):
            setattr(messagebox, name, lambda title, *a, **k: (self.asked.append(title), self.answer)[1])
        self.m = FakeModem()
        self.m.single_login = True
        self.app = TestApp()
        self.app.geometry("1180x760+-5000+-5000")
        self.app._is_this_pc = lambda dev: dev.mac == "AA:BB:CC:00:00:04"
        self.errors: list[str] = []
        self.app.report_callback_exception = lambda *e: self.errors.append(repr(e[1]))
        self.login()

    def tearDown(self) -> None:
        self.app._on_close()
        # Free the closed window here: if the garbage collector did it in a worker thread of the next test, Tk would
        # wait a second for every variable and picture, and that test would time out.
        self.app = None
        gc.collect()
        self.assertFalse(self.m.logged, "the modem's login must be free after the app is closed")
        self.m.stop()
        self.assertEqual([], self.errors)

    def wait(self, cond: Callable[[], bool], sec: float = 15) -> None:
        end = time.time() + sec

        def poll() -> None:
            if cond() or time.time() > end:
                self.app.quit()
            else:
                self.app.after(20, poll)

        self.app.after(0, poll)
        self.app.mainloop()
        self.assertTrue(cond(), f"timed out; status: {self.status()}")

    def pump(self, sec: float) -> None:
        end = time.time() + sec
        self.wait(lambda: time.time() >= end, sec + 5)

    def status(self) -> str:
        return self.app.lbl_r_status.cget("text")

    def idle(self) -> None:
        self.wait(lambda: not self.app._router_busy)

    def login(self) -> None:
        self.app.entry_r_url.delete(0, "end")
        self.app.entry_r_url.insert(0, self.m.url.replace("http://", ""))  # typed without http://
        self.app.entry_r_pass.delete(0, "end")
        self.app.entry_r_pass.insert(0, "test1234")
        self.app._router_connect()
        self.wait(lambda: self.app.router_client is not None)

    def dev(self, mac: str = LAPTOP) -> Any:
        return next(d for d in self.app.router_devices if d.mac == mac)

    def free(self) -> None:
        self.wait(lambda: self.app.btn_r_connect.cget("state") == "normal")

    def test_logout_during_a_block_lets_the_block_finish_first(self) -> None:
        self.m.delay["ADD_MAP_MAC_FILTER"] = 0.4
        self.app._router_toggle_block(self.dev())
        self.pump(0.1)
        self.app._router_logout()
        self.assertIsNone(self.app.router_client)
        self.free()
        self.assertIn("Logged out", self.status())
        self.assertEqual("SET_WEB_LOGOUT", self.m.commands[-1])
        self.assertEqual((1, 1), (len(self.m.wifi_filter["mapmacLists"]), len(self.m.lan_filter["macBlackLists"])))
        self.assertIn("/8", self.m.rates["MacLimitDown"])

    def test_no_login_while_a_slow_logout_runs(self) -> None:
        self.m.delay["SET_WEB_LOGOUT"] = 0.5
        self.app._router_logout()
        self.app._router_connect()  # ignored
        self.free()
        self.login()
        self.pump(0.7)
        self.assertIsNotNone(self.app.router_client)
        self.assertIn("Connected as", self.status())

    def test_second_login_press_while_logged_in_does_nothing(self) -> None:
        n = self.m.commands.count("SET_WEB_LOGIN")
        self.app._router_connect()
        self.pump(0.2)
        self.assertEqual(n, self.m.commands.count("SET_WEB_LOGIN"))

    def test_old_speed_test_does_not_touch_the_new_session(self) -> None:
        self.app._router_section_select("Speed test")
        self.app.tools.start_speed_test()
        self.pump(0.3)
        self.app._router_logout()
        self.free()
        self.login()
        self.assertFalse(self.app.tools.speed_running)
        self.m.delay["ADD_MAP_MAC_FILTER"] = 1.5
        self.app._router_toggle_block(self.dev())
        self.pump(1.2)  # the old test wakes up in this time
        self.assertTrue(self.app._router_busy)
        self.assertIn("Blocking", self.status())
        self.idle()

    def test_refresh_then_logout_draws_no_cards(self) -> None:
        self.m.delay["GET_DEVICES_TOPO"] = 0.4
        self.app._router_refresh()
        self.app._router_logout()
        self.free()
        self.pump(0.5)
        self.assertEqual([], self.app.router_devices)
        self.assertIn("Logged out", self.status())

    def test_the_modem_gets_one_request_at_a_time(self) -> None:
        self.m.delay["GET_DEVICES_TOPO"] = 0.2
        for _ in range(3):
            self.app._router_refresh()
        self.app._router_section_select("Wi-Fi")  # opened while busy: loads by itself afterwards
        self.wait(lambda: self.app.tools.wifi_loaded)
        self.assertEqual(1, self.m.max_active)

    def test_lost_session_goes_back_to_the_login(self) -> None:
        self.m.logged = False
        self.app._router_toggle_block(self.dev())
        self.free()
        self.assertIsNone(self.app.router_client)
        self.assertIn("ended your session", self.status())

    def test_block_unblock_and_partial_block_on_the_cards(self) -> None:
        def texts(w: Any) -> list[str]:
            out = []
            for ch in w.winfo_children():
                try:
                    out.append(str(ch.cget("text")))
                except Exception:  # noqa: BLE001
                    pass
                out += texts(ch)
            return out

        self.app._router_toggle_block(self.dev())
        self.idle()
        self.assertIn("Test-Laptop   [BLOCKED]", texts(self.app.router_scroll))
        self.assertFalse(any("Reset Speed" in t for t in texts(self.app.router_scroll)))
        self.app._router_toggle_block(self.dev())
        self.idle()
        self.assertFalse(self.dev().is_blocked)
        self.m.rates["ModeDown"] = self.m.rates["ModeUp"] = 2
        self.m.rates["MacLimitDown"] = self.m.rates["MacLimitUp"] = ",".join(f"aa:00:00:00:00:0{i}/1024" for i in range(5))
        self.app._router_toggle_block(self.dev())
        self.idle()
        self.assertTrue(self.status().startswith("Only partly blocked"), self.status())
        self.assertIn("Test-Laptop   [PARTLY BLOCKED]", texts(self.app.router_scroll))

    def test_other_macs_only_after_a_yes(self) -> None:
        other = "AA:BB:CC:00:00:77"
        self.app.known_macs["test-laptop"] = [LAPTOP, other]
        self.answer = False  # "No = only this one"
        self.app._router_toggle_block(self.dev())
        self.idle()
        self.assertEqual([LAPTOP], [i["MAC"] for i in self.m.wifi_filter["mapmacLists"]])
        self.assertTrue(any("other addresses" in t for t in self.asked))

    def test_blocking_this_pcs_own_router_asks_first(self) -> None:
        self.app.net_info = A.NetworkInfo("x", "192.168.1.5", "255.255.255.0", "192.168.1.0/24", "192.168.100.12", "")
        self.answer = False
        self.app._router_toggle_block(self.dev("AA:BB:CC:00:00:02"))
        self.assertEqual(["Is this your router?"], self.asked)
        self.assertFalse(self.app._router_busy)

    def test_wifi_switch_shows_the_new_state(self) -> None:
        self.app._router_section_select("Wi-Fi")
        self.wait(lambda: self.app.tools.wifi_loaded and not self.app._router_busy)
        net = self.app.tools.wifi[0]
        self.app.tools._switches[net.index].deselect()
        self.app.tools._radio_toggled(net)
        self.idle()
        self.assertFalse(self.m.radio_on)
        self.assertFalse(self.app.tools.wifi[0].radio_on)
        self.assertIn("switched off", self.status())

    def test_parental_change_and_modem_password(self) -> None:
        self.app._router_section_select("Parental")
        self.wait(lambda: self.app.tools.parental is not None and not self.app._router_busy)
        self.app.tools.parental_change("Saving...", lambda c: c.add_schedule("Kids"))
        self.idle()
        self.assertEqual(["Kids"], [s.name for s in self.app.tools.parental.schedules])
        self.app.tools.run("...", lambda c: c.change_login_password("test1234", "Admin#New2026"), self.app.tools._password_done)
        self.wait(lambda: self.app.router_client is None)
        self.assertIn("password changed", self.status())

    def test_remember_password(self) -> None:
        import saved_login

        self.addCleanup(saved_login.forget)
        self.assertIsNone(saved_login.load(), "nothing is saved without the tick")
        self.app.chk_r_remember.toggle()  # ticked while logged in: saved now
        self.assertEqual((self.m.url, "admin", "test1234"), saved_login.load())
        with open(saved_login._path(), "rb") as fh:
            self.assertNotIn(b"test1234", fh.read())
        again = TestApp()  # the next start fills the form in
        again.withdraw()
        self.assertEqual(("test1234", 1), (again.entry_r_pass.get(), again.chk_r_remember.get()))
        again._on_close()
        del again
        gc.collect()
        self.app.tools.run("...", lambda c: c.change_login_password("test1234", "Admin#New2026"),
                           lambda ok, msg: self.app.tools._password_done(ok, msg, "Admin#New2026"))
        self.wait(lambda: self.app.router_client is None)
        self.assertEqual("Admin#New2026", saved_login.load()[2])
        self.app.chk_r_remember.toggle()
        self.assertFalse(os.path.exists(saved_login._path()))

    def test_a_wrong_password_is_not_remembered(self) -> None:
        import saved_login

        self.app._router_logout()
        self.free()
        self.app.chk_r_remember.toggle()
        self.app.entry_r_pass.insert("end", "x")
        self.app._router_connect()
        self.free()
        self.assertIsNone(saved_login.load())

    def test_a_new_version_is_told_once_and_shown_on_the_button(self) -> None:
        told: list[str] = []

        class Tray:
            notify = staticmethod(lambda message, title: told.append(message))
            stop = staticmethod(lambda: None)

        self.app.tray_icon = Tray()
        info = A.updater.UpdateInfo("9.9.9", "", "https://github.com/x", 1, "0" * 64)
        for _ in range(2):
            self.app._on_update_checked(info, "", True)
        self.assertEqual(1, len(told))
        self.assertIn("9.9.9", told[0])
        self.assertIn("9.9.9", self.app.btn_update.cget("text"))
        self.assertIn("9.9.9", self.app.lbl_update_bar.cget("text"))
        for tab in self.app.tabs:  # over every page
            self.app._show_tab(tab)
            self.app.update()
            self.assertTrue(self.app.update_bar.winfo_ismapped(), tab)
        self.app.btn_bar_later.invoke()
        self.app._on_update_checked(info, "", True)
        self.app.update()
        self.assertFalse(self.app.update_bar.winfo_ismapped(), "Later hides this version")
        self.app._on_update_checked(A.updater.UpdateInfo("9.9.10", "", info.url, 1, info.sha256), "", True)
        self.app.update()
        self.assertTrue(self.app.update_bar.winfo_ismapped(), "a newer version is shown again")

    def test_idle_logout_in_the_tray(self) -> None:
        self.app._minimize_to_tray()
        self.app._hidden_since -= self.app.IDLE_LOGOUT_SEC + 1
        self.app._logout_when_idle()
        self.free()
        self.assertFalse(self.m.logged)


if __name__ == "__main__":
    unittest.main()
