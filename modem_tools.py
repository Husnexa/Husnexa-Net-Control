"""Modem tools for the FiberHome SR1041E (192.168.100.1): Wi-Fi name / password / on-off, the modem's own speed
test, parental control, restart and the modem login password.

Every command is the one the modem's own web page sends. Results are ``(ok, message)`` pairs, in the same
style as block / speed limit. Used as a mixin by ``router_client.FiberHomeClient``.
"""

from __future__ import annotations

import re
import http.client
import urllib.error
from dataclasses import dataclass, field
from typing import Any, Optional

import modem_crypto

DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_CLOCK = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
_NAME_OK = re.compile(r"[A-Za-z0-9_-]+")


@dataclass
class WifiNetwork:
    index: str  # SSID1 (2.4 GHz) / SSID5 (5 GHz)
    band: str
    ssid: str
    enabled: bool
    password: str
    security: str
    radio_on: bool = True


@dataclass
class ParentalTime:
    index: Any
    start: str
    end: str
    days: str


@dataclass
class ParentalMac:
    index: Any
    mac: str
    description: str
    template: str


@dataclass
class ParentalSchedule:
    index: Any
    name: str
    times: list[ParentalTime] = field(default_factory=list)
    devices: list[ParentalMac] = field(default_factory=list)


@dataclass
class Parental:
    enabled: bool
    schedules: list[ParentalSchedule]


@dataclass
class SpeedStep:
    now: Optional[float]  # Mbps
    progress: int
    average: Optional[float]
    ok: bool

    @property
    def done(self) -> bool:
        return self.progress >= 5


NO_ANSWER = (OSError, http.client.HTTPException)


def _truthy(v: Any) -> bool:
    return v is True or v == 1 or (isinstance(v, str) and v.strip().lower() in ("1", "true"))


def _num(v: Any) -> Optional[float]:
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


