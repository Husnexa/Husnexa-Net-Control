"""Client for the FiberHome SR1041E modem (192.168.100.1), the same JSON commands its own web page sends."""

from __future__ import annotations

import hashlib
import hmac
import http.cookiejar
import json
import os
import re
import tempfile
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Optional

from modem_tools import ModemToolsMixin, _truthy

_LOG_PATH = os.path.join(
    os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "HusnexaNetControl", "router.log"
)
try:  # the log of versions up to 1.2.0 can hold encrypted passwords together with their key
    os.remove(os.path.join(os.path.dirname(_LOG_PATH), "router_debug.log"))
except OSError:
    pass
_SENSITIVE = ("pass", "pwd", "loginpd", "key", "session", "uuid", "token")  # part of a field name, any case


class SessionLostError(RuntimeError):
    """The modem ended our login: it allows one at a time and may time it out."""


def _debug_log(line: str) -> None:
    """Append a line to router.log (never raises, keeps file small)."""
    try:
        os.makedirs(os.path.dirname(_LOG_PATH), exist_ok=True)
        if os.path.exists(_LOG_PATH) and os.path.getsize(_LOG_PATH) > 512_000:
            os.remove(_LOG_PATH)
        with open(_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line.rstrip() + "\n")
    except Exception:
        pass


_JSON_HEAD = "Content-type: application/json"


def _parse_body(raw: str) -> dict[str, Any]:
    """Parse router reply like the router's own xhr.js: tolerate a 'Content-type' prefix / stray text."""
    raw = (raw or "").replace("_point_", ".")
    pos = raw.find(_JSON_HEAD)
    if pos >= 0:
        raw = raw[pos + len(_JSON_HEAD):]
    raw = raw.strip()
    if not raw:
        return {}
    try:
        val = json.loads(raw)
    except ValueError:
        s, e = raw.find("{"), raw.rfind("}")
        try:
            val = json.loads(raw[s : e + 1]) if s >= 0 and e > s else None
        except ValueError:
            val = None
        if val is None:
            return {"_unparsed": raw[:300]}
    return val if isinstance(val, dict) else {"_value": val}


def _redact(d: dict[str, Any]) -> dict[str, Any]:
    """The log must never hold a password, not even an encrypted one: the modem publishes the key."""
    return {k: ("***" if any(part in k.lower() for part in _SENSITIVE) else v) for k, v in d.items()}


def _redact_text(raw: str) -> str:
    """The same for the text of an answer."""
    names = "|".join(_SENSITIVE)
    return re.sub(rf'("[^"]*(?:{names})[^"]*"\s*:\s*)("(?:[^"\\]|\\.)*"?|[^,}}\s]+)', r'\1"***"', raw, flags=re.IGNORECASE)


@dataclass
class RouterDevice:
    """Device entry reported by the router."""

    index: int
    name: str
    mac: str
    ip: str
    max_ds_kbps: int
    max_us_kbps: int
    is_blocked: bool
    conn_type: str = ""


