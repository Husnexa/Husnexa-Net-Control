"""Husnexa Net Control - Windows Desktop Network & Router Manager (Crafted by M.Husnan)."""

from __future__ import annotations

import math
import os
import sys
import threading
import time
import tkinter as tk
import weakref
import winreg
from collections import Counter, deque
from dataclasses import astuple
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import customtkinter as ctk
import psutil
import pystray
from PIL import Image, ImageDraw

from device_scanner import (
    ConnectedDevice,
    load_device_config,
    save_device_config,
    scan_network,
)
from network_monitor import (
    NetworkInfo,
    SpeedTracker,
    format_bytes,
    format_speed,
    get_active_network_info,
    ping_host,
)
from modem_tools_ui import SECTIONS as ROUTER_SECTIONS, ModemToolsUI
from router_client import FiberHomeClient, RouterDevice, SessionLostError
import device_macs
import saved_login
import updater

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

import ctypes  # noqa: E402

try:  # own taskbar identity, so Windows shows this app's icon and not python/launcher's
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Husnexa.NetControl.1")
except Exception:
    pass

# ---------------------------------------------------------------------------
# Themes. The UI is written with the "Dark" palette; every other theme is a colour map
# applied to it at runtime (see StormFiberApp._apply_theme).
# ---------------------------------------------------------------------------
THEMES: dict[str, dict[str, str]] = {
    "Dark": {},
    "Light": {
        "#0B1120": "#F1F5F9", "#0F172A": "#E2E8F0", "#1E293B": "#FFFFFF", "#111827": "#F8FAFC",
        "#1F2937": "#E2E8F0", "#334155": "#64748B", "#475569": "#94A3B8",
        "#F8FAFC": "#0F172A", "#CBD5E1": "#334155", "#94A3B8": "#475569", "#6B7280": "#64748B",
        "#38BDF8": "#0369A1", "#F87171": "#B91C1C", "#F59E0B": "#B45309", "#22C55E": "#15803D",
        "#EF4444": "#B91C1C", "#A855F7": "#7E22CE",
    },
    "Ocean": {
        "#0B1120": "#06141B", "#0F172A": "#082029", "#1E293B": "#0E3340", "#111827": "#0A2530",
        "#1F2937": "#134452", "#334155": "#1F5668", "#475569": "#2C6E82",
        "#38BDF8": "#2DD4BF", "#2563EB": "#0D9488",
    },
    "Purple": {
        "#0B1120": "#120B20", "#0F172A": "#1A1030", "#1E293B": "#2A1B47", "#111827": "#1E1338",
        "#1F2937": "#352457", "#334155": "#4B3578", "#475569": "#5E4690",
        "#38BDF8": "#C4B5FD", "#2563EB": "#7C3AED", "#7C3AED": "#A855F7",
    },
}
DEFAULT_ROUTER_URL = "http://192.168.100.1"  # the modem: it owns the Wi-Fi, so Block / Speed Limit work here
THEME_APPEARANCE = {"Dark": "dark", "Light": "light", "Ocean": "dark", "Purple": "dark"}
_THEME_ATTRS = (
    "fg_color", "hover_color", "text_color", "border_color", "progress_color", "button_color",
    "button_hover_color", "scrollbar_button_color", "scrollbar_button_hover_color",
    "dropdown_fg_color", "dropdown_hover_color", "dropdown_text_color",
)
_ACTIVE_MAP: dict[str, str] = {}


def tc(color: str) -> str:
    """Map a base (Dark palette) colour through the active theme."""
    return _ACTIVE_MAP.get(color.upper(), color)


def _ring_color() -> str:
    # black / white are not keys of any theme map, so the theme walker leaves the ring alone
    return "#000000" if ctk.get_appearance_mode() == "Light" else "#FFFFFF"


def make_keyboard_accessible(widget, activate) -> None:
    """customtkinter widgets are drawn on a canvas that Tab skips. Make it take focus (only while the
    widget is enabled), show a visible ring while focused, and run `activate` on Space / Enter."""
    canvas = getattr(widget, "_canvas", None)
    if canvas is None:
        return

    def enabled(_win: str = "") -> str:
        try:
            return "1" if str(widget.cget("state")) == "normal" else "0"
        except Exception:
            return "1"

    canvas.configure(takefocus=canvas.register(enabled))

    def ring_on(_e=None) -> None:
        try:
            if isinstance(widget, ctk.CTkButton):
                widget._kb_prev = (widget.cget("border_width"), widget.cget("border_color"))
                widget.configure(border_width=2, border_color=_ring_color())
            else:
                canvas.configure(
                    highlightthickness=2, highlightbackground=canvas.cget("bg"), highlightcolor=_ring_color()
                )
        except Exception:
            pass

    def ring_off(_e=None) -> None:
        try:
            if isinstance(widget, ctk.CTkButton):
                width, color = getattr(widget, "_kb_prev", (0, None))
                widget.configure(border_width=width)
                if color is not None:
                    widget.configure(border_color=color)
            else:
                canvas.configure(highlightthickness=0)
        except Exception:
            pass

    def fire(_e=None) -> str:
        if enabled() == "1":
            activate()
        return "break"

    canvas.bind("<FocusIn>", ring_on, add="+")
    canvas.bind("<FocusOut>", ring_off, add="+")
    canvas.bind("<space>", fire, add="+")
    canvas.bind("<Return>", fire, add="+")


