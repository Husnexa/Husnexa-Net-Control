"""Create the README screenshots of the modem tools (Wi-Fi, Speed test, Parental control, Modem) with FAKE data.

Run:  python tools/make_modem_screenshots.py
Output: docs/screenshots/modem-*.png
It talks to a fake modem on 127.0.0.1 (tests/fake_modem.py) and a temporary settings folder, so your real
modem and settings are never touched.
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "screenshots")
os.makedirs(OUT, exist_ok=True)
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # private demo settings
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from PIL import ImageGrab  # noqa: E402

import app as A  # noqa: E402
from fake_modem import FakeModem  # noqa: E402

A.StormFiberApp._start_scan = lambda self: None
A.StormFiberApp._auto_scan_tick = lambda self: None
A.StormFiberApp._tick_ping = lambda self: None
A.StormFiberMainClient = A.FiberHomeClient  # the fake modem is on 127.0.0.1, not 192.168.100.x

modem = FakeModem()
modem.wlan = {"SSID1": ["Husnexa-Home", "Home#Wifi2024"], "SSID5": ["Husnexa-Home-5G", "Home#Wifi5G24"]}
app = A.StormFiberApp()
app.geometry("1180x760+60+30")
app.attributes("-topmost", True)


def pause(sec: float) -> None:
    time.sleep(sec)


def shot(name: str) -> None:
    pause(0.6)
    x, y, w, h = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(os.path.join(OUT, name + ".png"))
    print("saved", name, flush=True)


def wait_idle() -> None:
    pause(0.4)
    end = time.time() + 90
    while app._router_busy and time.time() < end:
        pause(0.1)
    pause(0.8)


def scenario() -> None:
    app.entry_r_url.delete(0, "end")
    app.entry_r_url.insert(0, modem.url)
    app.entry_r_pass.insert(0, "test1234")
    app._router_connect()
    while app.router_client is None:
        pause(0.1)
    pause(1)
    # same look as a real modem address in the picture (the fake one is on 127.0.0.1)
    app.entry_r_url.delete(0, "end")
    app.entry_r_url.insert(0, A.DEFAULT_ROUTER_URL)

    app._router_section_select("Wi-Fi")
    while not app.tools.wifi_loaded:
        pause(0.1)
    app.tools.show_password.add("SSID1")
    app.tools.draw_wifi()
    app.lbl_r_status.configure(text="Wi-Fi settings loaded from the modem.", text_color="#22C55E")
    shot("modem-wifi")

    app._router_section_select("Speed test")
    app.tools.start_speed_test()
    wait_idle()
    app.lbl_r_status.configure(text="Done. The numbers are the modem's averages.", text_color="#22C55E")
    shot("modem-speedtest")

    c = app.router_client
    c.add_schedule("Kids")
    sid = c.get_parental().schedules[0].index
    c.add_time(sid, "08:00", "20:30", {0, 1, 2, 3, 4})
    c.add_time(sid, "09:00", "22:00", {5, 6})
    c.add_parental_device(sid, "AA:BB:CC:00:00:03", "Guest-Phone")
    c.set_parental_enabled(True)
    app._router_section_select("Parental")
    pause(1.5)
    app.lbl_r_status.configure(text="Parental control settings loaded from the modem.", text_color="#22C55E")
    shot("modem-parental")

    app._router_section_select("Modem")
    app.lbl_r_status.configure(text=f"Connected as admin.", text_color="#22C55E")
    shot("modem-modem")


def runner() -> None:
    try:
        scenario()
    except Exception:
        traceback.print_exc()
    finally:
        app._running = False
        modem.stop()
        app.after(0, app.quit)


threading.Thread(target=runner, daemon=True).start()
app.mainloop()
