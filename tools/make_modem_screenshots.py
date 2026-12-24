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

modem = FakeModem()
modem.wlan = {"SSID1": ["Husnexa-Home", "Home#Wifi2024"], "SSID5": ["Husnexa-Home-5G", "Home#Wifi5G24"]}
app = A.StormFiberApp()
app.geometry("1180x760+60+30")
app.attributes("-topmost", True)


def pause(sec: float) -> None:
    time.sleep(sec)


def ui(fn):
    """Runs fn on the window's own thread: Tk calls from another thread fail now and then."""
    done, box = threading.Event(), {}

    def call() -> None:
        try:
            box["result"] = fn()
        except Exception as exc:  # noqa: BLE001
            box["error"] = exc
        done.set()

    app.after(0, call)
    if not done.wait(30):
        raise TimeoutError("the window does not answer")
    if "error" in box:
        raise box["error"]
    return box.get("result")


def wait_for(cond, sec: float = 90) -> None:
    end = time.time() + sec
    while not ui(cond):
        if time.time() > end:
            raise TimeoutError(ui(lambda: app.lbl_r_status.cget("text")))
        pause(0.1)


def shot(name: str) -> None:
    pause(0.6)
    x, y, w, h = ui(lambda: (app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()))
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(os.path.join(OUT, name + ".png"))
    print("saved", name, flush=True)


def status(text: str) -> None:
    ui(lambda: app.lbl_r_status.configure(text=text, text_color="#22C55E"))


def set_url(url: str) -> None:
    app.entry_r_url.delete(0, "end")
    app.entry_r_url.insert(0, url)


def show(section: str) -> None:
    ui(lambda: app._router_section_select(section))


def idle() -> bool:
    return not app._router_busy


def scenario() -> None:
    def login() -> None:
        set_url(modem.url)
        app.entry_r_pass.insert(0, "test1234")
        app._router_connect()

    ui(login)
    wait_for(lambda: app.router_client is not None)
    # same look as a real modem address in the picture (the fake one is on 127.0.0.1)
    ui(lambda: set_url(A.DEFAULT_ROUTER_URL))

    show("Wi-Fi")
    wait_for(lambda: app.tools.wifi_loaded and idle())
    ui(lambda: (app.tools.show_password.add("SSID1"), app.tools.draw_wifi()))
    status("Wi-Fi settings loaded from the modem.")
    shot("modem-wifi")

    show("Speed test")
    ui(app.tools.start_speed_test)
    wait_for(idle)
    status("Done. The numbers are the modem's averages.")
    shot("modem-speedtest")

    c = app.router_client
    c.add_schedule("Kids")
    sid = c.get_parental().schedules[0].index
    c.add_time(sid, "08:00", "20:30", {0, 1, 2, 3, 4})
    c.add_time(sid, "09:00", "22:00", {5, 6})
    c.add_parental_device(sid, "AA:BB:CC:00:00:03", "Guest-Phone")
    c.set_parental_enabled(True)
    show("Parental")
    wait_for(lambda: app.tools.parental is not None and idle())
    status("Parental control settings loaded from the modem.")
    shot("modem-parental")

    show("Modem")
    status("Connected as admin.")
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