class ModemToolsMixin:
    """Needs ``self._post_json(payload)`` and ``self.logged_in`` from the client class."""

    _key_phrase: Optional[str] = None

    # ---- helpers ----

    def _ok(self, r: dict[str, Any]) -> bool:
        return r.get("ret") == 0

    def _done(self, r: dict[str, Any], good: str) -> tuple[bool, str]:
        return (True, good) if self._ok(r) else (False, f"The modem refused (ret={r.get('ret')}).")

    def _phrase(self) -> Optional[str]:
        """The key the modem's page uses to hide passwords; it is published by GET_WEB_INIT_CFG."""
        if self._key_phrase:
            return self._key_phrase
        cfg = self._post_json({"cmdType": "GET_WEB_INIT_CFG"})  # type: ignore[attr-defined]
        self._key_phrase = modem_crypto.passphrase(str(cfg.get("acsRandom", ""))) if self._ok(cfg) else None
        return self._key_phrase

    # Sending: urllib raises URLError when the request could not be sent (no connection) and another OSError or
    # HTTPException when it was sent but no answer came back.

    def _before_sending(self, read: Any) -> Any:
        """Reads that come before a change: when they fail, the change itself was never sent."""
        try:
            return read()
        except urllib.error.URLError:
            raise
        except NO_ANSWER as exc:
            raise urllib.error.URLError(exc) from exc

    # ---- Wi-Fi name / password / radio ----

    def _read_wlan(self, index: str) -> Optional[dict[str, Any]]:
        r = self._post_json({"cmdType": "GET_WLAN", "ssidIndex": index})  # type: ignore[attr-defined]
        return r if self._ok(r) and str(r.get("SSID", "")) else None

    @staticmethod
    def _auth_mode(w: dict[str, Any]) -> str:
        mode = str(w.get("BeaconType", ""))
        return "WPA2" if mode == "11i" else mode  # the page shows "11i" as "WPA2" and sends the shown name back

    def get_wifi(self) -> list[WifiNetwork]:
        """The Wi-Fi names the modem broadcasts (2.4 GHz is SSID1, 5 GHz is SSID5), with their current passwords."""
        key = self._phrase()
        out: list[WifiNetwork] = []
        for index, band in (("SSID1", "2.4 GHz"), ("SSID5", "5 GHz")):
            w = self._read_wlan(index)
            if w is None:
                continue
            password = (modem_crypto.decrypt(str(w.get("KeyPassphrase", "")), key) or "") if key else ""
            radio = w.get("RadioEnabled")
            out.append(
                WifiNetwork(index, band, str(w.get("SSID")), _truthy(w.get("Enable")), password, self._auth_mode(w),
                            radio is None or _truthy(radio))
            )
        return out

    def wifi_now(self, index: str) -> Optional[WifiNetwork]:
        """Reads one Wi-Fi back to confirm a change; None when the modem is unreachable (Wi-Fi restarting)."""
        try:
            return next((w for w in self.get_wifi() if w.index == index), None)
        except NO_ANSWER:
            return None

    def set_wifi_name(self, index: str, name: str) -> tuple[bool, str]:
        n = len(name.encode("utf-8"))
        if n < 1 or n > 32:
            return False, "A Wi-Fi name must be 1 to 32 bytes long."
        w = self._before_sending(lambda: self._read_wlan(index))
        if w is None:
            return False, "Could not read this Wi-Fi from the modem."
        r = self._post_json(  # type: ignore[attr-defined]
            {
                "cmdType": "SET_WLAN", "ssidIndex": index, "Enable": w.get("Enable"), "noHiddenSSID": w.get("noHiddenSSID"),
                "Isolation": w.get("Isolation"), "Standard": w.get("Standard"), "bandwidth": "0",
                "shortGI": w.get("shortGI"), "SSID": name, "setType": "Basic",
            }
        )
        return (True, f'Wi-Fi name changed to "{name}".') if self._ok(r) else (False, f"The modem refused the new name (ret={r.get('ret')}).")

    def set_wifi_password(self, index: str, password: str) -> tuple[bool, str]:
        n = len(password.encode("utf-8"))
        if n < 8 or n > 63:
            return False, "A Wi-Fi password must be 8 to 63 characters."
        if any(not 0x20 <= ord(c) <= 0x7E for c in password):
            return False, "Use only English letters, digits and common symbols in the Wi-Fi password."
        key = self._before_sending(self._phrase)
        if not key:
            return False, "The modem did not give the key needed to change the password."
        w = self._before_sending(lambda: self._read_wlan(index))
        if w is None:
            return False, "Could not read this Wi-Fi from the modem."
        mode = self._auth_mode(w)
        if mode in ("None", "Basic", ""):
            return False, "This Wi-Fi is open or uses old WEP security; change that in the modem's own page."
        algorithm = str(w.get("WPAEncryptionModes", ""))
        if algorithm in ("WEP", ""):
            algorithm = "AESEncryption"
        r = self._post_json(  # type: ignore[attr-defined]
            {
                "cmdType": "SET_WLAN", "ssidIndex": index, "BeaconType": mode, "setType": "Security",
                "KeyPassphrase": modem_crypto.encrypt(password, key),
                "WPAEncryptionModes": algorithm, "BasicAuthenticationMode": "",
            }
        )
        return (True, "Wi-Fi password changed.") if self._ok(r) else (False, f"The modem refused the new password (ret={r.get('ret')}).")

    def set_wifi_radio(self, index: str, on: bool) -> tuple[bool, str]:
        """Switches a whole Wi-Fi band on or off, like the switch on the modem's Wi-Fi page."""
        r = self._post_json({"cmdType": "SET_WLAN", "setType": "OnlyEnabled", "RadioEnabled": on, "ssidIndex": index})  # type: ignore[attr-defined]
        return self._done(r, "Wi-Fi switched on." if on else "Wi-Fi switched off.")

    # ---- the modem's own login password / restart ----

    def change_login_password(self, old: str, new: str) -> tuple[bool, str]:
        n = len(new.encode("utf-8"))
        if n < 8 or n > 32:
            return False, "The new password must be 8 to 32 characters."
        if any(not 0x21 <= ord(c) <= 0x7E for c in new):
            return False, "Use only English letters, digits and symbols, no spaces."
        if not any(c.isdigit() for c in new) or not any(c.isalpha() for c in new) or all(c.isalnum() for c in new):
            return False, "The modem needs a letter, a digit and a symbol (like @ or #) in the new password."
        key = self._before_sending(self._phrase)
        if not key:
            return False, "The modem did not give the key needed to change the password."
        try:
            r = self._post_json(  # type: ignore[attr-defined]
                {
                    "cmdType": "SET_WEB_ACCOUNT_PASSWORD", "accountType": 0, "newName": "",
                    "oldPassword": modem_crypto.encrypt(old, key), "newPassword": modem_crypto.encrypt(new, key),
                }
            )
        except urllib.error.URLError as exc:
            return False, f"The modem could not be reached, so nothing was changed: {exc.reason}"
        except NO_ANSWER:
            return False, (
                "The modem did not answer, so the password may or may not have changed. Log out, then try the new "
                "password first and the old one after it."
            )
        if self._ok(r):
            self.logout()  # type: ignore[attr-defined]  # in case the modem still holds this login
            self.logged_in = False  # type: ignore[attr-defined]
            return True, "Modem password changed. Log in again with the new password."
        if r.get("ret") == -2:
            return False, "The current password is not correct."
        return False, f"The modem refused the change (ret={r.get('ret')} {r.get('errorMsg', '')}).".replace(" )", ")")

    def reboot(self) -> tuple[bool, str]:
        """The modem drops the connection while it restarts, so no answer after sending counts as "started"."""
        try:
            r = self._post_json({"cmdType": "reboot"})  # type: ignore[attr-defined]
        except urllib.error.URLError as exc:
            return False, f"The modem could not be reached, so it was not restarted: {exc.reason}"
        except NO_ANSWER:
            r = {"ret": 0}
        if not self._ok(r):
            return False, f"The modem refused to restart (ret={r.get('ret')})."
        self.logged_in = False  # type: ignore[attr-defined]
        return True, "The modem is restarting."

    # ---- parental control: schedules of allowed internet time, assigned to devices ----

    def get_parental(self) -> Parental:
        r = self._post_json({"cmdType": "GET_PARENTAL_CONTROLS"})  # type: ignore[attr-defined]
        if not self._ok(r):
            raise RuntimeError(f"The modem did not return the parental control settings (ret={r.get('ret')}).")
        macs = [
            ParentalMac(m.get("index"), str(m.get("MACAddress", "")).upper(), str(m.get("Description", "")), str(m.get("TemplateInst", "")))
            for m in (r.get("mac_lists") or [])
        ]
        schedules: list[ParentalSchedule] = []
        for t in r.get("temp_lists") or []:
            ident = t.get("index")
            times = [
                ParentalTime(d.get("index"), str(d.get("StartTime", "")), str(d.get("EndTime", "")), str(d.get("RepeatDay", "")))
                for d in (t.get("Duration") or [])
            ]
            schedules.append(ParentalSchedule(ident, str(t.get("Name", "")), times, [m for m in macs if m.template == str(ident)]))
        return Parental(_truthy(r.get("enable")), schedules)

    def set_parental_enabled(self, on: bool) -> tuple[bool, str]:
        r = self._post_json({"cmdType": "SET_PARENTAL_CONTROLS_ENABLE", "ParctlEnable": on})  # type: ignore[attr-defined]
        return self._done(r, "Parental control is on." if on else "Parental control is off.")

    def add_schedule(self, name: str) -> tuple[bool, str]:
        if not _NAME_OK.fullmatch(name):
            return False, "Use English letters, digits, - or _ in the schedule name."
        r = self._post_json({"cmdType": "ADD_PARENTAL_CONTROLS_TEMP", "Name": name})  # type: ignore[attr-defined]
        return self._done(r, f'Schedule "{name}" added.')

    def delete_schedule(self, index: Any) -> tuple[bool, str]:
        r = self._post_json({"cmdType": "DEL_PARENTAL_CONTROLS_TEMP", "index": index})  # type: ignore[attr-defined]
        return self._done(r, "Schedule deleted.")

    def add_time(self, schedule: Any, start: str, end: str, days: set[int]) -> tuple[bool, str]:
        """days: 0 = Monday ... 6 = Sunday. The modem wants names such as "Mon,Tue"."""
        if not _CLOCK.fullmatch(start) or not _CLOCK.fullmatch(end):
            return False, "Write the times as 24-hour HH:MM, for example 08:00."
        if start >= end:
            return False, "The end time must be later than the start time (a time across midnight needs two entries)."
        if not days:
            return False, "Pick at least one day."
        repeat = ",".join(DAY_NAMES[d] for d in sorted(days))
        r = self._post_json(  # type: ignore[attr-defined]
            {"cmdType": "ADD_PARENTAL_CONTROLS_DURATION", "StartTime": start, "EndTime": end, "RepeatDay": repeat, "tindex": schedule}
        )
        return self._done(r, "Time added.")

    def delete_time(self, schedule: Any, index: Any) -> tuple[bool, str]:
        r = self._post_json({"cmdType": "DEL_PARENTAL_CONTROLS_DURATION", "tindex": schedule, "index": index})  # type: ignore[attr-defined]
        return self._done(r, "Time removed.")

    def add_parental_device(self, schedule: Any, mac: str, description: str) -> tuple[bool, str]:
        clean = "".join(c for c in description if c.isascii() and (c.isalnum() or c in "-_"))[:30]
        r = self._post_json(  # type: ignore[attr-defined]
            {"cmdType": "ADD_PARENTAL_CONTROLS_MAC", "MACAddress": mac.upper(), "TemplateInst": schedule, "Description": clean}
        )
        return self._done(r, "Device added.")

    def remove_parental_device(self, index: Any) -> tuple[bool, str]:
        r = self._post_json({"cmdType": "DEL_PARENTAL_CONTROLS_MAC", "index": index})  # type: ignore[attr-defined]
        return self._done(r, "Device removed.")

    # ---- internet speed test run by the modem itself ----

    def start_speed_test(self) -> tuple[bool, str]:
        r = self._post_json({"cmdType": "TRIGER_SPEEDTESR", "url": ""})  # type: ignore[attr-defined]
        return (True, "started") if self._ok(r) else (False, f"The modem would not start a speed test (ret={r.get('ret')}).")

    def speed_test_step(self, upload: bool) -> SpeedStep:
        """One look at a running test. Speeds are in Mbps; progress 5 means that direction is finished."""
        r = self._post_json({"cmdType": "GET_SPEEDTEST_RESULT", "direction": "up" if upload else "down"})  # type: ignore[attr-defined]
        if not self._ok(r):
            return SpeedStep(None, 0, None, False)
        progress = _num(r.get("progress"))
        return SpeedStep(_num(r.get("speedvalue")), int(progress) if progress is not None else 0, _num(r.get("speedaverage")), True)