class FocusButton(ctk.CTkButton):
    """CTkButton that can be reached with Tab and pressed with Space / Enter."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        make_keyboard_accessible(self, self.invoke)


def _settings_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "HusnexaNetControl")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "settings.json")


def load_theme_name() -> str:
    try:
        import json

        with open(_settings_path(), encoding="utf-8-sig") as fh:
            name = json.load(fh).get("theme", "Dark")  # file may carry a BOM (utf-8-sig)
        return name if name in THEMES else "Dark"
    except Exception:
        return "Dark"


def load_router_names() -> dict[str, str]:
    """MAC -> device name as the router reports it (so the Connected Devices tab can show real names)."""
    try:
        import json

        with open(_settings_path(), encoding="utf-8-sig") as fh:
            data = json.load(fh).get("router_names", {})
        return {str(k).upper(): str(v) for k, v in data.items()}
    except Exception:
        return {}


def save_router_names(names: dict[str, str]) -> None:
    try:
        import json

        path = _settings_path()
        data: dict = {}
        try:
            with open(path, encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except Exception:
            pass
        data["router_names"] = names
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
    except Exception:
        pass


def load_known_macs() -> dict[str, list[str]]:
    """device name (lower) -> every MAC seen under that name (phones use a different MAC per Wi-Fi name)."""
    try:
        import json

        with open(_settings_path(), encoding="utf-8-sig") as fh:
            data = json.load(fh).get("known_macs", {})
        return {str(k): [str(m).upper() for m in v] for k, v in data.items()}
    except Exception:
        return {}


def save_known_macs(known: dict[str, list[str]]) -> None:
    try:
        import json

        path = _settings_path()
        data: dict = {}
        try:
            with open(path, encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except Exception:
            pass
        data["known_macs"] = known
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
    except Exception:
        pass


def load_limits_before_block() -> dict[str, list[int]]:
    """MAC -> [down, up] Kbps a device had before it was blocked, put back when it is unblocked."""
    try:
        import json

        with open(_settings_path(), encoding="utf-8-sig") as fh:
            data = json.load(fh).get("limits_before_block", {})
        return {str(k): [int(v[0]), int(v[1])] for k, v in data.items()}
    except Exception:
        return {}


def save_limits_before_block(limits: dict[str, list[int]]) -> None:
    try:
        import json

        path = _settings_path()
        data: dict = {}
        try:
            with open(path, encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except Exception:
            pass
        data["limits_before_block"] = limits
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
    except Exception:
        pass


def save_theme_name(name: str) -> None:
    try:
        import json

        path = _settings_path()
        data: dict = {}
        try:
            with open(path, encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except Exception:
            pass
        data["theme"] = name
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
    except Exception:
        pass


class SpeedGraph(ctk.CTkFrame):
    """Lightweight real-time dual-line speed chart using tkinter.Canvas."""

    def __init__(self, master, max_points: int = 60, **kwargs) -> None:
        super().__init__(master, **kwargs)
        self.max_points = max_points
        self.dl_history: deque[float] = deque([0.0] * max_points, maxlen=max_points)
        self.ul_history: deque[float] = deque([0.0] * max_points, maxlen=max_points)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(10, 4))
        ctk.CTkLabel(
            header,
            text="Live Traffic (Last 60s)",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left")

        legend = ctk.CTkFrame(header, fg_color="transparent")
        legend.pack(side="right")
        ctk.CTkLabel(legend, text="● Download", text_color="#38BDF8", font=ctk.CTkFont(size=12)).pack(
            side="left", padx=(0, 12)
        )
        ctk.CTkLabel(legend, text="● Upload", text_color="#A855F7", font=ctk.CTkFont(size=12)).pack(
            side="left"
        )

        self.canvas = tk.Canvas(
            self,
            height=180,
            bg="#111827",
            highlightthickness=0,
        )
        self.canvas.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.canvas.bind("<Configure>", lambda _e: self.redraw())

    def push(self, dl_bps: float, ul_bps: float) -> None:
        self.dl_history.append(dl_bps)
        self.ul_history.append(ul_bps)
        self.redraw()

    def redraw(self) -> None:
        c = self.canvas
        w = max(c.winfo_width(), 100)
        h = max(c.winfo_height(), 80)
        c.configure(bg=tc("#111827"))
        c.delete("all")

        pad_x = 10
        pad_y = 14
        plot_w = max(w - 2 * pad_x, 20)
        plot_h = max(h - 2 * pad_y, 20)

        peak = max(max(self.dl_history), max(self.ul_history), 128_000.0)
        for i in range(4):
            y = pad_y + (plot_h * i / 3)
            c.create_line(pad_x, y, w - pad_x, y, fill=tc("#1F2937"), dash=(3, 3))

        c.create_text(
            pad_x + 4,
            pad_y + 2,
            anchor="nw",
            text=f"Peak: {format_speed(peak)}",
            fill=tc("#6B7280"),
            font=("Segoe UI", 9),
        )

        def draw_series(series: deque[float], color: str) -> None:
            pts: list[float] = []
            n = len(series)
            for idx, val in enumerate(series):
                x = pad_x + (plot_w * idx / max(n - 1, 1))
                ratio = min(max(val / peak, 0.0), 1.0)
                y = pad_y + plot_h - (ratio * plot_h)
                pts.extend([x, y])
            if len(pts) >= 4:
                c.create_line(*pts, fill=color, width=2.2, smooth=True)

        draw_series(self.ul_history, tc("#A855F7"))
        draw_series(self.dl_history, tc("#38BDF8"))


class StormFiberApp(ctk.CTk):
    """Main desktop application window."""

    def __init__(self) -> None:
        super().__init__()
        self.title("Husnexa Net Control")
        self.geometry("1180x760")
        self.minsize(1000, 640)
        self._set_window_icon()
        # customtkinter re-applies its own default icon ~200 ms after start; set ours again afterwards.
        for delay in (300, 900, 2500):
            self.after(delay, self._set_window_icon)

        self._running = True
        self.net_info: Optional[NetworkInfo] = get_active_network_info()
        self.speed_tracker = SpeedTracker(
            self.net_info.interface_name if self.net_info else None
        )
        self.devices: list[ConnectedDevice] = []
        self.router_client: Optional[FiberHomeClient] = None
        self.router_devices: list[RouterDevice] = []
        self._router_busy = False  # True while a Block / Speed Limit / Reset call is running on the modem
        self.router_section = "Devices"  # which Router Control section is open (Devices, Wi-Fi, Speed test, ...)
        self._scanning = False
        self._scan_shown: Optional[list] = None  # what the device list shows, to redraw only after a change
        self._hidden_since: Optional[float] = None  # when the window went to the tray
        self._ping_busy = False
        self.auto_scan_var = ctk.BooleanVar(value=True)
        self.startup_var = ctk.BooleanVar(value=self._is_startup_enabled())
        self.tray_icon: Optional[pystray.Icon] = None
        self._login_used: Optional[tuple[str, str, str]] = None  # address, username, password of the last login

        self.known_macs: dict[str, list[str]] = load_known_macs()
        self.router_names: dict[str, str] = load_router_names()
        self._theme_name = load_theme_name()
        self.theme_var = ctk.StringVar(value=self._theme_name)
        self._theme_rec: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()
        _ACTIVE_MAP.clear()
        _ACTIVE_MAP.update(THEMES[self._theme_name])
        ctk.set_appearance_mode(THEME_APPEARANCE[self._theme_name])

        self.protocol("WM_DELETE_WINDOW", self._minimize_to_tray)
        self._build_layout()
        self._show_tab("router_ctrl")
        self._apply_theme()
        self.after(800, self._theme_tick)
        self._start_tray_icon()

        # Start live loops
        self.after(500, self._tick_speed)
        self.after(1200, self._tick_ping)
        self.after(400, self._start_scan)
        self.after(30000, self._auto_scan_tick)

    def _build_layout(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)  # row 0 is the update bar, empty until a new version is out

        # Sidebar
        sidebar = ctk.CTkFrame(self, width=220, corner_radius=0, fg_color="#0F172A")
        sidebar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        sidebar.grid_propagate(False)

        logo_path = self._resource_path("logo.png")
        if os.path.exists(logo_path):
            try:
                pil_logo = Image.open(logo_path).convert("RGBA")
                self._logo_ctk = ctk.CTkImage(
                    light_image=pil_logo,
                    dark_image=pil_logo,
                    size=(104, 104),
                )
                ctk.CTkLabel(
                    sidebar,
                    image=self._logo_ctk,
                    text="",
                ).pack(anchor="center", padx=16, pady=(20, 8))
            except Exception:
                pass

        ctk.CTkLabel(
            sidebar,
            text="Husnexa Net Control",
            font=ctk.CTkFont(size=17, weight="bold"),
            justify="center",
        ).pack(anchor="center", padx=16, pady=(4, 2))

        ctk.CTkLabel(
            sidebar,
            text="Crafted by M.Husnan",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#38BDF8",
        ).pack(anchor="center", padx=16, pady=(0, 16))

        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        nav_items = [
            ("router_ctrl", "🎛️  Router Control"),
            ("devices", "📱  Connected Devices"),
            ("stats", "📊  Live Speed & Stats"),
            ("apps", "🖥️  PC Apps & Hotspot"),
        ]
        for key, label in nav_items:
            btn = FocusButton(
                sidebar,
                text=label,
                anchor="w",
                height=40,
                corner_radius=8,
                fg_color="transparent",
                hover_color="#1E293B",
                text_color="#F8FAFC",
                font=ctk.CTkFont(size=13, weight="bold"),
                command=lambda k=key: self._show_tab(k),
            )
            btn.pack(fill="x", padx=14, pady=4)
            self.nav_buttons[key] = btn

        # Connection summary box at bottom of sidebar
        self.sidebar_info = ctk.CTkFrame(sidebar, fg_color="#1E293B", corner_radius=10)
        self.sidebar_info.pack(side="bottom", fill="x", padx=14, pady=16)

        self.lbl_iface = ctk.CTkLabel(
            self.sidebar_info,
            text="Interface: Detecting...",
            font=ctk.CTkFont(size=11),
            text_color="#CBD5E1",
            justify="left",
            wraplength=175,
        )
        self.lbl_iface.pack(anchor="w", padx=12, pady=(10, 4))

        self.lbl_gateway = ctk.CTkLabel(
            self.sidebar_info,
            text="Gateway: --",
            font=ctk.CTkFont(size=11),
            text_color="#38BDF8",
            justify="left",
        )
        self.lbl_gateway.pack(anchor="w", padx=12, pady=(0, 10))

        startup_switch = ctk.CTkSwitch(
            sidebar,
            text="Start with Windows",
            variable=self.startup_var,
            font=ctk.CTkFont(size=11),
            command=self._toggle_startup,
        )
        startup_switch.pack(side="bottom", anchor="w", padx=16, pady=(0, 6))
        make_keyboard_accessible(startup_switch, startup_switch.toggle)

        FocusButton(
            sidebar,
            text="⏻  Quit Completely",
            height=30,
            fg_color="#334155",
            hover_color="#991B1B",
            font=ctk.CTkFont(size=11),
            command=self._on_close,
        ).pack(side="bottom", fill="x", padx=14, pady=(0, 8))

        self._update_info: Optional[updater.UpdateInfo] = None
        self._update_busy = False
        self.btn_update = FocusButton(
            sidebar,
            text=f"🔄  Check for updates  (v{updater.APP_VERSION})",
            height=28,
            fg_color="#334155",
            font=ctk.CTkFont(size=11),
            command=self._update_clicked,
        )
        self.btn_update.pack(side="bottom", fill="x", padx=14, pady=(0, 8))
        self._update_told = ""  # the version the tray message was shown for
        self.after(4000, self._update_tick)

        theme_row = ctk.CTkFrame(sidebar, fg_color="transparent")
        theme_row.pack(side="bottom", fill="x", padx=14, pady=(0, 8))
        ctk.CTkLabel(theme_row, text="🎨 Theme", font=ctk.CTkFont(size=11)).pack(side="left")
        theme_menu = ctk.CTkOptionMenu(
            theme_row,
            values=list(THEMES),
            variable=self.theme_var,
            width=110,
            height=26,
            font=ctk.CTkFont(size=11),
            command=self._on_theme_change,
        )
        theme_menu.pack(side="right")
        make_keyboard_accessible(theme_menu, theme_menu._clicked)

        # Main Content Area
        self.content = ctk.CTkFrame(self, corner_radius=0, fg_color="#0B1120")
        self.content.grid(row=1, column=1, sticky="nsew")
        self._build_update_bar()
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        # Footer strip: the HX logo, bottom right of every tab
        footer = ctk.CTkFrame(self.content, fg_color="transparent", height=46, corner_radius=0)
        footer.grid(row=1, column=0, sticky="ew")
        footer.pack_propagate(False)
        try:
            hx = Image.open(self._resource_path("hx_logo.png")).convert("RGBA")
            height = 24
            width = round(hx.width * height / hx.height)
            self._footer_logo = ctk.CTkImage(light_image=hx, dark_image=hx, size=(width, height))
            # pack(side="right") fills from the right edge: name first, then the logo to its left
            ctk.CTkLabel(
                footer, text="by M.Husnan", font=ctk.CTkFont(size=12, weight="bold"), text_color="#F8FAFC"
            ).pack(side="right", padx=(6, 22), pady=(0, 8))
            ctk.CTkLabel(footer, image=self._footer_logo, text="").pack(side="right", pady=(0, 8))
        except Exception:
            pass  # the logo is decoration: never stop the app for it

        self.tabs: dict[str, ctk.CTkFrame] = {
            "router_ctrl": self._build_router_ctrl_tab(),
            "stats": self._build_stats_tab(),
            "devices": self._build_devices_tab(),
            "apps": self._build_apps_tab(),
        }

        self._refresh_sidebar_network()

    def _set_window_icon(self) -> None:
        """Window / taskbar icon (the HX icon), independent of the sidebar logo."""
        try:
            ico_path = self._resource_path("app.ico")
            if os.path.exists(ico_path):
                self.iconbitmap(ico_path)
            png_path = self._resource_path("tray_icon.png")
            if os.path.exists(png_path):
                self._win_icon_img = tk.PhotoImage(file=png_path)
                self.iconphoto(True, self._win_icon_img)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Theme engine
    # ------------------------------------------------------------------
    def _on_theme_change(self, name: str) -> None:
        if name not in THEMES:
            return
        self._theme_name = name
        _ACTIVE_MAP.clear()
        _ACTIVE_MAP.update(THEMES[name])
        ctk.set_appearance_mode(THEME_APPEARANCE[name])
        save_theme_name(name)
        self._apply_theme()

    def _theme_widgets(self, w):
        yield w
        for child in w.winfo_children():
            yield from self._theme_widgets(child)

    def _apply_theme(self) -> None:
        """Recolour every CTk widget from its original (Dark palette) colour through the active map.

        A colour the code set after the last pass (e.g. a status label going green) is detected because
        it differs from what we applied, and is treated as a new base colour."""
        mapping = _ACTIVE_MAP
        for w in self._theme_widgets(self):
            if isinstance(w, ctk.CTkScrollableFrame):
                # a scrollable frame is a plain tk.Frame + canvas: copy the colour of its (themed) outer frame
                try:
                    col = w._parent_frame.cget("fg_color")
                    if isinstance(col, str) and col.startswith("#"):
                        tk.Frame.configure(w, bg=col)
                        w._parent_canvas.configure(bg=col)
                        for card in w.winfo_children():  # rounded cards keep a corner colour = list background
                            if isinstance(card, ctk.CTkBaseClass):
                                cur_bg = card.cget("bg_color")
                                if isinstance(cur_bg, str) and cur_bg.upper() != col.upper():
                                    card.configure(bg_color=col)
                except Exception:
                    pass
                continue
            if not (w is self or isinstance(w, ctk.CTkBaseClass)):
                continue
            rec = self._theme_rec.setdefault(w, {})
            for attr in _THEME_ATTRS:
                if not hasattr(w, "_" + attr):
                    continue
                try:
                    cur = w.cget(attr)
                except Exception:
                    continue
                if not isinstance(cur, str) or not cur.startswith("#"):
                    continue
                orig, applied = rec.get(attr, (None, None))
                if applied is None or cur.upper() != applied.upper():
                    orig = cur
                new = mapping.get(orig.upper(), orig)
                rec[attr] = (orig, new)
                if new.upper() != cur.upper():
                    try:
                        w.configure(**{attr: new})
                    except Exception:
                        pass
        graph = getattr(self, "speed_graph", None)
        if graph is not None:
            graph.redraw()

    def _theme_tick(self) -> None:
        if not self._running:
            return
        try:
            if self._theme_name != "Dark":
                self._apply_theme()
        finally:
            self.after(800, self._theme_tick)

    def _refresh_sidebar_network(self) -> None:
        if self.net_info:
            self.lbl_iface.configure(
                text=f"Adapter: {self.net_info.interface_name}\nPC IP: {self.net_info.local_ip}"
            )
            gw = self.net_info.gateway_ip or "Not detected"
            self.lbl_gateway.configure(text=f"Router IP: {gw}")
        else:
            self.lbl_iface.configure(text="No active network found")
            self.lbl_gateway.configure(text="Router IP: --")

    def _show_tab(self, name: str) -> None:
        for k, frame in self.tabs.items():
            if k == name:
                frame.grid(row=0, column=0, sticky="nsew", padx=20, pady=(20, 0))
                self.nav_buttons[k].configure(fg_color="#2563EB")
            else:
                frame.grid_forget()
                self.nav_buttons[k].configure(fg_color="transparent")
        if name == "apps":
            self._refresh_apps_list()

    # ------------------------------------------------------------------
    # Tab 1: Live Speed & Stats
    # ------------------------------------------------------------------
    def _build_stats_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content, fg_color="transparent")
        frame.grid_columnconfigure((0, 1, 2, 3), weight=1)

        ctk.CTkLabel(
            frame,
            text="Internet Speed & Network Health",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 16))

        self.lbl_dl_val = self._make_stat_card(frame, 0, "Download Speed", "0 Kbps", "#38BDF8")
        self.lbl_ul_val = self._make_stat_card(frame, 1, "Upload Speed", "0 Kbps", "#A855F7")
        self.lbl_ping_val = self._make_stat_card(frame, 2, "Ping (8.8.8.8)", "-- ms", "#22C55E")
        self.lbl_data_val = self._make_stat_card(frame, 3, "Session Data", "0 B", "#F59E0B")

        self.speed_graph = SpeedGraph(frame, fg_color="#111827", corner_radius=12)
        self.speed_graph.grid(row=2, column=0, columnspan=4, sticky="nsew", pady=(18, 16))
        frame.grid_rowconfigure(2, weight=1)

        details = ctk.CTkFrame(frame, fg_color="#111827", corner_radius=12)
        details.grid(row=3, column=0, columnspan=4, sticky="ew")
        details.grid_columnconfigure((0, 1, 2), weight=1)

        self.lbl_gw_ping = ctk.CTkLabel(
            details, text="Router Ping: -- ms", font=ctk.CTkFont(size=13), text_color="#CBD5E1"
        )
        self.lbl_gw_ping.grid(row=0, column=0, padx=16, pady=14, sticky="w")

        self.lbl_subnet = ctk.CTkLabel(
            details,
            text=f"Subnet: {self.net_info.subnet_cidr if self.net_info else '--'}",
            font=ctk.CTkFont(size=13),
            text_color="#CBD5E1",
        )
        self.lbl_subnet.grid(row=0, column=1, padx=16, pady=14)

        self.lbl_devices_quick = ctk.CTkLabel(
            details, text="Connected Devices: Scanning...", font=ctk.CTkFont(size=13), text_color="#38BDF8"
        )
        self.lbl_devices_quick.grid(row=0, column=2, padx=16, pady=14, sticky="e")

        return frame

    def _make_stat_card(
        self, parent: ctk.CTkFrame, col: int, title: str, initial: str, accent: str
    ) -> ctk.CTkLabel:
        card = ctk.CTkFrame(parent, fg_color="#111827", corner_radius=12)
        card.grid(row=1, column=col, sticky="ew", padx=(0 if col == 0 else 6, 0 if col == 3 else 6))
        ctk.CTkLabel(
            card, text=title, font=ctk.CTkFont(size=12), text_color="#94A3B8"
        ).pack(anchor="w", padx=14, pady=(12, 2))
        val_lbl = ctk.CTkLabel(
            card, text=initial, font=ctk.CTkFont(size=20, weight="bold"), text_color=accent
        )
        val_lbl.pack(anchor="w", padx=14, pady=(0, 14))
        return val_lbl

    def _tick_speed(self) -> None:
        if not self._running:
            return
        self.after(1000, self._tick_speed)  # first, so one failed reading never stops the loop
        sample = self.speed_tracker.sample()
        self.lbl_dl_val.configure(text=format_speed(sample["dl_bps"]))
        self.lbl_ul_val.configure(text=format_speed(sample["ul_bps"]))
        total_session = sample["session_rx"] + sample["session_tx"]
        self.lbl_data_val.configure(text=f"{format_bytes(total_session)}")
        self.speed_graph.push(sample["dl_bps"], sample["ul_bps"])

    def _tick_ping(self) -> None:
        if not self._running:
            return
        if not self._ping_busy:
            self._ping_busy = True
            gw = self.net_info.gateway_ip if self.net_info else ""

            def worker() -> None:
                inet_ms = ping_host("8.8.8.8", 900)
                gw_ms = ping_host(gw, 700) if gw else None
                if self._running:
                    self.after(0, lambda: self._apply_ping(inet_ms, gw_ms))

            threading.Thread(target=worker, daemon=True).start()
        self.after(3000, self._tick_ping)

    def _apply_ping(self, inet_ms: Optional[float], gw_ms: Optional[float]) -> None:
        self._ping_busy = False
        if inet_ms is None:
            self.lbl_ping_val.configure(text="Offline", text_color="#EF4444")
        else:
            color = "#22C55E" if inet_ms < 60 else ("#F59E0B" if inet_ms < 130 else "#EF4444")
            self.lbl_ping_val.configure(text=f"{inet_ms:.0f} ms", text_color=color)

        if gw_ms is None:
            self.lbl_gw_ping.configure(text="Router Ping: --")
        else:
            self.lbl_gw_ping.configure(text=f"Router Ping: {gw_ms:.0f} ms")

    # ------------------------------------------------------------------
    # Tab 2: Connected Devices (Name + MAC Address + Trust Alerts)
    # ------------------------------------------------------------------
    def _build_devices_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(2, weight=1)

        top = ctk.CTkFrame(frame, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        top.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            top,
            text="Connected Mobiles & PCs (Names & MAC)",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).grid(row=0, column=0, sticky="w")

        controls = ctk.CTkFrame(top, fg_color="transparent")
        controls.grid(row=0, column=1, sticky="e")

        ctk.CTkSwitch(
            controls,
            text="Auto-Scan (30s)",
            variable=self.auto_scan_var,
            font=ctk.CTkFont(size=12),
        ).pack(side="left", padx=(0, 14))

        self.btn_scan = FocusButton(
            controls,
            text="🔄  Scan Network",
            width=150,
            height=36,
            command=self._start_scan,
        )
        self.btn_scan.pack(side="left")

        status_row = ctk.CTkFrame(frame, fg_color="#111827", corner_radius=10)
        status_row.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        status_row.grid_columnconfigure(0, weight=1)

        self.lbl_scan_status = ctk.CTkLabel(
            status_row,
            text="Ready to scan your Wi-Fi network.",
            font=ctk.CTkFont(size=12),
            text_color="#CBD5E1",
        )
        self.lbl_scan_status.grid(row=0, column=0, sticky="w", padx=14, pady=10)

        self.scan_progress = ctk.CTkProgressBar(status_row, width=180)
        self.scan_progress.grid(row=0, column=1, padx=14, pady=10)
        self.scan_progress.set(0)

        self.devices_scroll = ctk.CTkScrollableFrame(frame, fg_color="#111827", corner_radius=12)
        self.devices_scroll.grid(row=2, column=0, sticky="nsew")
        self.devices_scroll.grid_columnconfigure(0, weight=1)

        return frame

    def _auto_scan_tick(self) -> None:
        if not self._running:
            return
        self.after(30000, self._auto_scan_tick)
        if self._is_hidden():  # in the tray nobody looks at the list
            self._logout_when_idle()
        elif self.auto_scan_var.get() and not self._scanning:
            self._start_scan()

    def _is_hidden(self) -> bool:
        return self.state() in ("withdrawn", "iconic")

    IDLE_LOGOUT_SEC = 600

    def _logout_when_idle(self) -> None:
        """The modem allows one login: do not hold it for hours while the app sits in the tray."""
        if self._hidden_since is None or self.router_client is None or self._router_busy:
            return
        if time.monotonic() - self._hidden_since >= self.IDLE_LOGOUT_SEC:
            self._end_and_logout("Logged out after 10 minutes in the tray, so the modem's only login is free. Log in again to continue.", "#F59E0B")

    def _start_scan(self) -> None:
        if self._scanning:
            return
        self.net_info = get_active_network_info()
        self._refresh_sidebar_network()

        if not self.net_info:
            self.lbl_scan_status.configure(text="No active Wi-Fi/Ethernet network detected.")
            return
        self.speed_tracker.set_interface(self.net_info.interface_name)

        self._scanning = True
        self.btn_scan.configure(state="disabled", text="Scanning...")
        self.scan_progress.set(0.05)
        self.lbl_scan_status.configure(
            text=f"Scanning {self.net_info.subnet_cidr} for device names & MAC addresses..."
        )

        info = self.net_info

        def progress_cb(done: int, total: int) -> None:
            if self._running:
                self.after(0, lambda: self.scan_progress.set(done / max(total, 1)))

        def worker() -> None:
            found, err = None, ""
            try:
                found = scan_network(
                    subnet_cidr=info.subnet_cidr,
                    local_ip=info.local_ip,
                    local_mac=info.mac_address,
                    gateway_ip=info.gateway_ip,
                    progress_cb=progress_cb,
                )
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
            if self._running:
                self.after(0, lambda: self._finish_scan(found, err))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_scan(self, found: Optional[list[ConnectedDevice]], err: str = "") -> None:
        self._scanning = False
        self.btn_scan.configure(state="normal", text="🔄  Scan Network")
        self.scan_progress.set(1.0)
        if found is None:
            self.lbl_scan_status.configure(text=f"The scan failed: {err}")
            return
        snapshot = [astuple(d) for d in found]  # before drawing, which may fill in the modem's names

        unknown_count = sum(1 for d in found if d.trust_status == "Unknown")
        self.lbl_scan_status.configure(
            text=f"Found {len(found)} device(s) online  •  Unknown/Unverified: {unknown_count}"
        )
        self.lbl_devices_quick.configure(text=f"Connected Devices: {len(found)}")
        if snapshot != self._scan_shown:
            self._scan_shown = snapshot
            self.devices = found
            self._render_devices()

    def _render_devices(self) -> None:
        for child in self.devices_scroll.winfo_children():
            child.destroy()

        if not self.devices:
            ctk.CTkLabel(
                self.devices_scroll,
                text="No devices found yet. Click 'Scan Network' to discover devices.",
                text_color="#94A3B8",
            ).pack(pady=30)
            return

        saved_cfg = load_device_config()
        for idx, dev in enumerate(self.devices):
            # Use the router's real name unless the user gave this device their own nickname.
            router_name = self.router_names.get(dev.mac.upper(), "")
            if router_name and dev.role == "Device":
                saved_nick = saved_cfg.get(dev.mac, {}).get("nickname", "")
                is_default = (
                    not saved_nick
                    or saved_nick.startswith(dev.vendor)
                    or saved_nick == dev.hostname
                    or saved_nick.startswith("Mobile (")
                )
                if is_default:
                    dev.nickname = router_name
            card = ctk.CTkFrame(self.devices_scroll, fg_color="#1E293B", corner_radius=10)
            card.grid(row=idx, column=0, sticky="ew", padx=8, pady=6)
            card.grid_columnconfigure(1, weight=1)

            badge_color = (
                "#2563EB" if dev.role == "Router" else ("#16A34A" if dev.role == "This PC" else "#475569")
            )
            ctk.CTkLabel(
                card,
                text=dev.role,
                width=74,
                height=28,
                corner_radius=6,
                fg_color=badge_color,
                font=ctk.CTkFont(size=11, weight="bold"),
            ).grid(row=0, column=0, rowspan=2, padx=(12, 12), pady=12)

            # Row 0: Device Name + Vendor
            name_line = f"{dev.nickname}   •   {dev.vendor}"
            ctk.CTkLabel(
                card,
                text=name_line,
                font=ctk.CTkFont(size=14, weight="bold"),
                anchor="w",
            ).grid(row=0, column=1, sticky="w", pady=(10, 0))

            # Row 1: Prominent MAC + IP + Hostname
            mac_line = f"MAC: {dev.mac}    |    IP: {dev.ip}    |    Net Name: {dev.hostname}"
            ctk.CTkLabel(
                card,
                text=mac_line,
                font=ctk.CTkFont(size=12),
                text_color="#38BDF8",
                anchor="w",
            ).grid(row=1, column=1, sticky="w", pady=(2, 10))

            actions = ctk.CTkFrame(card, fg_color="transparent")
            actions.grid(row=0, column=2, rowspan=2, padx=12, pady=8, sticky="e")

            trust_color = (
                "#15803D"
                if dev.trust_status == "Trusted"
                else ("#B91C1C" if dev.trust_status == "Blocked-Note" else "#B45309")
            )
            FocusButton(
                actions,
                text=dev.trust_status,
                width=95,
                height=28,
                fg_color=trust_color,
                hover_color="#334155",
                font=ctk.CTkFont(size=11, weight="bold"),
                command=lambda d=dev: self._cycle_trust(d),
            ).pack(side="left", padx=4)

            FocusButton(
                actions,
                text="Rename",
                width=68,
                height=28,
                fg_color="#334155",
                command=lambda d=dev: self._rename_device(d),
            ).pack(side="left", padx=4)

            FocusButton(
                actions,
                text="Copy MAC",
                width=78,
                height=28,
                fg_color="#334155",
                command=lambda m=dev.mac: self._copy_mac(m),
            ).pack(side="left", padx=4)

    def _cycle_trust(self, dev: ConnectedDevice) -> None:
        order = ["Trusted", "Unknown", "Blocked-Note"]
        next_status = order[(order.index(dev.trust_status) + 1) % len(order)] if dev.trust_status in order else "Trusted"
        dev.trust_status = next_status
        cfg = load_device_config()
        entry = cfg.get(dev.mac, {})
        entry["trust"] = next_status
        entry["nickname"] = dev.nickname
        cfg[dev.mac] = entry
        save_device_config(cfg)
        self._render_devices()

    def _rename_device(self, dev: ConnectedDevice) -> None:
        dialog = ctk.CTkInputDialog(
            text=f"Enter nickname for {dev.ip} ({dev.mac}):",
            title="Rename Device",
        )
        new_name = dialog.get_input()
        if new_name and new_name.strip():
            dev.nickname = new_name.strip()
            cfg = load_device_config()
            entry = cfg.get(dev.mac, {})
            entry["nickname"] = dev.nickname
            entry["trust"] = dev.trust_status
            cfg[dev.mac] = entry
            save_device_config(cfg)
            self._render_devices()

    def _copy_mac(self, mac: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(mac)
        self.lbl_scan_status.configure(text=f"Copied MAC {mac} to clipboard!")

    # ------------------------------------------------------------------
    # Tab 3: PC Apps & Hotspot (No Router Login Needed)
    # ------------------------------------------------------------------
    def _build_apps_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(2, weight=1)

        top = ctk.CTkFrame(frame, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        top.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            top,
            text="PC Internet Apps & Speed Control Options",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).grid(row=0, column=0, sticky="w")

        FocusButton(
            top,
            text="🔄  Refresh Apps",
            width=130,
            height=34,
            command=self._refresh_apps_list,
        ).grid(row=0, column=1, sticky="e")

        # Hotspot / Speed Limit Info Card
        info_card = ctk.CTkFrame(frame, fg_color="#111827", corner_radius=12)
        info_card.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        info_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            info_card,
            text="Tips: what works without a router login",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#38BDF8",
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(12, 4))

        ctk.CTkLabel(
            info_card,
            text=(
                "• Connected Devices (Names + MACs) & Live Speed work without any router login.\n"
                "• Block / Speed Limit for phones: use the Router Control tab (modem admin login). "
                "To control phones from this PC instead, turn on Windows Mobile Hotspot and connect them to it."
            ),
            font=ctk.CTkFont(size=12),
            text_color="#CBD5E1",
            justify="left",
            wraplength=540,
        ).grid(row=1, column=0, sticky="w", padx=16, pady=(0, 12))

        FocusButton(
            info_card,
            text="📶  Open Windows Hotspot",
            height=36,
            command=lambda: os.startfile("ms-settings:network-mobilehotspot"),
        ).grid(row=0, column=1, rowspan=2, padx=16, pady=12)

        # Active Apps List
        self.apps_scroll = ctk.CTkScrollableFrame(frame, fg_color="#111827", corner_radius=12)
        self.apps_scroll.grid(row=2, column=0, sticky="nsew")
        self.apps_scroll.grid_columnconfigure(0, weight=1)

        return frame

    def _refresh_apps_list(self) -> None:
        for child in self.apps_scroll.winfo_children():
            child.destroy()

        counts: Counter[str] = Counter()
        read_error = ""
        try:
            for conn in psutil.net_connections(kind="inet"):
                if conn.pid and conn.status in ("ESTABLISHED", "SYN_SENT", "CLOSE_WAIT"):
                    try:
                        name = psutil.Process(conn.pid).name()
                        counts[name] += 1
                    except Exception:
                        pass  # that process ended or is protected: skip only it
        except Exception as exc:
            read_error = f"{type(exc).__name__}: {exc}"

        if read_error:
            ctk.CTkLabel(
                self.apps_scroll,
                text=f"Could not read this PC's connections ({read_error}). Try Refresh Apps, or run the app as administrator.",
                text_color="#F59E0B",
                wraplength=560,
                justify="left",
            ).pack(pady=24, padx=16)
            return

        if not counts:
            ctk.CTkLabel(
                self.apps_scroll,
                text="No active internet connections detected on this PC right now.",
                text_color="#94A3B8",
            ).pack(pady=24)
            return

        for idx, (proc_name, conn_cnt) in enumerate(counts.most_common(25)):
            row = ctk.CTkFrame(self.apps_scroll, fg_color="#1E293B", corner_radius=8)
            row.grid(row=idx, column=0, sticky="ew", padx=8, pady=4)
            row.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                row,
                text=proc_name,
                font=ctk.CTkFont(size=13, weight="bold"),
                anchor="w",
            ).grid(row=0, column=0, sticky="w", padx=14, pady=8)

            ctk.CTkLabel(
                row,
                text=f"{conn_cnt} active connection(s)",
                font=ctk.CTkFont(size=12),
                text_color="#38BDF8",
            ).grid(row=0, column=1, sticky="e", padx=14, pady=8)

    # ------------------------------------------------------------------
    # Tab 4: FiberHome SR1041E Router Control (Names, Block/Unblock, Speed Limit)
    # ------------------------------------------------------------------
    def _build_router_ctrl_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(3, weight=1)

        ctk.CTkLabel(
            frame,
            text="Husnexa Router Control (Devices, Wi-Fi, Parental & more)",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 12))

        # Login bar
        login_card = ctk.CTkFrame(frame, fg_color="#111827", corner_radius=12)
        login_card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        login_card.grid_columnconfigure(6, weight=1)

        self.entry_r_url = ctk.CTkEntry(login_card, width=180, placeholder_text=DEFAULT_ROUTER_URL)
        self.entry_r_url.insert(0, DEFAULT_ROUTER_URL)
        self.entry_r_url.grid(row=0, column=0, padx=(12, 6), pady=12)

        self.entry_r_user = ctk.CTkEntry(login_card, width=110, placeholder_text="Username")
        self.entry_r_user.insert(0, "admin")
        self.entry_r_user.grid(row=0, column=1, padx=6, pady=12)

        self.entry_r_pass = ctk.CTkEntry(login_card, width=150, placeholder_text="Router Password", show="*")
        self.entry_r_pass.grid(row=0, column=2, padx=6, pady=12)

        self.btn_r_connect = FocusButton(
            login_card,
            text="🔐  Login & Load",
            width=130,
            command=self._router_connect,
        )
        self.btn_r_connect.grid(row=0, column=3, padx=6, pady=12)

        self.btn_r_refresh = FocusButton(
            login_card,
            text="🔄  Refresh",
            width=95,
            fg_color="#334155",
            state="disabled",
            command=self._router_refresh,
        )
        self.btn_r_refresh.grid(row=0, column=4, padx=6, pady=12)

        self.btn_r_logout = FocusButton(
            login_card,
            text="🚪  Logout",
            width=95,
            fg_color="#7F1D1D",
            hover_color="#991B1B",
            state="disabled",
            command=self._router_logout,
        )
        self.btn_r_logout.grid(row=0, column=5, padx=6, pady=12)

        for entry in (self.entry_r_url, self.entry_r_user, self.entry_r_pass):
            entry.bind("<Return>", lambda _e: self._router_connect())

        self.chk_r_remember = ctk.CTkCheckBox(
            login_card, text="Remember password", font=ctk.CTkFont(size=12), checkbox_width=18, checkbox_height=18,
            command=self._remember_changed,
        )
        self.chk_r_remember.grid(row=1, column=0, columnspan=7, sticky="w", padx=14, pady=(0, 8))
        make_keyboard_accessible(self.chk_r_remember, self.chk_r_remember.toggle)
        saved = saved_login.load()
        if saved:
            for entry, value in zip((self.entry_r_url, self.entry_r_user, self.entry_r_pass), saved):
                entry.delete(0, "end")
                entry.insert(0, value)
            self.chk_r_remember.select()

        self.lbl_r_status = ctk.CTkLabel(
            login_card,
            text="Enter the modem (192.168.100.1) admin username & password to block / limit devices.",
            font=ctk.CTkFont(size=12),
            text_color="#94A3B8",
            anchor="w",
            justify="left",
            wraplength=720,
        )
        self.lbl_r_status.grid(row=2, column=0, columnspan=7, sticky="w", padx=14, pady=(0, 10))

        # Sections (Devices / Wi-Fi / Speed test / Parental / Modem): shown after login on the 192.168.100.1 modem
        self.section_bar = ctk.CTkFrame(frame, fg_color="transparent")
        self.section_bar.grid(row=2, column=0, sticky="w", pady=(0, 8))
        self.section_buttons: dict[str, FocusButton] = {}
        for i, name in enumerate(ROUTER_SECTIONS):
            btn = FocusButton(
                self.section_bar, text=name, width=110, height=32,
                fg_color="#2563EB" if name == "Devices" else "#334155",
                command=lambda n=name: self._router_section_select(n),
            )
            btn.grid(row=0, column=i, padx=(0, 8))
            self.section_buttons[name] = btn
        self.section_bar.grid_remove()

        self.router_scroll = ctk.CTkScrollableFrame(frame, fg_color="#111827", corner_radius=12)
        self.router_scroll.grid(row=3, column=0, sticky="nsew")
        self.router_scroll.grid_columnconfigure(0, weight=1)
        self.tools = ModemToolsUI(self, FocusButton, make_keyboard_accessible)

        return frame

    def _router_section_select(self, name: str) -> None:
        self.router_section = name
        for n, b in self.section_buttons.items():
            b.configure(fg_color="#2563EB" if n == name else "#334155")
        if name == "Devices":
            self._render_router_devices()
        else:
            self.tools.show(name)

    def _router_session_ended(self, msg: str, color: str) -> None:
        """The login is over (logout, modem restart, new modem password): back to the login screen state."""
        self.router_client = None
        self.router_devices = []
        self._router_busy = False
        self.btn_r_connect.configure(state="normal", text="🔐  Login & Load")
        self.btn_r_refresh.configure(state="disabled")
        self.btn_r_logout.configure(state="disabled")
        self.section_bar.grid_remove()
        self.router_section = "Devices"
        for n, b in self.section_buttons.items():
            b.configure(fg_color="#2563EB" if n == "Devices" else "#334155")
        self.tools.reset()
        self._render_router_devices()
        self.lbl_r_status.configure(text=msg, text_color=color)

    # ---- work on the modem: one job at a time, and an answer only counts for the login it was asked with ----

    def _modem_job(self, work: Callable[[FiberHomeClient], Any], done: Callable[[Any, Optional[Exception]], None], lock: bool = True) -> None:
        """Runs work(client) off the UI thread and then done(result, error) on it. The caller has claimed the modem.
        lock=False: the work takes client.job_lock itself for each request (the long speed test)."""
        client = self.router_client
        if client is None:
            self._router_busy = False
            return

        def worker() -> None:
            res, err = None, None
            try:
                if lock:
                    with client.job_lock:
                        res = work(client)
                else:
                    res = work(client)
            except Exception as exc:  # noqa: BLE001
                err = exc
            if self._running:
                self.after(0, lambda: self._modem_job_over(client, res, err, done))

        threading.Thread(target=worker, daemon=True).start()

    def _modem_job_over(self, client: FiberHomeClient, res: Any, err: Optional[Exception], done: Callable[[Any, Optional[Exception]], None]) -> None:
        if self.router_client is not client:
            return  # that login is over; nothing on the screen belongs to it any more
        self._router_busy = False
        if isinstance(err, SessionLostError):
            self._end_and_logout("The modem ended your session (it logs out idle sessions). Log in again to continue.", "#F59E0B")
            return
        done(res, err)
        if self.router_client is client and not self._router_busy:
            self.tools.on_idle()

    @staticmethod
    def _normalize_url(raw: str) -> str:
        url = raw.strip() or DEFAULT_ROUTER_URL
        return url if url.lower().startswith(("http://", "https://")) else "http://" + url

    def _remember_changed(self) -> None:
        """Ticked: saved after the next login that works (now, when logged in). Unticked: forgotten at once."""
        if not self.chk_r_remember.get():
            if not saved_login.forget():
                self.lbl_r_status.configure(text="The saved password could not be deleted. Try again.", text_color="#EF4444")
        elif self.router_client is not None and self._login_used is not None:
            self._save_login(*self._login_used)

    def _save_login(self, url: str, user: str, password: str) -> None:
        if not saved_login.save(url, user, password):
            self.chk_r_remember.deselect()
            self.lbl_r_status.configure(text="Windows could not save the password, so it is not remembered.", text_color="#F59E0B")

    def modem_password_changed(self, new: str) -> None:
        """The saved password follows a change made in this app."""
        if self._login_used is None or not self.chk_r_remember.get():
            return
        self._login_used = (*self._login_used[:2], new)
        self.entry_r_pass.delete(0, "end")
        self.entry_r_pass.insert(0, new)
        self._save_login(*self._login_used)

    def _router_connect(self) -> None:
        if str(self.btn_r_connect.cget("state")) == "disabled":
            return  # logged in already, or a login / logout is running: the modem allows one login at a time
        url = self._normalize_url(self.entry_r_url.get())
        user = self.entry_r_user.get().strip() or "admin"
        pw = self.entry_r_pass.get()
        try:
            host = urlparse(url).hostname
        except ValueError:
            host = None
        if not host:
            self.lbl_r_status.configure(text="This is not a valid address. The modem is at http://192.168.100.1", text_color="#F59E0B")
            return
        if host == "192.168.1.1":
            self.lbl_r_status.configure(
                text="192.168.1.1 is the main router: it cannot block or limit devices from here. Use the modem at http://192.168.100.1",
                text_color="#F59E0B",
            )
            return
        if not pw:
            self.lbl_r_status.configure(text="Please enter your router password first.", text_color="#F59E0B")
            return

        self._login_used = (url, user, pw)
        self.btn_r_connect.configure(state="disabled", text="Logging in...")
        self.lbl_r_status.configure(text=f"Connecting to {url} ...", text_color="#38BDF8")

        def worker() -> None:
            client = FiberHomeClient(url)
            client.limits_before_block = load_limits_before_block()
            ok, msg = client.login(user, pw)
            devs: list[RouterDevice] = []
            problem = ""
            if ok:
                try:
                    devs = client.get_devices()
                except Exception as exc:
                    problem = f"Logged in, but failed to load devices: {exc}"
            if self._running:
                self.after(0, lambda: self._on_router_connected(client, ok, problem or msg, devs, bool(problem)))
            elif ok:
                client.logout()  # the app was closed while it logged in

        threading.Thread(target=worker, daemon=True).start()

    def _on_router_connected(
        self, client: FiberHomeClient, ok: bool, msg: str, devs: list[RouterDevice], problem: bool = False
    ) -> None:
        if not ok:
            self.btn_r_connect.configure(state="normal", text="🔐  Login & Load")
            self.lbl_r_status.configure(text=msg, text_color="#EF4444")
            return
        self.router_client = client
        self.router_devices = devs
        self._router_busy = False
        self._hidden_since = time.monotonic() if self._is_hidden() else None
        self.btn_r_connect.configure(state="disabled", text="✔  Logged in")
        self.btn_r_refresh.configure(state="normal")
        self.btn_r_logout.configure(state="normal")
        self.tools.reset()
        self.router_section = "Devices"
        for n, b in self.section_buttons.items():
            b.configure(fg_color="#2563EB" if n == "Devices" else "#334155")
        self.section_bar.grid()
        self.lbl_r_status.configure(
            text=msg if problem else f"Connected as {client.username} — {len(devs)} device(s) loaded from router.",
            text_color="#F59E0B" if problem else "#22C55E",
        )
        if self.chk_r_remember.get() and self._login_used is not None:
            self._save_login(*self._login_used)
        self._render_router_devices()

    def _router_logout(self) -> None:
        if self.router_client is not None:
            self._end_and_logout("Logged out from router. The router session is now free.", "#22C55E")

    def _end_and_logout(self, msg: str, color: str) -> None:
        """Leaves the login at once on the screen; the modem gets the logout after the action that may still run."""
        client = self.router_client
        if client is None:
            return
        self._router_session_ended("Logging out from router...", "#F59E0B")
        self.btn_r_connect.configure(state="disabled", text="Logging out...")

        def worker() -> None:
            with client.job_lock:
                ok = client.logout()
            if self._running:
                self.after(0, lambda: over(ok))

        def over(ok: bool) -> None:
            self.btn_r_connect.configure(state="normal", text="🔐  Login & Load")
            if ok:
                self.lbl_r_status.configure(text=msg, text_color=color)
            else:
                self.lbl_r_status.configure(
                    text="Logged out here, but the modem could not be reached. It frees the login by itself after a few minutes.",
                    text_color="#F59E0B",
                )

        threading.Thread(target=worker, daemon=True).start()

    def _router_start_action(self) -> bool:
        """Claim the modem for one action. The modem handles one request at a time, and a second click
        would act on a stale card (e.g. Block twice)."""
        if self._router_busy:
            self.lbl_r_status.configure(
                text="Please wait, the previous action is still running on the modem.", text_color="#F59E0B"
            )
            return False
        self._router_busy = True
        return True

    def _router_refresh(self) -> None:
        if not self.router_client:
            return
        if self.router_section != "Devices":
            self.tools.refresh(self.router_section)
            return
        if not self._router_start_action():
            return
        self.lbl_r_status.configure(text="Refreshing device list from router...", text_color="#38BDF8")
        self._modem_job(lambda c: c.get_devices(), self._apply_router_refresh)

    def _apply_router_refresh(self, devs: Optional[list[RouterDevice]], err: Optional[Exception]) -> None:
        if err is not None or devs is None:
            self.lbl_r_status.configure(text=f"Refresh failed: {err}", text_color="#EF4444")
            return
        self.router_devices = devs
        self.lbl_r_status.configure(
            text=f"Loaded {len(devs)} device(s) from router.", text_color="#22C55E"
        )
        self._render_router_devices()

    @staticmethod
    def _fmt_kbps(kbps: int) -> str:
        return f"{kbps / 1024:g} Mbps" if kbps >= 1024 else f"{kbps} Kbps"

    def _remember_devices(self) -> None:
        """Remember every MAC a named device was seen with (a phone has one MAC per Wi-Fi name)."""
        names_changed = False
        for dev in self.router_devices:
            mac = dev.mac.upper()
            if dev.conn_type == "Offline":  # a blocked device that is away comes without a name: show its last one
                dev.name = self.router_names.get(mac, dev.name)
            elif device_macs.name_key(dev.name) and self.router_names.get(mac) != dev.name:
                self.router_names[mac] = dev.name
                names_changed = True
        if device_macs.remember(self.known_macs, self.router_devices):
            save_known_macs(self.known_macs)
        if names_changed:
            save_router_names(self.router_names)
            if self.devices:
                self._render_devices()  # show the real names in the Connected Devices tab

    def _ask_macs(self, dev: RouterDevice, action: str) -> Optional[list[str]]:
        """The MACs to act on. Asks first when the device may have others: a name alone does not prove it. None = cancelled."""
        own = dev.mac.upper()
        more = device_macs.extras(dev, self.router_devices, self.known_macs, self._is_this_pc(dev))
        if not more:
            return [own]
        from tkinter import messagebox

        answer = messagebox.askyesnocancel(
            f"{action}: other addresses too?",
            f"A device named '{dev.name}' was seen earlier with other MAC addresses:\n\n" + "\n".join(more)
            + "\n\nThey can be the same phone on the other Wi-Fi band, or a different device with the same name.\n\n"
            f"Yes = {action} all of them\nNo = only {own}",
        )
        if answer is None:
            return None
        return [own] + more if answer else [own]

    def _render_router_devices(self) -> None:
        self._remember_devices()
        if self.router_section != "Devices":
            return  # another section (Wi-Fi, Parental, ...) is open: the list is drawn when Devices is picked again
        try:
            scroll_pos = self.router_scroll._parent_canvas.yview()[0]  # keep the user's place in the list
        except Exception:
            scroll_pos = 0.0
        for child in self.router_scroll.winfo_children():
            child.destroy()

        if not self.router_devices:
            ctk.CTkLabel(
                self.router_scroll,
                text="No devices returned by router.",
                text_color="#94A3B8",
            ).pack(pady=24)
            return

        for idx, dev in enumerate(self.router_devices):
            card = ctk.CTkFrame(self.router_scroll, fg_color="#1E293B", corner_radius=10)
            card.grid(row=idx, column=0, sticky="ew", padx=8, pady=6)
            card.grid_columnconfigure(0, weight=1)

            # the lists alone do not stop 2.4 GHz clients: without the throttle the block is not complete
            throttled = dev.max_ds_kbps == dev.max_us_kbps == FiberHomeClient.BLOCK_KBPS
            status_tag = ("BLOCKED" if throttled else "PARTLY BLOCKED") if dev.is_blocked else "ACTIVE"
            limit_str = (
                "Unlimited"
                if (dev.max_ds_kbps == 0 and dev.max_us_kbps == 0)
                else f"Limit: ↓ {self._fmt_kbps(dev.max_ds_kbps)} / ↑ {self._fmt_kbps(dev.max_us_kbps)}"
            )

            ctk.CTkLabel(
                card,
                text=f"{dev.name}   [{status_tag}]",
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color=("#F87171" if throttled else "#F59E0B") if dev.is_blocked else "#F8FAFC",
                anchor="w",
            ).grid(row=0, column=0, sticky="w", padx=14, pady=(10, 0))

            conn_badge = f"   |   {dev.conn_type}" if dev.conn_type else ""
            ctk.CTkLabel(
                card,
                text=f"MAC: {dev.mac}   |   IP: {dev.ip}{conn_badge}" + ("" if dev.is_blocked else f"   |   {limit_str}"),
                font=ctk.CTkFont(size=12),
                text_color="#38BDF8",
                anchor="w",
            ).grid(row=1, column=0, sticky="w", padx=14, pady=(2, 10))

            btns = ctk.CTkFrame(card, fg_color="transparent")
            btns.grid(row=0, column=1, rowspan=2, padx=12, pady=8, sticky="e")

            if not dev.is_blocked:  # a new speed would undo the throttle part of the block
                FocusButton(
                    btns,
                    text="⚡ Speed Limit",
                    width=110,
                    height=30,
                    fg_color="#2563EB",
                    command=lambda d=dev: self._router_limit_dialog(d),
                ).pack(side="left", padx=4)

            if not dev.is_blocked and (dev.max_ds_kbps or dev.max_us_kbps):
                FocusButton(
                    btns,
                    text="↺ Reset Speed",
                    width=110,
                    height=30,
                    fg_color="#7C3AED",
                    command=lambda d=dev: self._router_reset_speed(d),
                ).pack(side="left", padx=4)

            FocusButton(
                btns,
                text="✅ Unblock" if dev.is_blocked else "🚫 Block",
                width=95,
                height=30,
                fg_color="#15803D" if dev.is_blocked else "#B91C1C",
                command=lambda d=dev: self._router_toggle_block(d),
            ).pack(side="left", padx=4)

        if scroll_pos > 0:
            try:
                self.router_scroll.update_idletasks()
                self.router_scroll._parent_canvas.yview_moveto(scroll_pos)
            except Exception:
                pass

    def _router_toggle_block(self, dev: RouterDevice) -> None:
        if not self.router_client:
            return
        action = "Unblocking" if dev.is_blocked else "Blocking"
        if self._router_busy:
            self._router_start_action()  # only shows the "please wait" message
            return
        if not dev.is_blocked and self._is_this_pc(dev):
            from tkinter import messagebox

            if not messagebox.askyesno(
                "Block this PC?",
                f"'{dev.name}' ({dev.ip}) looks like THIS computer.\n\n"
                "Blocking it will cut your own internet, and you could not unblock it from here.\n\nBlock anyway?",
            ):
                return
        elif not dev.is_blocked:
            warning = self._path_warning(dev)
            if warning:
                from tkinter import messagebox

                if not messagebox.askyesno("Is this your router?", warning):
                    return
        macs = self._ask_macs(dev, "Unblock" if dev.is_blocked else "Block")
        if macs is None or not self._router_start_action():
            return
        self.lbl_r_status.configure(text=f"{action} {dev.name} ({dev.mac})...", text_color="#F59E0B")

        self._router_action(action, lambda c: self._apply_to_macs(c.unblock_mac if dev.is_blocked else c.block_mac, macs, dev.name))

    def _path_warning(self, dev: RouterDevice) -> str:
        """A warning when this PC may reach the modem through the device that is about to be blocked."""
        gateway = self.net_info.gateway_ip if self.net_info else ""
        gateway_mac = next((d.mac.upper() for d in self.devices if d.role == "Router"), "")
        if (gateway and dev.ip == gateway) or (gateway_mac and dev.mac.upper() == gateway_mac):
            return f"'{dev.name}' ({dev.ip}) is the router this PC uses.\n\nBlocking it cuts your own internet, and you could not unblock it from here.\n\nBlock anyway?"
        if not any(self._is_this_pc(d) for d in self.router_devices):
            return (
                f"This PC is not in the modem's list, so it goes online through another device, for example your own router.\n\n"
                f"If '{dev.name}' ({dev.ip}) is that device, blocking it cuts your own internet and you could not unblock it from here.\n\nBlock it?"
            )
        return ""

    @staticmethod
    def _is_this_pc(dev: RouterDevice) -> bool:
        """True if the device entry is the computer running this app (matched by IP)."""
        try:
            import socket

            host_ips = {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
        except Exception:
            return False
        return dev.ip in host_ips

    def _router_limit_dialog(self, dev: RouterDevice) -> None:
        if not self.router_client:
            return
        if self._router_busy:
            self._router_start_action()  # only shows the "please wait" message
            return
        dialog = ctk.CTkInputDialog(
            text=(
                f"Set the speed limit (in Mbps, applied to download AND upload) for {dev.name} ({dev.mac}):\n"
                f"Examples: 2 = 2 Mbps, 5 = 5 Mbps, 0 = Unlimited"
            ),
            title="Set Speed Limit",
        )
        val = dialog.get_input()
        if val is None or not val.strip():
            return
        try:
            mbps = float(val.strip())
            if not math.isfinite(mbps) or mbps < 0:
                raise ValueError(val)
            dl_kbps = max(1, int(mbps * 1024)) if mbps > 0 else 0
            ul_kbps = dl_kbps
        except (ValueError, OverflowError):
            self.lbl_r_status.configure(
                text="Invalid number. Enter a positive number such as 2 or 5, or 0 for unlimited.",
                text_color="#EF4444",
            )
            return

        macs = self._ask_macs(dev, "Limit")
        if macs is None or not self._router_start_action():
            return
        self.lbl_r_status.configure(
            text=(
                f"Removing the speed limit of {dev.name}..."
                if dl_kbps == 0
                else f"Applying {mbps:g} Mbps (download and upload) to {dev.name}..."
            ),
            text_color="#F59E0B",
        )

        self._router_action(
            "Speed limit", lambda c: self._apply_to_macs(lambda m: c.set_speed_limit_mac(m, dl_kbps, ul_kbps), macs, dev.name)
        )

    @staticmethod
    def _apply_to_macs(fn, macs: list[str], name: str) -> tuple[bool, str]:
        """Run fn(mac) for the device's own MAC first, then its other-band MACs. Success = the first one worked."""
        first_ok, first_msg = fn(macs[0])
        if len(macs) == 1:
            return first_ok, first_msg
        extra_ok = 0
        for m in macs[1:]:
            try:
                ok, extra_msg = fn(m)
                ok = ok and not extra_msg.startswith("Only partly")
            except SessionLostError:
                raise
            except Exception:
                ok = False
            extra_ok += 1 if ok else 0
        suffix = f"  (+{extra_ok}/{len(macs) - 1} other MAC(s) of {name})"
        if first_ok and extra_ok < len(macs) - 1 and not first_msg.startswith("Only partly"):
            first_msg = f"Only partly done: {first_msg}"
        return first_ok, first_msg + suffix

    def _router_reset_speed(self, dev: RouterDevice) -> None:
        """Remove the speed limit of one device (back to unlimited)."""
        if not self.router_client:
            return
        macs = self._ask_macs(dev, "Reset")
        if macs is None or not self._router_start_action():
            return
        self.lbl_r_status.configure(text=f"Resetting speed limit of {dev.name}...", text_color="#F59E0B")

        self._router_action("Reset", lambda c: self._apply_to_macs(lambda m: c.set_speed_limit_mac(m, 0, 0), macs, dev.name))

    def _router_action(self, label: str, work: Callable[[FiberHomeClient], tuple[bool, str]]) -> None:
        """Runs a Block / Limit / Reset that has claimed the modem, then loads the new list."""

        def job(c: FiberHomeClient) -> tuple[bool, str]:
            try:
                return work(c)
            finally:
                limits = dict(c.limits_before_block)
                if self._running:
                    self.after(0, lambda: save_limits_before_block(limits))

        def done(res: Optional[tuple[bool, str]], err: Optional[Exception]) -> None:
            ok, msg = res if res is not None else (False, f"{label} failed: {type(err).__name__}: {err}")
            self._after_router_action(ok, msg)

        self._modem_job(job, done)

    def _after_router_action(self, ok: bool, msg: str) -> None:
        if not ok:
            self.lbl_r_status.configure(text=msg, text_color="#EF4444")
            return
        color = "#F59E0B" if msg.startswith("Only partly") else "#22C55E"
        self.lbl_r_status.configure(text=f"{msg}  Updating the list...", text_color=color)
        self._router_busy = True

        def done(devs: Optional[list[RouterDevice]], err: Optional[Exception]) -> None:
            if err is not None or devs is None:
                # the action worked, but the cards still show the old state: say so instead of looking finished
                self.lbl_r_status.configure(
                    text=f"{msg}  The list could not be refreshed ({type(err).__name__}: {err}). Press Refresh to see the new state.",
                    text_color="#F59E0B",
                )
                return
            self.router_devices = devs
            self.lbl_r_status.configure(text=msg, text_color=color)
            self._render_router_devices()

        self._modem_job(lambda c: c.get_devices(), done)

    @staticmethod
    def _resource_path(filename: str) -> str:
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(base, filename)

    @classmethod
    def _create_tray_image(cls) -> Image.Image:
        for fname in ("tray_icon.png", "logo.png"):
            icon_path = cls._resource_path(fname)
            if os.path.exists(icon_path):
                try:
                    im = Image.open(icon_path).convert("RGBA")
                    side = max(im.size)
                    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
                    sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2), im)
                    return sq.resize((64, 64), Image.LANCZOS)
                except Exception:
                    pass
        img = Image.new("RGBA", (64, 64), (15, 23, 42, 255))
        draw = ImageDraw.Draw(img)
        draw.ellipse((6, 6, 58, 58), fill=(37, 99, 235, 255))
        return img

    def _start_tray_icon(self) -> None:
        menu = pystray.Menu(
            pystray.MenuItem("Open Husnexa Net Control", self._restore_from_tray, default=True),
            pystray.MenuItem("Quit", self._quit_from_tray),
        )
        self.tray_icon = pystray.Icon(
            "HusnexaNetControl",
            self._create_tray_image(),
            "Husnexa Net Control — Crafted by M.Husnan",
            menu,
        )
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def _minimize_to_tray(self) -> None:
        self._hidden_since = time.monotonic()
        self.withdraw()

    def _restore_from_tray(self, _icon=None, _item=None) -> None:
        if self._running:
            self.after(0, self._do_restore)

    def _do_restore(self) -> None:
        self._hidden_since = None
        self.deiconify()
        self.lift()
        self.focus_force()
        if self.auto_scan_var.get():  # it was paused in the tray
            self._start_scan()

    def _quit_from_tray(self, _icon=None, _item=None) -> None:
        if self._running:
            self.after(0, self._on_close)

    @staticmethod
    def _startup_cmd() -> str:
        if getattr(sys, "frozen", False):
            return f'"{sys.executable}"'
        pyw = sys.executable.replace("python.exe", "pythonw.exe")
        return f'"{pyw}" "{os.path.abspath(__file__)}"'

    @staticmethod
    def _is_startup_enabled() -> bool:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_READ,
            ) as key:
                winreg.QueryValueEx(key, "HusnexaNetControl")
                return True
        except Exception:
            return False

    def _toggle_startup(self) -> None:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                if self.startup_var.get():
                    winreg.SetValueEx(key, "HusnexaNetControl", 0, winreg.REG_SZ, self._startup_cmd())
                else:
                    try:
                        winreg.DeleteValue(key, "HusnexaNetControl")
                    except FileNotFoundError:
                        pass
        except Exception:
            pass

    # ------------------------------------------------------------------
    # In-app update (GitHub Releases)
    # ------------------------------------------------------------------
    def _set_update_button(self, text: str, color: str = "#334155") -> None:
        self.btn_update.configure(text=text, fg_color=color)

    def _reset_update_button(self) -> None:
        if self._update_info is None:
            self._set_update_button(f"🔄  Check for updates  (v{updater.APP_VERSION})")
        else:
            self._set_update_button(f"⬆  Update to v{self._update_info.version}", "#15803D")
            self._show_update_bar()

    def _update_clicked(self) -> None:
        if self._update_busy:
            return
        if self._update_info is not None:
            self._start_update()
        else:
            self._check_update(silent=False)

    def _build_update_bar(self) -> None:
        """The bar over every tab that says a new version is out. Not shown until there is one."""
        self._update_later = ""  # the version the user pressed Later for
        bar = self.update_bar = ctk.CTkFrame(self, corner_radius=0, fg_color="#15803D")
        bar.grid_columnconfigure(0, weight=1)
        self.lbl_update_bar = ctk.CTkLabel(bar, text="", font=ctk.CTkFont(size=15, weight="bold"), text_color="#FFFFFF", anchor="w")
        self.lbl_update_bar.grid(row=0, column=0, sticky="w", padx=(20, 8), pady=10)
        self.btn_bar_update = FocusButton(
            bar, text="Update now", width=120, fg_color="#FFFFFF", hover_color="#DCFCE7", text_color="#14532D",
            font=ctk.CTkFont(size=13, weight="bold"), command=self._start_update,
        )
        self.btn_bar_update.grid(row=0, column=1, padx=6, pady=10)
        self.btn_bar_later = FocusButton(
            bar, text="Later", width=70, fg_color="#166534", hover_color="#14532D", text_color="#FFFFFF", command=self._hide_update_bar,
        )
        self.btn_bar_later.grid(row=0, column=2, padx=(0, 20), pady=10)

    def _show_update_bar(self, text: str = "") -> None:
        """text: what the running download says. Without it: the offer, unless the user pressed Later for this version."""
        info = self._update_info
        if info is None:
            return
        if not text and info.version == self._update_later:
            self.update_bar.grid_forget()  # also takes away a "please wait" or a failed download
            return
        self.lbl_update_bar.configure(text=text or f"New update available: version {info.version}  (you have {updater.APP_VERSION})")
        for btn in (self.btn_bar_update, self.btn_bar_later):
            btn.grid_remove() if text else btn.grid()
        self.update_bar.grid(row=0, column=1, sticky="ew")

    def _hide_update_bar(self) -> None:
        if self._update_info is not None:
            self._update_later = self._update_info.version
        self.update_bar.grid_forget()

    def _update_tick(self) -> None:
        """Quiet check shortly after the start and every 6 hours: the app can stay in the tray for weeks."""
        self.after(6 * 3600 * 1000, self._update_tick)
        if self._update_info is None:
            self._check_update(silent=True)

    def _tell_update(self, version: str) -> None:
        """A Windows message, once per version: the update bar cannot be seen while the window is hidden."""
        if version == self._update_told or self.tray_icon is None:
            return
        self._update_told = version
        try:
            self.tray_icon.notify(f"Version {version} is ready. Open the app and press Update now.", "Husnexa Net Control: update available")
        except Exception:
            pass

    def _check_update(self, silent: bool) -> None:
        if self._update_busy or not self._running:
            return
        self._update_busy = True
        if not silent:
            self._set_update_button("Checking for updates...")

        def worker() -> None:
            info, err = None, ""
            try:
                info = updater.check_for_update()
            except Exception as exc:  # offline, GitHub down, rate limited...
                err = f"{type(exc).__name__}"
            if self._running:
                self.after(0, lambda: self._on_update_checked(info, err, silent))

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_checked(self, info: Optional[updater.UpdateInfo], err: str, silent: bool) -> None:
        self._update_busy = False
        if info is not None:
            self._update_info = info
            self._reset_update_button()
            if silent:
                self._tell_update(info.version)
            return
        if silent:
            self._reset_update_button()
            if err:  # no internet right now: do not wait 6 hours
                self.after(10 * 60 * 1000, lambda: self._update_info is None and self._check_update(silent=True))
            return
        self._set_update_button(
            "Could not check (no internet?)" if err else f"You have the latest version (v{updater.APP_VERSION})"
        )
        self.after(4000, self._reset_update_button)

    def _start_update(self) -> None:
        info = self._update_info
        if info is None:
            return
        if self._update_busy:
            return
        if self._router_busy:
            self._set_update_button("Wait: router action running")
            self._show_update_bar("Please wait: an action is still running on the modem.")
            self.after(3000, self._reset_update_button)
            return
        from tkinter import messagebox

        notes = info.notes[:700] + ("..." if len(info.notes) > 700 else "")
        if not updater.can_self_update():
            if messagebox.askyesno(
                "Update available",
                f"Version {info.version} is available (you have {updater.APP_VERSION}).\n\n"
                "This copy cannot replace itself (it is not the packaged .exe, or its folder is read-only).\n\n"
                "Open the download page?",
            ):
                import webbrowser

                webbrowser.open(updater.RELEASES_PAGE)
            return
        if not messagebox.askyesno(
            "Update available",
            f"Version {info.version} is available (you have {updater.APP_VERSION}).\n\n"
            f"{notes}\n\nDownload and install it now? The app will restart.".replace("\n\n\n\n", "\n\n"),
        ):
            return

        self._update_busy = True
        dest = os.path.join(os.path.dirname(sys.executable), "HusnexaNetControl.update.exe")
        last = {"pct": -1}

        def progress(done: int, total: int) -> None:
            pct = int(done * 100 / total) if total else 0
            if pct != last["pct"] and self._running:
                last["pct"] = pct
                self.after(0, lambda: self._show_download(pct))

        def worker() -> None:
            try:
                path = updater.download_update(info, dest, progress)
                err = ""
            except Exception as exc:
                path, err = "", f"{type(exc).__name__}: {exc}"
            if self._running:
                self.after(0, lambda: self._finish_update(path, err))

        self._show_download(0)
        threading.Thread(target=worker, daemon=True).start()

    def _show_download(self, pct: int) -> None:
        if self._update_busy:
            self._set_update_button(f"Downloading update... {pct}%", "#2563EB")
            self._show_update_bar(f"Downloading update... {pct}%  The app restarts by itself.")

    def _finish_update(self, path: str, err: str) -> None:
        self._update_busy = False
        if err:
            from tkinter import messagebox

            self._reset_update_button()
            messagebox.showerror("Update failed", f"The update was not installed.\n\n{err}\n\nThe current version is unchanged.")
            return
        self._set_update_button("Restarting...", "#15803D")
        self.update_idletasks()
        updater.install_and_restart(path)
        self._on_close()

    def _on_close(self) -> None:
        self._running = False
        client, self.router_client = self.router_client, None  # also stops a speed test or a read-back loop
        self.withdraw()
        if client is not None:

            def free_login() -> None:
                with client.job_lock:
                    client.logout()

            t = threading.Thread(target=free_login, daemon=True)
            t.start()
            t.join(timeout=8.0)  # free the router's single login session, behind an action that is still running
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.destroy()


def claim_single_instance() -> Optional[int]:
    """The event other copies use to call this one to the front, or None when a copy is already running (it is called)."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = k32.CreateEventW.restype = ctypes.c_void_p
    event = k32.CreateEventW(None, False, False, "Local\\HusnexaNetControl.Show")
    k32.CreateMutexW(None, False, "Local\\HusnexaNetControl.Running")  # kept until the process ends
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
        k32.SetEvent(ctypes.c_void_p(event))
        return None
    return event


def main() -> None:
    event = claim_single_instance()
    if event is None:
        return
    app = StormFiberApp()

    def wait_for_calls() -> None:
        while app._running:
            if ctypes.windll.kernel32.WaitForSingleObject(ctypes.c_void_p(event), 1000) == 0 and app._running:
                app._restore_from_tray()

    threading.Thread(target=wait_for_calls, daemon=True).start()
    if updater.UPDATE_FAILED_ARG in sys.argv:
        from tkinter import messagebox

        app.after(1500, lambda: messagebox.showerror(
            "Update failed", "The new version could not replace the old one (the file was in use or protected).\n\n"
            "The current version is unchanged. You can try again, or download the new exe from the release page."))
    app.mainloop()


if __name__ == "__main__":
    main()