class FiberHomeClient(ModemToolsMixin):
    """Client for FiberHome SR1041E (`/cgi-bin/JSONAPI`). Wi-Fi, speed test, parental control and restart
    come from ModemToolsMixin (modem_tools.py)."""

    BLOCK_KBPS = 8  # speed a "blocked" device is squeezed to (the MAC lists only cut 5 GHz clients)

    def __init__(self, base_url: str = "http://192.168.100.1") -> None:
        self.base_url = base_url.rstrip("/")
        self.uuid: str = "qwertyuiopasdfghjklzxcvbnm"
        self.logged_in: bool = False
        self.username: str = ""
        self.job_lock = threading.Lock()  # held for a whole action, so a logout never cuts one in half
        self.limits_before_block: dict[str, list[int]] = {}  # MAC -> [down, up]: put back when it is unblocked
        self._cj = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self._cj))

    def _post_json(self, payload: dict[str, Any], sign: bool = True) -> dict[str, Any]:
        body_str = json.dumps(payload, separators=(",", ":"))
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/plain, */*",
        }
        if sign:
            token = hmac.new(
                self.uuid.encode("utf-8"),
                body_str.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            headers["X-XSRF-TOKEN"] = token

        req = urllib.request.Request(
            f"{self.base_url}/cgi-bin/JSONAPI",
            data=body_str.encode("utf-8"),
            headers=headers,
            method="POST",
        )
        cmd = str(payload.get("cmdType") or payload.get("CmdType") or "")
        try:
            with self._opener.open(req, timeout=6.0) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
        except urllib.error.HTTPError as exc:
            # The modem answers 403 for commands this firmware does not allow.
            _debug_log(f"FH {cmd} -> HTTP {exc.code}")
            # 403 can also mean that our login is gone. The device list, which is always allowed, tells which.
            if (exc.code in (401, 403) and self.logged_in and cmd != "SET_WEB_LOGOUT"
                    and (cmd == "GET_DEVICES_TOPO" or self._session_gone())):
                raise SessionLostError("The modem ended the login session.") from None
            return {"ret": -1, "_http": exc.code}
        res = _parse_body(raw)
        if cmd != "SET_WEB_LOGIN" and (not cmd.startswith("GET_") or "MAC_FILTER" in cmd or "RATE" in cmd):
            _debug_log(f"FH {cmd} {_redact({k: v for k, v in payload.items() if k not in ('cmdType', 'CmdType')})} -> {_redact_text(raw[:900])}")
        return res

    def _session_gone(self) -> bool:
        try:
            r = self._post_json({"cmdType": "GET_DEVICES_TOPO"})
            return r.get("ret") != 0 and "lanDeviceLists" not in r
        except SessionLostError:
            return True

    def login(self, username: str, password: str) -> tuple[bool, str]:
        """Authenticate with the FiberHome router using user-supplied credentials."""
        pw_hmac = hmac.new(b"fiberhome", password.encode("utf-8"), hashlib.sha256).hexdigest()
        try:
            data = self._post_json(
                {"cmdType": "SET_WEB_LOGIN", "username": username, "password": pw_hmac},
                sign=False,
            )
        except urllib.error.URLError as exc:
            return False, f"Router unreachable: {exc.reason}"
        except Exception as exc:
            return False, f"Login error: {exc}"

        if data.get("ret") == 0:
            self.uuid = str(data.get("uuid") or self.uuid)
            self.logged_in = True
            self.username = username
            return True, "Logged in successfully"
        _debug_log(f"FH login failed: {_redact(data)}")
        code = data.get("errCode")
        wait = data.get("waitTime")
        if code == 3:
            return False, (
                "This router already has someone logged in (maybe your browser tab). "
                f"Log out there, close it, and retry{f' in {wait}s' if wait else ''}."
            )
        if code == 4:
            return False, "This account has no permission to log in to the router."
        if code == 7:
            mins = f"{int(wait) // 60} min" if str(wait).isdigit() else "a few minutes"
            return False, f"Too many wrong attempts - router locked login. Wait {mins} and retry."
        return False, f"Login failed (ret={data.get('ret')}, errCode={code}) — wrong username/password?"

    def logout(self) -> bool:
        """Release the modem's login session (same command the web UI sends). False when the modem was not reached."""
        if not self.logged_in:
            return True
        try:
            self._post_json({"cmdType": "SET_WEB_LOGOUT"})
        except Exception:
            return False
        self.logged_in = False
        return True

    # ---- MAC filter (modem UI: Security > MAC Filtering). macFiterMode: 2 = blacklist, 1 = whitelist ----

    def get_mac_filter(self) -> dict[str, Any]:
        return self._post_json({"cmdType": "GET_MAC_FILTER"})

    @staticmethod
    def _blocked_set(mf: dict[str, Any]) -> set[str]:
        out: set[str] = set()
        if mf.get("ret") == 0 and _truthy(mf.get("MACFEnable")) and mf.get("macFiterMode", 2) != 1:
            for item in mf.get("macBlackLists") or []:
                m = str(item.get("MAC") or item.get("MACAddress") or "").upper()
                if m and _truthy(item.get("Enable", True)):
                    out.add(m)
        return out

    # ---- QoS rate limit (modem UI: Advance Setup > Quality of Service > QoS Ratelimit) ----

    def get_ratelimit(self) -> dict[str, Any]:
        return self._post_json({"CmdType": "GET_RATELMIT"})

    @staticmethod
    def _parse_rate_map(raw: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for part in (raw or "").split(","):
            if "/" not in part:
                continue
            k, v = part.split("/", 1)
            try:
                out[k.strip().lower()] = int(float(v.strip()))
            except ValueError:
                pass
        return out

    # ---- devices ----

    def get_devices(self) -> list[RouterDevice]:
        topo = self._post_json({"cmdType": "GET_DEVICES_TOPO"})
        raw_list = topo.get("lanDeviceLists") or []
        mac_data = self.get_mac_filter()
        blocked_macs = self._blocked_set(mac_data) | self._wlan_blocked_set(self.get_wlan_filter())

        rl = self.get_ratelimit()
        ds_map = self._parse_rate_map(str(rl.get("MacLimitDown") or "")) if rl.get("ret") == 0 else {}
        us_map = self._parse_rate_map(str(rl.get("MacLimitUp") or "")) if rl.get("ret") == 0 else {}

        devices: list[RouterDevice] = []
        seen: set[str] = set()
        for idx, item in enumerate(raw_list):
            mac = str(item.get("MACAddress") or "").upper()
            if not mac or mac in seen:
                continue
            seen.add(mac)
            dev_name = str(item.get("DevName") or "").strip()
            host_name = str(item.get("HostName") or "").strip()
            name = dev_name if (dev_name and dev_name.lower() != "unknown") else (host_name or "Unnamed Device")
            access = str(item.get("AccessType") or "")
            conn = "LAN" if access.lower() == "ethernet" else (f"Wi-Fi {access}" if access else "")
            devices.append(
                RouterDevice(
                    index=idx,
                    name=name,
                    mac=mac,
                    ip=str(item.get("IPAddress") or "-"),
                    max_ds_kbps=ds_map.get(mac.lower(), 0),
                    max_us_kbps=us_map.get(mac.lower(), 0),
                    is_blocked=(mac in blocked_macs),
                    conn_type=conn,
                )
            )
        for bmac in sorted(blocked_macs - seen):
            devices.append(
                RouterDevice(
                    index=len(devices), name="Blocked Device (Offline)", mac=bmac, ip="-",
                    max_ds_kbps=ds_map.get(bmac.lower(), 0), max_us_kbps=us_map.get(bmac.lower(), 0),
                    is_blocked=True, conn_type="Offline",
                )
            )
        if not devices and topo.get("ret") != 0:
            raise SessionLostError(f"Router did not return a device list (ret={topo.get('ret')}, http={topo.get('_http')})")
        return devices

    # ---- block / unblock ----

    def block_mac(self, mac: str) -> tuple[bool, str]:
        """Block on BOTH the Wi-Fi list (Wlan Black Mac) and the wired/IPv4 MAC filter."""
        mac_up = mac.upper().strip()
        ok_l, msg_l = self._step(lambda: self._block_wlan(mac_up))
        ok_w, msg_w = self._step(lambda: self._block_wired(mac_up))
        # The modem's MAC lists cut 5 GHz clients but do not stop 2.4 GHz ones, so also squeeze the
        # device to a trickle with the QoS rate limit (which does work on both bands).
        ok_t, msg_t = self._step(lambda: self._throttle(mac_up))
        if ok_l or ok_w or ok_t:
            head = "Blocked" if ok_l and ok_w and ok_t else "Only partly blocked (it may still have internet):"
            return True, (
                f"{head} {mac_up}  [Wi-Fi list: {'OK' if ok_l else 'failed'}, LAN filter: {'OK' if ok_w else 'failed'}, "
                f"throttle {self.BLOCK_KBPS} Kbps: {'OK' if ok_t else 'failed (' + msg_t + ')'}]"
            )
        return False, f"{msg_l} | {msg_w} | {msg_t}"

    @staticmethod
    def _step(work) -> tuple[bool, str]:
        """One of several steps: a dropped connection fails this step only, so the result tells what was really done."""
        try:
            return work()
        except SessionLostError:
            raise
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"

    def _throttle(self, mac_up: str) -> tuple[bool, str]:
        rl = self.get_ratelimit()
        if rl.get("ret") == 0:
            rates = [self._parse_rate_map(str(rl.get(k) or "")).get(mac_up.lower(), 0) for k in ("MacLimitDown", "MacLimitUp")]
            if self.BLOCK_KBPS not in rates:  # else it is our own throttle already
                if any(rates):
                    self.limits_before_block[mac_up] = rates
                else:
                    self.limits_before_block.pop(mac_up, None)
        return self.set_speed_limit_mac(mac_up, self.BLOCK_KBPS, self.BLOCK_KBPS)

    def _unthrottle(self, mac_up: str) -> tuple[bool, str]:
        """Remove the block throttle, but keep or put back a speed limit the user set on purpose."""
        rl = self.get_ratelimit()
        if rl.get("ret") != 0:
            return False, "speed-limit settings unreadable"
        rates = [self._parse_rate_map(str(rl.get(k) or "")).get(mac_up.lower()) for k in ("MacLimitDown", "MacLimitUp")]
        ok, msg = True, ""
        if self.BLOCK_KBPS in rates:
            down, up = self.limits_before_block.get(mac_up, [0, 0])
            ok, msg = self.set_speed_limit_mac(mac_up, down, up)
        if ok:
            self.limits_before_block.pop(mac_up, None)
        return ok, msg

    def unblock_mac(self, mac: str) -> tuple[bool, str]:
        mac_up = mac.upper().strip()
        ok_l, msg_l = self._step(lambda: self._unblock_wlan(mac_up))
        ok_w, msg_w = self._step(lambda: self._unblock_wired(mac_up))
        ok_t, _ = self._step(lambda: self._unthrottle(mac_up))
        if ok_l and ok_w and ok_t:
            return True, f"Unblocked {mac_up}"
        return False, f"{msg_l} | {msg_w}" + ("" if ok_t else " | could not remove the block throttle")

    # ---- Wi-Fi level list (modem UI: Basic Setup > WLAN > Wlan Black Mac). Here mode 1 = blacklist, 2 = whitelist ----

    def get_wlan_filter(self) -> dict[str, Any]:
        return self._post_json({"cmdType": "GET_MAP_MAC_FILTER"})

    @staticmethod
    def _wlan_blocked_set(wf: dict[str, Any]) -> set[str]:
        out: set[str] = set()
        if wf.get("ret") == 0 and _truthy(wf.get("MACFEnable")) and wf.get("macFiterMode", 1) != 2:
            for item in wf.get("mapmacLists") or []:
                m = str(item.get("MAC") or item.get("MACAddress") or "").upper()
                if m and _truthy(item.get("Enable", True)):
                    out.add(m)
        return out

    def _block_wlan(self, mac_up: str) -> tuple[bool, str]:
        wf = self.get_wlan_filter()
        if wf.get("ret") != 0:
            return False, f"Wi-Fi list unreadable (ret={wf.get('ret')}, http={wf.get('_http')})"
        if wf.get("macFiterMode") == 2 and _truthy(wf.get("MACFEnable")):
            return False, "Wi-Fi MAC list is in Whitelist mode; switch to Blacklist in the modem first"
        if mac_up in self._wlan_blocked_set(wf):
            return True, "already in Wi-Fi block list"
        # Black list mode first, then the switch: a stored white list switched on would drop every Wi-Fi device, this PC too.
        if wf.get("macFiterMode") != 1:
            r = self._post_json({"cmdType": "SET_MAP_MAC_FILTER_MODE", "macFiterMode": 1})
            if r.get("ret") != 0:
                return False, f"Could not set the Wi-Fi MAC list to Blacklist (ret={r.get('ret')})"
        if not _truthy(wf.get("MACFEnable")):
            r = self._post_json({"cmdType": "SET_MAP_MAC_FILTER_ENABLE", "MACFEnable": True})
            if r.get("ret") != 0:
                return False, f"Could not enable Wi-Fi MAC list (ret={r.get('ret')})"
        res = self._post_json({"cmdType": "ADD_MAP_MAC_FILTER", "MAC": mac_up, "macFiterMode": 1})
        if mac_up in self._wlan_blocked_set(self.get_wlan_filter()):
            return True, "added to Wi-Fi block list"
        return False, f"Wi-Fi list did not save {mac_up} (ret={res.get('ret')})"

    def _unblock_wlan(self, mac_up: str) -> tuple[bool, str]:
        wf = self.get_wlan_filter()
        if wf.get("ret") != 0:
            return False, f"Wi-Fi list unreadable (ret={wf.get('ret')}, http={wf.get('_http')})"
        if wf.get("macFiterMode") == 2:
            return True, "Wi-Fi list is a Whitelist, left alone"  # removing it there would lock the device out
        idx = None
        for item in wf.get("mapmacLists") or []:
            if str(item.get("MAC") or item.get("MACAddress") or "").upper() == mac_up:
                idx = item.get("index")
                break
        if idx is None:
            return True, "not in Wi-Fi list"
        res = self._post_json({"cmdType": "DEL_MAP_MAC_FILTER", "index": idx, "macFiterMode": 1})
        still = {str(i.get("MAC") or "").upper() for i in (self.get_wlan_filter().get("mapmacLists") or [])}
        if mac_up in still:
            return False, f"Wi-Fi list did not remove {mac_up} (ret={res.get('ret')})"
        return True, "removed from Wi-Fi list"

    # ---- wired / IPv4 MAC filter ----

    def _block_wired(self, mac: str) -> tuple[bool, str]:
        mac_up = mac.upper().strip()
        mf = self.get_mac_filter()
        if mf.get("ret") != 0:
            return False, f"Could not read MAC filter settings (ret={mf.get('ret')}, http={mf.get('_http')})."
        mode = mf.get("macFiterMode", 2)
        if mode == 1:
            return False, "Router MAC Filter is in Whitelist mode; switch it to Blacklist in the router first."
        if mac_up in self._blocked_set(mf):
            return True, f"{mac_up} is already blocked."
        if mode != 2:
            r = self._post_json({"cmdType": "SET_MAC_FILTER_MODE", "macFiterMode": 2})
            if r.get("ret") != 0:
                return False, f"Could not switch MAC filter to Blacklist (ret={r.get('ret')})."
            mode = 2
        if not _truthy(mf.get("MACFEnable")):
            en = self._post_json({"cmdType": "SET_MAC_FILTER_ENABLE", "MACFEnable": True})
            if en.get("ret") != 0:
                return False, f"Failed to enable MAC Filter (ret={en.get('ret')})."
        res = self._post_json({"cmdType": "ADD_MAC_FILTER", "Enable": True, "MAC": mac_up, "macFiterMode": mode})
        v = self.get_mac_filter()
        if mac_up in self._blocked_set(v):
            return True, f"Blocked {mac_up}"
        return False, f"Router did not save the block for {mac_up} (ret={res.get('ret')})."

    def _unblock_wired(self, mac: str) -> tuple[bool, str]:
        mac_up = mac.upper().strip()
        mf = self.get_mac_filter()
        if mf.get("ret") != 0:
            return False, f"Could not read MAC filter settings (ret={mf.get('ret')}, http={mf.get('_http')})."
        mode = mf.get("macFiterMode", 2)
        if mode == 1:
            return True, "LAN filter is a Whitelist, left alone"
        target_index: Optional[int] = None
        for item in mf.get("macBlackLists") or []:
            if str(item.get("MAC") or item.get("MACAddress") or "").upper() == mac_up:
                target_index = item.get("index")
                break
        if target_index is None:
            return True, f"{mac_up} is already unblocked."
        res = self._post_json({"cmdType": "DEL_MAC_FILTER", "index": target_index, "macFiterMode": mode})
        v = self.get_mac_filter()
        if mac_up in {str(i.get("MAC") or "").upper() for i in (v.get("macBlackLists") or [])}:
            return False, f"Router did not remove {mac_up} from the block list (ret={res.get('ret')})."
        return True, f"Unblocked {mac_up}"

    # ---- speed limit (per MAC, Kbps, up and down separately; max 5 rules per direction) ----

    def set_speed_limit_mac(self, mac: str, dl_kbps: int, ul_kbps: int) -> tuple[bool, str]:
        mac_l = mac.lower().strip()
        rl = self.get_ratelimit()
        if rl.get("ret") != 0:
            return False, f"Could not read speed-limit settings (ret={rl.get('ret')}, http={rl.get('_http')})."

        if not _truthy(rl.get("Enable")) and (dl_kbps > 0 or ul_kbps > 0):
            r = self._post_json({"CmdType": "SET_RATELIMIT_ENABLE", "Enable": True})
            if r.get("ret") != 0:
                return False, f"Could not enable Ratelimit (ret={r.get('ret')})."

        for direction, key_mode, key_mac, want in (
            (2, "ModeDown", "MacLimitDown", int(dl_kbps)),
            (1, "ModeUp", "MacLimitUp", int(ul_kbps)),
        ):
            rates = self._parse_rate_map(str(rl.get(key_mac) or ""))
            if want > 0:
                if str(rl.get(key_mode)) != "2":
                    r = self._post_json({"CmdType": "SET_RATELIMIT_TYPE", "ratelimitDirection": direction, "Mode": 2})
                    if r.get("ret") != 0:
                        return False, f"Could not switch limit mode to MAC (ret={r.get('ret')})."
                    rates = {}
                if mac_l not in rates and len(rates) >= 5:
                    return False, "Router allows at most 5 speed-limit rules per direction; remove one first."
                rates[mac_l] = want
            else:
                rates.pop(mac_l, None)
            if want <= 0 and str(rl.get(key_mode)) != "2":
                continue
            table = ",".join(f"{k}/{v}" for k, v in rates.items())
            r = self._post_json({"CmdType": "SET_RATELIMIT", "ratelimitDirection": direction, "Mode": 2, "mac": table})
            if r.get("ret") != 0:
                return False, f"Router rejected the speed limit (ret={r.get('ret')}, http={r.get('_http')})."

        v = self.get_ratelimit()
        v_down = self._parse_rate_map(str(v.get("MacLimitDown") or ""))
        v_up = self._parse_rate_map(str(v.get("MacLimitUp") or ""))
        if dl_kbps > 0 and mac_l not in v_down:
            return False, f"Router did not save the speed limit for {mac.upper()}."
        if dl_kbps <= 0 and ul_kbps <= 0 and (mac_l in v_down or mac_l in v_up):
            return False, f"Router did not remove the speed limit for {mac.upper()}."
        return True, (f"Set {dl_kbps} Kbps limit on {mac.upper()}" if dl_kbps > 0 else f"Removed speed limit on {mac.upper()}")
