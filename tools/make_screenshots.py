"""Create the README screenshots with FAKE data (no real devices, names or MACs).

Run:  python tools/make_screenshots.py
Output: docs/screenshots/*.png and demo.gif
It uses a temporary settings folder, so your real settings are never touched.
"""
from __future__ import annotations

import math
import os
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "screenshots")
os.makedirs(OUT, exist_ok=True)
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # private demo settings
sys.path.insert(0, ROOT)

import ctypes  # noqa: E402

from PIL import Image, ImageGrab  # noqa: E402

import app as A  # noqa: E402
from device_scanner import ConnectedDevice  # noqa: E402
from router_client import RouterDevice  # noqa: E402

# ---- fake PC apps -------------------------------------------------------
FAKE_APPS = {1: ("chrome.exe", 14), 2: ("Teams.exe", 6), 3: ("Spotify.exe", 4), 4: ("OneDrive.exe", 3),
             5: ("Discord.exe", 3), 6: ("steam.exe", 2), 7: ("svchost.exe", 2)}
conns = []
for pid, (_, n) in FAKE_APPS.items():
    conns += [types.SimpleNamespace(pid=pid, status="ESTABLISHED") for _ in range(n)]
A.psutil.net_connections = lambda kind="inet": conns
A.psutil.Process = lambda pid: types.SimpleNamespace(name=lambda: FAKE_APPS[pid][0])

# no real scanning / pinging while we take pictures
A.StormFiberApp._start_scan = lambda self: None
A.StormFiberApp._auto_scan_tick = lambda self: None
A.StormFiberApp._tick_ping = lambda self: None

ROUTER = [
    RouterDevice(0, "Pixel-8", "3A:7C:11:2B:90:E4", "192.168.1.12", 0, 0, False, "Wi-Fi 5G"),
    RouterDevice(1, "Galaxy-S23", "5E:21:8D:C0:47:19", "192.168.1.15", 2048, 2048, False, "Wi-Fi 2.4G"),
    RouterDevice(2, "iPhone-15", "A6:3F:52:7B:0D:C8", "192.168.1.18", 8, 8, True, "Wi-Fi 2.4G"),
    RouterDevice(3, "Redmi-Note-13", "76:D4:09:EE:31:5A", "192.168.1.21", 0, 0, False, "Wi-Fi 5G"),
    RouterDevice(4, "Living-Room-TV", "C2:18:6F:A3:7E:44", "192.168.1.24", 5120, 5120, False, "Wi-Fi 2.4G"),
    RouterDevice(5, "Office-Laptop", "9C:EB:E8:12:AB:30", "192.168.1.30", 0, 0, False, "Wi-Fi 5G"),
    RouterDevice(6, "My-PC", "A8:2B:DD:00:00:01", "192.168.1.10", 0, 0, False, "LAN"),
]


def scan_dev(ip, mac, name, role="Device", trust="Unknown", vendor="Mobile (Private MAC)", host="-"):
    return ConnectedDevice(ip=ip, mac=mac, hostname=host, vendor=vendor, nickname=name, role=role,
                           trust_status=trust, is_randomized_mac=role == "Device")


SCAN = [
    scan_dev("192.168.100.1", "20:5D:0D:00:00:01", "StormFiber Router", "Router", "Trusted", "Fiberhome Telecommunication"),
    scan_dev("192.168.1.10", "A8:2B:DD:00:00:01", "My-PC", "This PC", "Trusted", "Desktop PC", "My-PC"),
    scan_dev("192.168.1.12", "3A:7C:11:2B:90:E4", "Pixel-8", trust="Trusted"),
    scan_dev("192.168.1.15", "5E:21:8D:C0:47:19", "Galaxy-S23", trust="Trusted"),
    scan_dev("192.168.1.18", "A6:3F:52:7B:0D:C8", "iPhone-15"),
    scan_dev("192.168.1.21", "76:D4:09:EE:31:5A", "Redmi-Note-13"),
    scan_dev("192.168.1.24", "C2:18:6F:A3:7E:44", "Living-Room-TV", vendor="Samsung Electronics", host="Living-Room-TV"),
    scan_dev("192.168.1.30", "9C:EB:E8:12:AB:30", "Office-Laptop", trust="Trusted", vendor="Dell Inc.", host="Office-Laptop"),
]

