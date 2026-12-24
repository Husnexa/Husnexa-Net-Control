"""The extra Router Control sections of the desktop app: Wi-Fi, Speed test, Parental control and Modem.

They need the FiberHome modem (192.168.100.1). The devices list (Block / Speed Limit) stays in app.py.
Colours are the app's base "Dark" palette; the theme code in app.py maps them for the other themes.
"""

from __future__ import annotations

import re
import time
import tkinter as tk
import urllib.error
from tkinter import messagebox
from typing import Any, Callable, Optional

import customtkinter as ctk

from router_client import SessionLostError
from modem_tools import DAY_NAMES, NO_ANSWER, Parental, WifiNetwork

SECTIONS = ("Devices", "Wi-Fi", "Speed test", "Parental", "Modem")
CARD = "#1E293B"
MUTED = "#94A3B8"
ACCENT = "#38BDF8"
OK = "#22C55E"
WARN = "#F59E0B"
BAD = "#EF4444"
CLOCK = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


# ---------------------------------------------------------------- small modal dialogs


def _modal(app: Any, title: str, width: int = 440) -> ctk.CTkToplevel:
    win = ctk.CTkToplevel(app)
    win.title(title)
    win.resizable(False, False)
    win.transient(app)
    win.geometry(f"{width}x10+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 120}")

    def set_icon() -> None:  # customtkinter puts its own icon on a new window ~200 ms after it opens
        try:
            win.iconbitmap(app._resource_path("app.ico"))
        except Exception:
            pass

    win.after(300, set_icon)
    win.after(120, lambda: (win.winfo_exists() and (win.lift(), win.focus_force(), win.grab_set())))
    return win


def ask_fields(
    app: Any, title: str, message: str, fields: list[tuple[str, bool, str]], ok_text: str,
    validate: Optional[Callable[[list[str]], Optional[str]]] = None,
) -> Optional[list[str]]:
    """fields = [(label, secret, initial)]. Returns the typed values, or None when cancelled."""
    win = _modal(app, title)
    result: list[Optional[list[str]]] = [None]
    ctk.CTkLabel(win, text=message, justify="left", anchor="w", wraplength=390, text_color=MUTED).pack(padx=22, pady=(18, 8), anchor="w")
    entries: list[ctk.CTkEntry] = []
    for label, secret, initial in fields:
        ctk.CTkLabel(win, text=label, anchor="w").pack(padx=22, pady=(6, 0), anchor="w")
        e = ctk.CTkEntry(win, width=396, show="*" if secret else "")
        e.pack(padx=22, pady=(2, 0))
        if initial:
            e.insert(0, initial)
        entries.append(e)
    secret_entries = [e for e, f in zip(entries, fields) if f[1]]
    if secret_entries:
        show_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            win, text="Show what I type", variable=show_var,
            command=lambda: [e.configure(show="" if show_var.get() else "*") for e in secret_entries],
        ).pack(padx=22, pady=(10, 0), anchor="w")
    err = ctk.CTkLabel(win, text="", text_color=BAD, wraplength=390, justify="left", anchor="w")
    err.pack(padx=22, pady=(8, 0), anchor="w")

    def submit(_e: Any = None) -> None:
        values = [e.get() for e in entries]
        problem = validate(values) if validate else None
        if problem:
            err.configure(text=problem)
            return
        result[0] = values
        win.destroy()

    row = ctk.CTkFrame(win, fg_color="transparent")
    row.pack(padx=22, pady=16, anchor="e")
    ctk.CTkButton(row, text="Cancel", width=90, fg_color="#334155", command=win.destroy).pack(side="left", padx=6)
    ctk.CTkButton(row, text=ok_text, width=130, command=submit).pack(side="left")
    win.bind("<Return>", submit)
    win.bind("<Escape>", lambda _e: win.destroy())
    win.after(150, lambda: entries[0].focus_set() if win.winfo_exists() else None)
    win.update_idletasks()
    win.geometry(f"440x{win.winfo_reqheight()}")
    app.wait_window(win)
    return result[0]


def ask_time(app: Any, schedule: str) -> Optional[tuple[str, str, set[int]]]:
    win = _modal(app, f"Internet time for {schedule}")
    result: list[Optional[tuple[str, str, set[int]]]] = [None]
    ctk.CTkLabel(win, text="Devices in this schedule get internet between these times (24-hour clock).",
                 wraplength=390, justify="left", anchor="w", text_color=MUTED).pack(padx=22, pady=(18, 8), anchor="w")
    row = ctk.CTkFrame(win, fg_color="transparent")
    row.pack(padx=22, anchor="w")
    ctk.CTkLabel(row, text="From").pack(side="left")
    e_from = ctk.CTkEntry(row, width=80)
    e_from.insert(0, "08:00")
    e_from.pack(side="left", padx=(6, 18))
    ctk.CTkLabel(row, text="To").pack(side="left")
    e_to = ctk.CTkEntry(row, width=80)
    e_to.insert(0, "20:00")
    e_to.pack(side="left", padx=6)
    days_row = ctk.CTkFrame(win, fg_color="transparent")
    days_row.pack(padx=22, pady=(12, 0), anchor="w")
    day_vars = [tk.BooleanVar(value=True) for _ in DAY_NAMES]
    for name, var in zip(DAY_NAMES, day_vars):
        ctk.CTkCheckBox(days_row, text=name, variable=var, width=52, checkbox_width=18, checkbox_height=18).pack(side="left", padx=2)
    err = ctk.CTkLabel(win, text="", text_color=BAD, wraplength=390, justify="left", anchor="w")
    err.pack(padx=22, pady=(8, 0), anchor="w")

    def submit(_e: Any = None) -> None:
        a, b = e_from.get().strip(), e_to.get().strip()
        days = {i for i, v in enumerate(day_vars) if v.get()}
        if not CLOCK.fullmatch(a) or not CLOCK.fullmatch(b):
            err.configure(text="Write the times as 24-hour HH:MM, for example 08:00.")
        elif a >= b:
            err.configure(text="The end must be after the start. For a time across midnight add two entries.")
        elif not days:
            err.configure(text="Pick at least one day.")
        else:
            result[0] = (a, b, days)
            win.destroy()

    btns = ctk.CTkFrame(win, fg_color="transparent")
    btns.pack(padx=22, pady=16, anchor="e")
    ctk.CTkButton(btns, text="Cancel", width=90, fg_color="#334155", command=win.destroy).pack(side="left", padx=6)
    ctk.CTkButton(btns, text="Add time", width=130, command=submit).pack(side="left")
    win.bind("<Return>", submit)
    win.bind("<Escape>", lambda _e: win.destroy())
    win.update_idletasks()
    win.geometry(f"{max(440, win.winfo_reqwidth())}x{win.winfo_reqheight()}")
    app.wait_window(win)
    return result[0]


def ask_device(app: Any, schedule: str, choices: list[tuple[str, str]]) -> Optional[tuple[str, str]]:
    """choices = [(name, mac)]. Returns the picked (name, mac)."""
    win = _modal(app, f"Add a device to {schedule}")
    result: list[Optional[tuple[str, str]]] = [None]

    def pick(item: tuple[str, str]) -> None:
        result[0] = item
        win.destroy()

    if not choices:
        ctk.CTkLabel(win, text="Every connected device is already in a schedule.", text_color=MUTED).pack(padx=22, pady=22)
    box: Any = win
    if len(choices) > 8:
        box = ctk.CTkScrollableFrame(win, width=396, height=300, fg_color="transparent")
        box.pack(padx=6, pady=(10, 0))
    for name, mac in choices:
        ctk.CTkButton(box, text=f"{name}    {mac}", anchor="w", fg_color="#334155", width=396,
                      command=lambda it=(name, mac): pick(it)).pack(padx=6 if box is not win else 22, pady=3)
    ctk.CTkButton(win, text="Cancel", width=90, fg_color="#7F1D1D", command=win.destroy).pack(padx=22, pady=14, anchor="e")
    win.bind("<Escape>", lambda _e: win.destroy())
    win.update_idletasks()
    win.geometry(f"440x{win.winfo_reqheight()}")
    app.wait_window(win)
    return result[0]


# ---------------------------------------------------------------- the sections