app = A.StormFiberApp()
app.geometry("1180x760+60+30")
app.attributes("-topmost", True)
app.router_names.clear()
app.known_macs.clear()


def pump(seconds: float) -> None:
    import time

    end = time.time() + seconds
    while time.time() < end:
        app.update()
        time.sleep(0.02)


# fake speed numbers so the stats tab looks alive
tick = {"n": 0}


def fake_sample():
    tick["n"] += 1
    t = tick["n"]
    dl = 9_000_000 + 6_000_000 * math.sin(t / 5) + 2_500_000 * math.sin(t / 1.7)
    ul = 1_400_000 + 900_000 * math.sin(t / 4 + 1)
    return {"dl_bps": max(dl, 0), "ul_bps": max(ul, 0), "session_rx": 3.2e9, "session_tx": 5.1e8}


app.speed_tracker.sample = fake_sample
for _ in range(60):
    s = fake_sample()
    app.speed_graph.push(s["dl_bps"], s["ul_bps"])
app.lbl_ping_val.configure(text="21 ms", text_color="#22C55E")
app.lbl_gw_ping.configure(text="Router Ping: 2 ms")
app.lbl_subnet.configure(text="Subnet: 192.168.1.0/24")
app.lbl_devices_quick.configure(text=f"Connected Devices: {len(SCAN)}")
app.lbl_iface.configure(text="Adapter: Ethernet\nPC IP: 192.168.1.10")
app.lbl_gateway.configure(text="Router IP: 192.168.1.1")

# router tab
app.entry_r_url.delete(0, "end")
app.entry_r_url.insert(0, A.DEFAULT_ROUTER_URL)
app.router_devices = ROUTER
app.btn_r_refresh.configure(state="normal")
app.btn_r_logout.configure(state="normal")
app.section_bar.grid()  # the Devices / Wi-Fi / Speed test / Parental / Modem bar shown after a FiberHome login
app.lbl_r_status.configure(text=f"Loaded {len(ROUTER)} device(s) from router.", text_color="#22C55E")
app._render_router_devices()

# connected devices tab
app.devices = SCAN
app.lbl_scan_status.configure(text=f"Found {len(SCAN)} device(s) online  •  Unknown/Unverified: 3")
app.scan_progress.set(1.0)
app._render_devices()


def window_image():
    hwnd = ctypes.windll.user32.GetParent(app.winfo_id()) or app.winfo_id()
    rect = ctypes.wintypes.RECT()
    # visible frame only (GetWindowRect also includes the invisible resize border / shadow)
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)) != 0:
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    img = ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom), all_screens=True)
    if img.width > 1500:
        img = img.resize((1500, round(img.height * 1500 / img.width)))
    return img


def add_frame(img, ms: int) -> None:
    small = img.convert("RGB").resize((900, round(img.height * 900 / img.width)), Image.LANCZOS)
    frames.append(small.quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE))
    durations.append(ms)


def grab(name: str) -> None:
    pump(1.2)
    img = window_image()
    path = os.path.join(OUT, name)
    img.save(path, optimize=True)
    print("saved", path, img.size)


import ctypes.wintypes  # noqa: E402

frames, durations = [], []  # the demo GIF

for tab, fname in (("router_ctrl", "router-control.png"), ("devices", "connected-devices.png"),
                   ("stats", "live-speed.png"), ("apps", "pc-apps.png")):
    app._show_tab(tab)
    grab(fname)
    if tab == "stats":  # the graph moves
        for _ in range(12):
            pump(0.5)
            add_frame(window_image(), 300)
    else:
        add_frame(window_image(), 2200)

app._show_tab("router_ctrl")
for theme, fname in (("Light", "theme-light.png"), ("Ocean", "theme-ocean.png"), ("Purple", "theme-purple.png")):
    app.theme_var.set(theme)
    app._on_theme_change(theme)
    grab(fname)
    add_frame(window_image(), 1500)

frames[0].save(os.path.join(OUT, "demo.gif"), save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
print("saved demo.gif", len(frames), "frames")

app._running = False
app.destroy()
os._exit(0)