class ModemToolsUI:
    """Draws the Wi-Fi / Speed test / Parental / Modem sections into the Router Control scroll area."""

    def __init__(self, app: Any, button_class: type, make_accessible: Optional[Callable[[Any, Callable[[], Any]], None]] = None) -> None:
        self.app = app
        self.Button = button_class
        self._make_accessible = make_accessible
        self.wifi: list[WifiNetwork] = []
        self.wifi_loaded = False
        self.wifi_problem = ""  # why the Wi-Fi list is empty: "" = still reading, else the reason
        self.show_password: set[str] = set()
        self.parental: Optional[Parental] = None
        self.parental_problem = ""
        self.speed_text = "Not run yet."
        self.speed_down = "-"
        self.speed_up = "-"
        self.speed_widgets: dict[str, Any] = {}
        self.speed_running = False
        self._switches: dict[str, Any] = {}

    # ---- plumbing ----

    @property
    def client(self) -> Any:
        return self.app.router_client

    def reset(self) -> None:
        self.wifi, self.wifi_loaded, self.parental, self.wifi_problem = [], False, None, ""
        self.show_password.clear()
        self.parental_problem = ""
        self.speed_running = False
        self.speed_text, self.speed_down, self.speed_up = "Not run yet.", "-", "-"

    def status(self, text: str, color: str) -> None:
        self.app.lbl_r_status.configure(text=text, text_color=color)

    def clear(self) -> None:
        self.speed_widgets = {}
        for child in self.app.router_scroll.winfo_children():
            child.destroy()

    def card(self, row: int) -> ctk.CTkFrame:
        c = ctk.CTkFrame(self.app.router_scroll, fg_color=CARD, corner_radius=10)
        c.grid(row=row, column=0, sticky="ew", padx=8, pady=6)
        c.grid_columnconfigure(0, weight=1)
        return c

    def label(self, parent: Any, text: str, **kw: Any) -> ctk.CTkLabel:
        kw.setdefault("anchor", "w")
        kw.setdefault("justify", "left")
        return ctk.CTkLabel(parent, text=text, **kw)

    def switch(self, parent: Any, text: str, on: bool, command: Callable[[], None]) -> ctk.CTkSwitch:
        """A switch the keyboard can reach: Tab to it, Space or Enter flips it, a ring shows the focus."""
        sw = ctk.CTkSwitch(parent, text=text, onvalue=True, offvalue=False, command=command)
        (sw.select if on else sw.deselect)()
        if self._make_accessible:
            self._make_accessible(sw, sw.toggle)
        return sw

    def busy(self) -> bool:
        """True (with the "please wait" message) while the modem is busy: ask before opening a dialog, not after it."""
        if self.app._router_busy:
            self.app._router_start_action()
            return True
        return False

    def on_idle(self) -> None:
        """The modem is free again: load the open section if it could not be loaded while it was busy."""
        section = self.app.router_section
        if section == "Wi-Fi" and not self.wifi_loaded and not self.wifi_problem:
            self.load_wifi()
        elif section == "Parental" and self.parental is None and not self.parental_problem:
            self.load_parental()

    def run(self, busy: str, work: Callable[[Any], tuple[bool, str]], after: Callable[[bool, str], None]) -> None:
        """One action on the modem, off the UI thread. The modem answers one request at a time."""
        app = self.app
        if not self.client or not app._router_start_action():
            return
        self.status(busy, WARN)

        def done(res: Any, err: Optional[Exception]) -> None:
            ok, msg = res if res is not None else (False, f"{type(err).__name__}: {err}")
            after(ok, msg)

        app._modem_job(work, done)

    def read(self, work: Callable[[Any], Any], done: Callable[[Any, str], None]) -> None:
        """Loads something. The caller checked that the modem is free; it is claimed like any other action."""
        self.app._router_busy = True
        self.app._modem_job(work, lambda res, err: done(res, f"{type(err).__name__}: {err}" if err else ""))

    # ---- entry points ----

    def show(self, section: str) -> None:
        if section == "Wi-Fi":
            self.draw_wifi()
            if not self.wifi_loaded:
                self.load_wifi()
        elif section == "Speed test":
            self.draw_speed()
        elif section == "Parental":
            self.draw_parental()
            if self.parental is None:
                self.load_parental()
        elif section == "Modem":
            self.draw_modem()

    def refresh(self, section: str) -> None:
        if section == "Wi-Fi":
            self.load_wifi()
        elif section == "Parental":
            self.load_parental()

    # ================================================================ Wi-Fi

    def load_wifi(self) -> None:
        c = self.client
        if not c or self.app._router_busy:
            return
        self.status("Reading the Wi-Fi settings from the modem...", ACCENT)
        self.wifi_problem = ""

        def done(res: Any, err: str) -> None:
            if err:
                self.wifi_problem = f"Could not read the Wi-Fi settings: {err}"
                self.status(self.wifi_problem, BAD)
            else:
                self.wifi, self.wifi_loaded = res, True
                if not res:
                    self.wifi_problem = "The modem returned no Wi-Fi networks."
                self.status("Wi-Fi settings loaded from the modem." if res else self.wifi_problem, OK if res else WARN)
            if self.app.router_section == "Wi-Fi":
                self.draw_wifi()

        self.read(lambda cl: cl.get_wifi(), done)

    def draw_wifi(self) -> None:
        self.clear()
        if not self.wifi:
            c = self.card(0)
            if self.wifi_problem:
                self.label(c, self.wifi_problem, text_color=WARN, wraplength=700).grid(row=0, column=0, padx=16, pady=(16, 6))
                self.Button(c, text="Load again", width=110, fg_color="#334155", command=self.load_wifi).grid(row=1, column=0, sticky="w", padx=16, pady=(0, 14))
            else:
                self.label(c, "Reading the Wi-Fi names this modem broadcasts...", text_color=MUTED).grid(row=0, column=0, padx=16, pady=16)
            return
        for row, net in enumerate(self.wifi):
            c = self.card(row)
            self.label(c, f"{net.ssid}", font=ctk.CTkFont(size=16, weight="bold")).grid(row=0, column=0, sticky="w", padx=14, pady=(10, 0))
            self.label(c, f"{net.band}   |   Security: {net.security or '-'}", text_color=ACCENT, font=ctk.CTkFont(size=12)).grid(row=1, column=0, sticky="w", padx=14)
            shown = net.index in self.show_password
            pw = net.password if shown else ("•" * 10 if net.password else "(not readable)")
            self.label(c, f"Password: {pw}", font=ctk.CTkFont(size=13, family="Consolas")).grid(row=2, column=0, sticky="w", padx=14, pady=(2, 10))
            right = ctk.CTkFrame(c, fg_color="transparent")
            right.grid(row=0, column=1, rowspan=3, padx=12, pady=8, sticky="e")
            sw = self.switch(right, "Wi-Fi on" if net.radio_on else "Wi-Fi off", net.radio_on, lambda n=net: self._radio_toggled(n))
            sw.grid(row=0, column=0, columnspan=3, sticky="e", pady=(0, 6))
            self._switches[net.index] = sw
            self.Button(right, text="Hide" if shown else "Show", width=60, height=28, fg_color="#334155",
                        command=lambda n=net: self._toggle_password(n)).grid(row=1, column=0, padx=3)
            self.Button(right, text="Name", width=70, height=28, fg_color="#2563EB",
                        command=lambda n=net: self.change_name(n)).grid(row=1, column=1, padx=3)
            self.Button(right, text="Password", width=84, height=28, fg_color="#2563EB",
                        command=lambda n=net: self.change_password(n)).grid(row=1, column=2, padx=3)

    def _toggle_password(self, net: WifiNetwork) -> None:
        (self.show_password.discard if net.index in self.show_password else self.show_password.add)(net.index)
        self.draw_wifi()

    def _radio_toggled(self, net: WifiNetwork) -> None:
        want = bool(self._switches[net.index].get())
        if self.app._router_busy:
            self.draw_wifi()
            self.app._router_start_action()  # only shows the "please wait" message
            return
        if not want and not messagebox.askyesno(
            f"Switch off {net.band} Wi-Fi?",
            f"Every device on the {net.band} Wi-Fi loses its connection, this PC too if it is on it.\n"
            "You can switch it back on from the modem's own page or by cable.\n\nSwitch it off?",
        ):
            self.draw_wifi()
            return
        self.run(
            f"Switching the {net.band} Wi-Fi {'on' if want else 'off'}...",
            lambda c: self._radio_work(c, net, want),
            lambda ok, msg: self._wifi_done(ok, msg, warn="could not confirm" in msg),
        )

    @staticmethod
    def _send(send: Callable[[], tuple[bool, str]]) -> tuple[bool, str]:
        """Not sent = failed. No answer after sending is normal when the Wi-Fi restarts: the read-back decides."""
        try:
            return send()
        except urllib.error.URLError as exc:
            return False, f"Nothing was changed, the modem could not be reached: {exc.reason}"
        except NO_ANSWER:
            return True, "The change was sent."

    def _radio_work(self, c: Any, net: WifiNetwork, want: bool) -> tuple[bool, str]:
        ok, msg = self._send(lambda: c.set_wifi_radio(net.index, want))
        if not ok:
            return ok, msg
        now = None
        for _ in range(3):
            time.sleep(1.5)
            if self.client is not c:
                break
            now = c.wifi_now(net.index) or now
            if now is not None and now.radio_on == want:
                net.radio_on = want  # the switch shows it even if the next read of the list fails
                return True, f"{net.band} Wi-Fi switched {'on' if want else 'off'}."
        if now is not None:
            return False, "The modem did not change the Wi-Fi switch."
        return True, f"{net.band} Wi-Fi: the command was sent (could not confirm: the modem is not answering). Press Refresh to check."

    def _wifi_done(self, ok: bool, msg: str, warn: bool = False) -> None:
        self.status(msg, (WARN if warn else OK) if ok else BAD)
        self.read(lambda c: c.get_wifi(), self._wifi_reloaded)

    def _wifi_reloaded(self, res: Any, err: str) -> None:
        if res:
            self.wifi, self.wifi_loaded = res, True
        elif err:
            self.app.lbl_r_status.configure(text=self.app.lbl_r_status.cget("text") + "  The list could not be read again: press Refresh.", text_color=WARN)
        if self.app.router_section == "Wi-Fi":
            self.draw_wifi()

    def change_name(self, net: WifiNetwork) -> None:
        if self.app._router_busy:
            self.app._router_start_action()
            return

        def check(v: list[str]) -> Optional[str]:
            n = len(v[0].encode("utf-8"))
            if n < 1:
                return "Type a name."
            return "A Wi-Fi name can be at most 32 bytes." if n > 32 else None

        vals = ask_fields(self.app, f"{net.band} Wi-Fi name",
                          "Devices connected to this Wi-Fi are disconnected for a moment and must join the new name.",
                          [("New Wi-Fi name", False, net.ssid)], "Change name", check)
        if not vals or vals[0] == net.ssid:
            return
        new = vals[0]
        self.run(f"Changing the {net.band} Wi-Fi name...", lambda c: self._change_checked(c, net, "name", new), lambda ok, m: self._wifi_done(ok, m, warn="could not confirm" in m))

    def change_password(self, net: WifiNetwork) -> None:
        if self.app._router_busy:
            self.app._router_start_action()
            return

        def check(v: list[str]) -> Optional[str]:
            if len(v[0]) < 8 or len(v[0]) > 63:
                return "A Wi-Fi password must be 8 to 63 characters."
            if any(not 0x20 <= ord(ch) <= 0x7E for ch in v[0]):
                return "Use only English letters, digits and common symbols."
            return "The two passwords are not the same." if v[0] != v[1] else None

        vals = ask_fields(self.app, f"{net.band} Wi-Fi password",
                          "All devices on this Wi-Fi are disconnected and must join again with the new password.",
                          [("New Wi-Fi password", True, ""), ("Type it again", True, "")], "Change password", check)
        if not vals:
            return
        new = vals[0]
        self.run(f"Changing the {net.band} Wi-Fi password...", lambda c: self._change_checked(c, net, "password", new), lambda ok, m: self._wifi_done(ok, m, warn="could not confirm" in m))

    def _change_checked(self, c: Any, net: WifiNetwork, kind: str, value: str) -> tuple[bool, str]:
        """Send the change, then read it back from the modem so the screen tells what the modem really holds."""
        ok, msg = self._send(lambda: (c.set_wifi_name if kind == "name" else c.set_wifi_password)(net.index, value))
        if not ok:
            return False, msg
        for attempt in range(6):  # the Wi-Fi restarts: the modem may not answer for a few seconds
            time.sleep(3 if attempt else 2)
            if self.client is not c:
                break  # logged out meanwhile
            now = c.wifi_now(net.index)
            if now is None:
                continue
            same = now.ssid == value if kind == "name" else now.password == value
            if same:
                return True, msg
            return False, f"The modem accepted the {kind} but reports a different one now. Check the modem's own page."
        return True, f"{msg} (could not confirm: the modem is not answering while its Wi-Fi restarts. Join the Wi-Fi with the new {kind}.)"

    # ================================================================ Speed test

    def draw_speed(self) -> None:
        self.clear()
        c = self.card(0)
        self.label(c, "Internet speed test", font=ctk.CTkFont(size=16, weight="bold")).grid(row=0, column=0, sticky="w", padx=14, pady=(12, 0))
        self.label(c, "Measures the modem's own internet line, not this PC's Wi-Fi.", text_color=MUTED, font=ctk.CTkFont(size=12)).grid(row=1, column=0, sticky="w", padx=14)
        nums = ctk.CTkFrame(c, fg_color="transparent")
        nums.grid(row=2, column=0, sticky="w", padx=14, pady=10)
        down = self.label(nums, f"↓ {self.speed_down}", font=ctk.CTkFont(size=30, weight="bold"), text_color=ACCENT)
        down.grid(row=0, column=0, padx=(0, 40))
        up = self.label(nums, f"↑ {self.speed_up}", font=ctk.CTkFont(size=30, weight="bold"), text_color="#A855F7")
        up.grid(row=0, column=1)
        phase = self.label(c, self.speed_text, text_color=MUTED)
        phase.grid(row=3, column=0, sticky="w", padx=14)
        btn = self.Button(c, text="Testing..." if self.speed_running else "▶  Start test", width=150, command=self.start_speed_test,
                          state="disabled" if self.speed_running else "normal")
        btn.grid(row=4, column=0, sticky="w", padx=14, pady=(8, 14))
        self.speed_widgets = {"down": down, "up": up, "phase": phase, "btn": btn}

    def _set_speed(self, phase: Optional[str] = None, down: Optional[str] = None, up: Optional[str] = None, running: Optional[bool] = None) -> None:
        if phase is not None:
            self.speed_text = phase
        if down is not None:
            self.speed_down = down
        if up is not None:
            self.speed_up = up
        w = self.speed_widgets
        try:
            if w:
                w["phase"].configure(text=self.speed_text)
                w["down"].configure(text=f"↓ {self.speed_down}")
                w["up"].configure(text=f"↑ {self.speed_up}")
                if running is not None:
                    w["btn"].configure(state="disabled" if running else "normal", text="Testing..." if running else "▶  Test again")
        except Exception:  # noqa: BLE001
            self.speed_widgets = {}  # the section was closed while the test ran

    def start_speed_test(self) -> None:
        c = self.client
        if not c or not self.app._router_start_action():
            return
        self.speed_running = True
        self._set_speed("Starting the test on the modem...", "-", "-", running=True)
        self.status("Speed test running on the modem. Other actions wait until it ends.", WARN)
        app = self.app

        def ui(**kw: Any) -> None:
            if app._running:
                app.after(0, lambda: self.client is c and self._set_speed(**kw))

        def ask(what: Callable[[], Any]) -> Any:  # one request at a time, so a logout can go in between
            with c.job_lock:
                if self.client is not c:
                    raise RuntimeError("Logged out.")
                return what()

        def work(_c: Any) -> tuple[str, str]:
            final, color = "The speed test stopped.", OK
            try:
                ok, msg = ask(c.start_speed_test)
                if not ok:
                    raise RuntimeError(msg)
                down_value: Optional[float] = None
                for upload in (False, True):
                    name = "Upload" if upload else "Download"
                    finished, average, last = False, None, 0.0
                    deadline = time.time() + 45
                    while not finished and time.time() < deadline:
                        time.sleep(1)
                        s = ask(lambda: c.speed_test_step(upload))
                        if not s.ok:
                            continue
                        last = s.now if s.now is not None else last
                        average = s.average if s.average is not None else average
                        finished = s.done
                        shown = f"{last:.2f} Mbps"
                        if upload:
                            ui(phase="Testing upload...", up=shown)
                        else:
                            ui(phase="Testing download...", down=shown)
                    if not finished:
                        if upload and down_value is not None:
                            final, color = "Download measured. The upload did not finish in time.", WARN
                            ui(up="-")  # the last live reading is not a result
                            break
                        raise RuntimeError(f"The modem did not finish the {name} test in time. Check that its internet is working.")
                    value = average if average is not None else last
                    if upload:
                        ui(up=f"{value:.2f} Mbps")
                        final = "Done. The numbers are the modem's averages."
                    else:
                        down_value = value
                        ui(down=f"{value:.2f} Mbps")
            except SessionLostError:
                raise
            except Exception as exc:  # noqa: BLE001
                final, color = str(exc) or type(exc).__name__, BAD
            return final, color

        app._modem_job(work, lambda res, err: self._speed_over(*(res or (str(err), BAD))), lock=False)

    def _speed_over(self, text: str, color: str) -> None:
        self.speed_running = False
        self._set_speed(phase=text, running=False)
        self.status(text, color)

    # ================================================================ Parental control

    def load_parental(self) -> None:
        c = self.client
        if not c or self.app._router_busy:
            return
        self.status("Reading the parental control settings...", ACCENT)
        self.parental_problem = ""

        def done(res: Any, err: str) -> None:
            if err:
                self.parental_problem = err
                self.status(err, BAD)
                return
            self.parental = res
            self.status("Parental control settings loaded from the modem.", OK)
            if self.app.router_section == "Parental":
                self.draw_parental()

        self.read(lambda cl: cl.get_parental(), done)

    def parental_change(self, busy: str, work: Callable[[Any], tuple[bool, str]]) -> None:
        """Runs one change, then reads the settings back so the screen shows what the modem really holds."""

        def job(c: Any) -> tuple[bool, str]:
            ok, msg = work(c)
            if ok:
                try:
                    self.parental = c.get_parental()
                except SessionLostError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    return True, f"{msg} Saved, but the settings could not be read again ({exc}). Press Refresh."
            return ok, msg

        self.run(busy, job, self._parental_done)

    def _parental_done(self, ok: bool, msg: str) -> None:
        self.status(msg, (WARN if "could not be read again" in msg else OK) if ok else BAD)
        if self.app.router_section == "Parental":
            self.draw_parental()

    def draw_parental(self) -> None:
        self.clear()
        data = self.parental
        top = self.card(0)
        self.label(top, "Parental control", font=ctk.CTkFont(size=16, weight="bold")).grid(row=0, column=0, sticky="w", padx=14, pady=(12, 0))
        self.label(top, "Devices in a schedule can use the internet only at the times listed for it.", text_color=MUTED, font=ctk.CTkFont(size=12)).grid(row=1, column=0, sticky="w", padx=14)
        sw = self.switch(top, "On" if data and data.enabled else ("Off" if data else "..."), bool(data and data.enabled),
                         lambda: self._master_toggled(bool(sw.get())))
        if data is None:
            sw.configure(state="disabled")
        sw.grid(row=0, column=1, rowspan=2, padx=14)
        bar = ctk.CTkFrame(top, fg_color="transparent")
        bar.grid(row=2, column=0, columnspan=2, sticky="w", padx=14, pady=(8, 12))
        self.Button(bar, text="＋  New schedule", width=140, fg_color="#2563EB", command=self.new_schedule).pack(side="left")
        if data is None:
            self.Button(bar, text="Load again", width=100, fg_color="#334155", command=self.load_parental).pack(side="left", padx=8)
            return
        for row, s in enumerate(data.schedules, start=1):
            c = self.card(row)
            self.label(c, s.name, font=ctk.CTkFont(size=16, weight="bold")).grid(row=0, column=0, sticky="w", padx=14, pady=(12, 0))
            self.label(c, "Internet allowed at", text_color=ACCENT, font=ctk.CTkFont(size=12)).grid(row=1, column=0, sticky="w", padx=14, pady=(6, 0))
            r = 2
            if not s.times:
                self.label(c, "No time yet: these devices would have no internet.", text_color=WARN, font=ctk.CTkFont(size=12)).grid(row=r, column=0, sticky="w", padx=14)
                r += 1
            for t in s.times:
                self.label(c, f"{t.start}-{t.end}    {t.days}", font=ctk.CTkFont(size=13, family="Consolas")).grid(row=r, column=0, sticky="w", padx=14, pady=2)
                self.Button(c, text="🗑", width=34, height=26, fg_color="#7F1D1D", hover_color="#991B1B",
                            command=lambda sc=s, tm=t: self.remove_time(sc, tm)).grid(row=r, column=1, padx=12)
                r += 1
            self.Button(c, text="＋  Add time", width=110, height=28, fg_color="#2563EB", state="normal" if len(s.times) < 8 else "disabled",
                        command=lambda sc=s: self.add_time(sc)).grid(row=r, column=0, sticky="w", padx=14, pady=(6, 4))
            r += 1
            self.label(c, "Devices", text_color=ACCENT, font=ctk.CTkFont(size=12)).grid(row=r, column=0, sticky="w", padx=14, pady=(6, 0))
            r += 1
            if not s.devices:
                self.label(c, "No device yet.", text_color=MUTED, font=ctk.CTkFont(size=12)).grid(row=r, column=0, sticky="w", padx=14)
                r += 1
            for d in s.devices:
                self.label(c, f"{d.description or 'Device'}    {d.mac}", font=ctk.CTkFont(size=13)).grid(row=r, column=0, sticky="w", padx=14, pady=2)
                self.Button(c, text="🗑", width=34, height=26, fg_color="#7F1D1D", hover_color="#991B1B",
                            command=lambda sc=s, dv=d: self.remove_device(sc, dv)).grid(row=r, column=1, padx=12)
                r += 1
            foot = ctk.CTkFrame(c, fg_color="transparent")
            foot.grid(row=r, column=0, columnspan=2, sticky="w", padx=14, pady=(6, 12))
            self.Button(foot, text="＋  Add device", width=120, height=28, fg_color="#2563EB", state="normal" if len(s.devices) < 8 else "disabled",
                        command=lambda sc=s: self.add_device(sc)).pack(side="left")
            self.Button(foot, text="Delete schedule", width=120, height=28, fg_color="#7F1D1D", hover_color="#991B1B",
                        command=lambda sc=s: self.delete_schedule(sc)).pack(side="left", padx=8)

    def _master_toggled(self, on: bool) -> None:
        if self.app._router_busy:
            self.draw_parental()
            self.app._router_start_action()
            return
        self.parental_change("Saving on the modem...", lambda c: c.set_parental_enabled(on))

    def new_schedule(self) -> None:
        if self.busy():
            return
        taken = [s.name.lower() for s in (self.parental.schedules if self.parental else [])]

        def check(v: list[str]) -> Optional[str]:
            n = v[0]
            if not n or not re.fullmatch(r"[A-Za-z0-9_-]+", n):
                return "English letters, digits, - and _ only."
            return "This name is already used." if n.lower() in taken else None

        vals = ask_fields(self.app, "New schedule", "Give it a short name such as Kids. You add the allowed times and the devices next.",
                          [("Name", False, "")], "Add", check)
        if vals:
            self.parental_change("Saving on the modem...", lambda c: c.add_schedule(vals[0]))

    def add_time(self, s: Any) -> None:
        if self.busy():
            return
        got = ask_time(self.app, s.name)
        if got:
            a, b, days = got
            self.parental_change("Saving on the modem...", lambda c: c.add_time(s.index, a, b, days))

    def remove_time(self, s: Any, t: Any) -> None:
        if not self.busy() and messagebox.askyesno(f"Remove {t.start}-{t.end}?", f'Devices in "{s.name}" lose internet during this time slot ({t.days}).\n\nRemove it?'):
            self.parental_change("Saving on the modem...", lambda c: c.delete_time(s.index, t.index))

    def add_device(self, s: Any) -> None:
        if self.busy():
            return
        used = {d.mac for sc in (self.parental.schedules if self.parental else []) for d in sc.devices}
        choices = [(d.name, d.mac) for d in self.app.router_devices if d.mac.upper() not in used and d.conn_type != "Offline"]
        got = ask_device(self.app, s.name, choices)
        if got:
            name, mac = got
            self.parental_change("Saving on the modem...", lambda c: c.add_parental_device(s.index, mac, name))

    def remove_device(self, s: Any, d: Any) -> None:
        who = d.description or d.mac
        if not self.busy() and messagebox.askyesno(f"Stop limiting {who}?", f'{who} leaves "{s.name}" and gets internet all day, with no time limit.\n\nRemove it?'):
            self.parental_change("Saving on the modem...", lambda c: c.remove_parental_device(d.index))

    def delete_schedule(self, s: Any) -> None:
        if not self.busy() and messagebox.askyesno(f'Delete "{s.name}"?', "Its devices go back to having internet all day.\n\nDelete the schedule?"):
            self.parental_change("Saving on the modem...", lambda c: c.delete_schedule(s.index))

    # ================================================================ Modem

    def draw_modem(self) -> None:
        self.clear()
        c = self.card(0)
        self.label(c, "Restart modem", font=ctk.CTkFont(size=16, weight="bold")).grid(row=0, column=0, sticky="w", padx=14, pady=(12, 0))
        self.label(c, "Fixes most slow or stuck connections. The internet and Wi-Fi are gone for about 2 minutes.", text_color=MUTED, font=ctk.CTkFont(size=12)).grid(row=1, column=0, sticky="w", padx=14)
        self.Button(c, text="⟳  Restart", width=120, fg_color="#2563EB", command=self.restart).grid(row=2, column=0, sticky="w", padx=14, pady=(8, 14))
        p = self.card(1)
        self.label(p, "Modem login password", font=ctk.CTkFont(size=16, weight="bold")).grid(row=0, column=0, sticky="w", padx=14, pady=(12, 0))
        self.label(p, "This is the password you type to log in here and on the modem's web page. Change it if it is still the default one on the modem's sticker.",
                   text_color=MUTED, font=ctk.CTkFont(size=12), wraplength=720).grid(row=1, column=0, sticky="w", padx=14)
        self.Button(p, text="🔒  Change password", width=170, fg_color="#2563EB", command=self.change_login_password).grid(row=2, column=0, sticky="w", padx=14, pady=(8, 14))

    def restart(self) -> None:
        if self.app._router_busy:
            self.app._router_start_action()
            return
        if not messagebox.askyesno("Restart the modem?", "The internet and Wi-Fi are gone for about 2 minutes, for every device in the house.\n\nRestart now?"):
            return
        self.run("Restarting the modem...", lambda c: c.reboot(), self._restart_done)

    def _restart_done(self, ok: bool, msg: str) -> None:
        if not ok:
            self.status(msg, BAD)
            return
        self.app._router_session_ended("The modem is restarting. It is back in about 2 minutes. Then log in again.", WARN)

    def change_login_password(self) -> None:
        if self.app._router_busy:
            self.app._router_start_action()
            return

        def check(v: list[str]) -> Optional[str]:
            old, new, again = v
            if not old:
                return "Type the current password."
            if not 8 <= len(new) <= 32:
                return "The new password must be 8 to 32 characters."
            if any(not 0x21 <= ord(ch) <= 0x7E for ch in new):
                return "Use only English letters, digits and symbols, no spaces."
            if not any(ch.isdigit() for ch in new) or not any(ch.isalpha() for ch in new) or new.isalnum():
                return "The modem needs a letter, a digit and a symbol (like @ or #) in the new password."
            return "The two new passwords are not the same." if new != again else None

        vals = ask_fields(self.app, "Modem login password", "After the change you log in again with the new password.",
                          [("Current password", True, ""), ("New password", True, ""), ("New password again", True, "")], "Change password", check)
        if not vals:
            return
        old, new = vals[0], vals[1]
        self.run("Changing the modem password...", lambda c: c.change_login_password(old, new),
                 lambda ok, msg: self._password_done(ok, msg, new))

    def _password_done(self, ok: bool, msg: str, new: str = "") -> None:
        if ok:
            self.app._router_session_ended(msg, OK)
            if new:
                self.app.modem_password_changed(new)
        else:
            self.status(msg, BAD)
