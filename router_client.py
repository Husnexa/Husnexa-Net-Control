"""Router JSONAPI/AJAX clients for StormFiber (192.168.1.1) and FiberHome SR1041E (192.168.100.1)."""

from __future__ import annotations

import hashlib
import hmac
import http.cookiejar
import json
import os
import random
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Optional

from modem_tools import ModemToolsMixin

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

_LOG_PATH = os.path.join(
    os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "HusnexaNetControl", "router_debug.log"
)
_SENSITIVE_KEYS = {"loginpd", "password", "sessionid"}


def _debug_log(line: str) -> None:
    """Append a line to router_debug.log (never raises, keeps file small)."""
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
    return {k: ("***" if k in _SENSITIVE_KEYS else v) for k, v in d.items()}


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


class StormFiberMainClient:
    """Client for StormFiber main gateway (`http://192.168.1.1/cgi-bin/ajax`)."""

    def __init__(self, base_url: str = "http://192.168.1.1") -> None:
        self.base_url = base_url.rstrip("/")
        self.logged_in: bool = False
        self.username: str = ""
        self._password: str = ""
        self._cj = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self._cj))
        self._aes_js: Optional[str] = None
        self.login_level: int = 0

    def _ajax_get(self, method: str, params: Optional[dict[str, Any]] = None, _retry: bool = True) -> dict[str, Any]:
        q: dict[str, Any] = dict(params or {})
        q["ajaxmethod"] = method
        q["_"] = f"{random.random():.16f}"
        url = f"{self.base_url}/cgi-bin/ajax?{urllib.parse.urlencode(q)}"
        req = urllib.request.Request(url, method="GET")
        with self._opener.open(req, timeout=5.0) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            data = _parse_body(raw)
        if method.startswith(("set_", "do_")) or "mac_filter" in method or "qos" in method:
            _debug_log(f"GET {method} {_redact(params or {})} -> {raw[:1500]}")
        if _retry and data.get("session_valid") == 0 and method not in ("get_login_user", "get_refresh_sessionid"):
            if self._session_alive():
                # Still logged in, but the router refuses this page for this account.
                data["_denied"] = True
                return data
            if self.username and self._password:
                ok, _ = self.login(self.username, self._password)
                if ok:
                    return self._ajax_get(method, params, _retry=False)
        return data

    def _session_alive(self) -> bool:
        """True if our login is still valid (so a session_valid=0 elsewhere means 'not allowed')."""
        try:
            return self._ajax_get("get_login_user", _retry=False).get("session_valid") != 0
        except Exception:
            return False

    def _denied_msg(self) -> str:
        return (
            f"Router refused this: account '{self.username}' (level {self.login_level or '?'}) has no "
            "permission for MAC filter / speed limit. Log in with the router's ADMIN account instead."
        )

    def _ajax_post(self, method: str, data: dict[str, Any], _retry: bool = True) -> dict[str, Any]:
        if method != "do_login":
            sess = self._ajax_get("get_refresh_sessionid")
        else:
            sess = self._ajax_get("get_refresh_sessionid", _retry=False)
        payload = dict(data)
        payload["sessionid"] = sess.get("sessionid", "")
        payload["ajaxmethod"] = method
        payload["_"] = f"{random.random():.16f}"
        encoded = urllib.parse.urlencode(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/cgi-bin/ajax",
            data=encoded,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Origin": self.base_url,
                "Referer": f"{self.base_url}/new_ui/main_new_ui.html",
                "X-Requested-With": "XMLHttpRequest",
            },
            method="POST",
        )
        with self._opener.open(req, timeout=5.0) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            res = _parse_body(raw)
        _debug_log(f"POST {method} {_redact(data)} -> {raw[:1500]}")
        if _retry and method != "do_login" and res.get("session_valid") == 0:
            if self._session_alive():
                res["_denied"] = True
                return res
            if self.username and self._password:
                ok, _ = self.login(self.username, self._password)
                if ok:
                    return self._ajax_post(method, data, _retry=False)
        return res

    def _encrypt_password(self, password: str, acs_json_str: str) -> str:
        if not self._aes_js:
            with self._opener.open(f"{self.base_url}/js/aes.js", timeout=5.0) as resp:
                self._aes_js = resp.read().decode("utf-8", errors="ignore")

        pw_json = json.dumps(password)
        stub = f"""
var _orig_write = process.stdout.write.bind(process.stdout);
var window = global;
var navigator = {{ userAgent: "Mozilla/5.0" }};
var document = {{ write: function(){{}}, getElementById: function(){{ return {{}}; }} }};
var setInterval = function(){{ return 0; }};
var XHR = {{ get: function(m, d, cb){{ if(m === "get_acs_random" && cb) cb({acs_json_str}); }} }};
var $ = function(x){{
    if (typeof x === 'function') {{ try {{ x(); }} catch(e){{}} }}
    return {{ ready:function(fn){{ if(typeof fn === 'function') fn(); }}, attr:function(){{}}, val:function(){{}}, html:function(){{}} }};
}};
"""
        fd, tmp_path = tempfile.mkstemp(suffix=".js")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(
                    stub
                    + "\n"
                    + self._aes_js
                    + f"\n_orig_write(fhencrypt({pw_json}));\nprocess.exit(0);\n"
                )
            res = subprocess.run(
                ["node", tmp_path],
                capture_output=True,
                text=True,
                timeout=6,
                creationflags=CREATE_NO_WINDOW,
            )
            enc = res.stdout.strip()
            if not enc:
                raise RuntimeError(res.stderr.strip() or "Password encryption failed")
            return enc
        finally:
            try:
                os.remove(tmp_path)
            except Exception:
                pass

    def login(self, username: str, password: str) -> tuple[bool, str]:
        """Authenticate with StormFiber 192.168.1.1 gateway."""
        try:
            acs_url = f"{self.base_url}/cgi-bin/ajax?ajaxmethod=get_acs_random&_={random.random():.16f}"
            with self._opener.open(acs_url, timeout=4.0) as resp:
                acs_json_str = resp.read().decode("utf-8", errors="ignore").strip()

            enc_pw = self._encrypt_password(password, acs_json_str)
            res = self._ajax_post(
                "do_login",
                {"username": username, "loginpd": enc_pw, "port": 0},
            )
        except urllib.error.URLError as exc:
            return False, f"Router unreachable: {exc.reason}"
        except Exception as exc:
            return False, f"Login error: {exc}"

        lr = res.get("login_result")
        if lr == 0:
            self.logged_in = True
            self.username = username
            self._password = password
            try:
                self.login_level = int(self._ajax_get("get_login_user", _retry=False).get("login_user") or 0)
            except Exception:
                self.login_level = 0
            return True, "Logged in to StormFiber 192.168.1.1"
        if lr == 1:
            return False, (
                "Router says another login is already active (a browser tab, or a session this app left "
                "open). Log out there; if you just closed it, wait ~5 minutes for the router to free it, then retry."
            )
        if lr == 2:
            return False, "Too many failed login attempts — wait 1 minute and try again."
        return False, f"Login failed (code={lr}) — check username/password."

    def logout(self) -> None:
        """Release the router's single login session (the router UI does the same on logout)."""
        if not self.logged_in:
            return
        try:
            who = {4: "superadmin", 2: "admin"}.get(self.login_level, "common")
            self._ajax_post("do_logout", {"username": who}, _retry=False)
        except Exception:
            pass
        self.logged_in = False

    @staticmethod
    def _parse_qos_map(raw_str: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for part in (raw_str or "").split(","):
            part = part.strip()
            if "/" not in part:
                continue
            key, val = part.split("/", 1)
            key = key.strip().upper()
            try:
                out[key] = int(float(val.strip()))
            except ValueError:
                pass
        return out

    def get_devices(self) -> list[RouterDevice]:
        """Fetch connected devices, MAC blacklist, and QoS speed limits."""
        lan_res = self._ajax_get("get_lan_status")
        mac_res = self._ajax_get("get_ipv4_mac_filter_info")
        qos_res = self._ajax_get("get_qoslimit_info")

        blocked_macs: set[str] = set()
        mf_info = mac_res.get("ipv4_mac_filter_info") or mac_res
        mf_enable = str(mf_info.get("MACFEnable", mf_info.get("ipv4_mac_filter_enable", "0")))
        mf_mode = str(mf_info.get("MACFMode", mf_info.get("ipv4_mac_filter_mode", "black"))).lower()
        if mf_enable in ("1", "true", "True") and mf_mode in ("black", "0"):
            for item in mf_info.get("mac_filter_data") or mf_info.get("data") or []:
                m = str(item.get("MAC") or item.get("MACAddress") or "").upper()
                if m and str(item.get("Enable", "1")) in ("1", "true", "True"):
                    blocked_macs.add(m)

        ds_mac_map = self._parse_qos_map(str(qos_res.get("downMac") or ""))
        us_mac_map = self._parse_qos_map(str(qos_res.get("upMac") or ""))
        ds_ip_map = self._parse_qos_map(str(qos_res.get("downIp") or ""))
        us_ip_map = self._parse_qos_map(str(qos_res.get("upIp") or ""))

        devices: list[RouterDevice] = []
        raw_list = (lan_res.get("lan_status") or {}).get("data") or []
        seen_macs: set[str] = set()

        for idx, item in enumerate(raw_list):
            ip = str(item.get("IPAddress") or "").strip()
            mac = str(item.get("MACAddress") or "").upper().strip()
            if not ip or not mac:
                continue
            seen_macs.add(mac)
            host = str(item.get("HostName") or "").strip()
            if not host or host.lower() in ("unknown", "*"):
                host = "Unnamed Device"
            l2 = str(item.get("Layer2Interface") or "")
            conn_type = "Wi-Fi" if "WLAN" in l2 else ("LAN" if "Ethernet" in l2 else "")
            ds = ds_mac_map.get(mac, ds_ip_map.get(ip, 0))
            us = us_mac_map.get(mac, us_ip_map.get(ip, 0))
            devices.append(
                RouterDevice(
                    index=idx,
                    name=host,
                    mac=mac,
                    ip=ip,
                    max_ds_kbps=ds,
                    max_us_kbps=us,
                    is_blocked=(mac in blocked_macs),
                    conn_type=conn_type,
                )
            )

        # Also include blocked MACs that are currently disconnected so user can Unblock them!
        for bmac in sorted(blocked_macs - seen_macs):
            devices.append(
                RouterDevice(
                    index=len(devices),
                    name="Blocked Device (Offline)",
                    mac=bmac,
                    ip="-",
                    max_ds_kbps=ds_mac_map.get(bmac, 0),
                    max_us_kbps=us_mac_map.get(bmac, 0),
                    is_blocked=True,
                    conn_type="Offline",
                )
            )
        return devices

    def block_mac(self, mac: str) -> tuple[bool, str]:
        """Add MAC to 192.168.1.1 Blacklist."""
        mac_up = mac.upper().strip()
        mf = self._ajax_get("get_ipv4_mac_filter_info")
        if mf.get("_denied"):
            return False, self._denied_msg()
        mf_info = mf.get("ipv4_mac_filter_info") or mf
        mode = str(mf_info.get("MACFMode", mf_info.get("ipv4_mac_filter_mode", "black"))).lower()
        enable = str(mf_info.get("MACFEnable", mf_info.get("ipv4_mac_filter_enable", "0")))

        if mode in ("white", "1"):
            return False, "Router MAC Filter is in Whitelist mode; switch to Blacklist in router first."

        if enable not in ("1", "true", "True"):
            en_res = self._ajax_post(
                "set_ipv4_mac_filter_info",
                {"action": "enable", "ipv4_mac_filter_enable": "1", "ipv4_mac_filter_mode": "black"},
            )
            if isinstance(en_res, dict) and en_res.get("success") in ("false", False):
                return False, f"Could not enable MAC filter: {en_res}"

        # Check if MAC already exists in mac_filter_data
        rows = mf_info.get("mac_filter_data") or mf_info.get("data") or []
        for item in rows:
            if str(item.get("MAC") or "").upper() == mac_up:
                if str(item.get("Enable", "1")) in ("1", "true", "True"):
                    return True, f"{mac_up} is already blocked."
                idx = item.get("ipv4_mac_filter_index", item.get("index"))
                self._ajax_post(
                    "set_ipv4_mac_filter_info",
                    {
                        "action": "edit",
                        "ipv4_mac_filter_index": str(idx),
                        "MAC": mac_up,
                        "TimeStart": "00:00",
                        "TimeStop": "23:59",
                        "Enable": "1",
                    },
                )
                return True, f"Blocked {mac_up}"

        used: set[int] = set()
        for pos, item in enumerate(rows, start=1):
            try:
                used.add(int(item.get("ipv4_mac_filter_index", item.get("index", pos))))
            except (TypeError, ValueError):
                used.add(pos)
        try:
            max_n = int(mf_info.get("maxnum") or 0) or 64
        except (TypeError, ValueError):
            max_n = 64
        free_idx = next((i for i in range(1, max_n + 1) if i not in used), len(used) + 1)

        add_res = self._ajax_post(
            "set_ipv4_mac_filter_info",
            {
                "action": "add",
                "MACFMode": "black",
                "mac": mac_up,
                "index": str(free_idx),
                "ipv4_mac_filter_index": str(free_idx),
                "MAC": mac_up,
                "TimeStart": "00:00",
                "TimeStop": "23:59",
                "Enable": "1",
            },
        )
        # Verify the router actually saved the rule
        verify = self._ajax_get("get_ipv4_mac_filter_info")
        v_info = verify.get("ipv4_mac_filter_info") or verify
        v_rows = v_info.get("mac_filter_data") or v_info.get("data") or []
        saved = any(str(r.get("MAC") or "").upper() == mac_up for r in v_rows)
        if not saved:
            return False, f"Router did not save block for {mac_up} (account '{self.username}' may lack permission; resp={add_res})"
        return True, f"Blocked {mac_up}"

    def unblock_mac(self, mac: str) -> tuple[bool, str]:
        """Remove MAC from 192.168.1.1 Blacklist."""
        mac_up = mac.upper().strip()
        mf = self._ajax_get("get_ipv4_mac_filter_info")
        if mf.get("_denied"):
            return False, self._denied_msg()
        mf_info = mf.get("ipv4_mac_filter_info") or mf
        rows = mf_info.get("mac_filter_data") or mf_info.get("data") or []
        target_idx = None
        for i, item in enumerate(rows):
            if str(item.get("MAC") or item.get("MACAddress") or "").upper() == mac_up:
                target_idx = item.get("ipv4_mac_filter_index", item.get("index", i))
                break
        if target_idx is None:
            return True, f"{mac_up} is already unblocked."
        del_res = self._ajax_post(
            "set_ipv4_mac_filter_info",
            {
                "action": "delete",
                "MACFMode": "black",
                "index": str(target_idx),
                "ipv4_mac_filter_index": str(target_idx),
            },
        )
        if isinstance(del_res, dict) and del_res.get("success") in ("false", False):
            return False, f"Unblock failed: {del_res}"
        verify = self._ajax_get("get_ipv4_mac_filter_info")
        v_info = verify.get("ipv4_mac_filter_info") or verify
        v_rows = v_info.get("mac_filter_data") or v_info.get("data") or []
        if any(str(r.get("MAC") or r.get("MACAddress") or "").upper() == mac_up for r in v_rows):
            return False, f"Router did not remove {mac_up} from block list (resp={del_res})"
        return True, f"Unblocked {mac_up}"

    def set_speed_limit_mac(self, mac: str, dl_kbps: int, ul_kbps: int) -> tuple[bool, str]:
        """Set MAC-based download/upload speed limit in Kbps (0 = remove limit)."""
        mac_up = mac.upper().strip()
        qos = self._ajax_get("get_qoslimit_info")
        if qos.get("_denied"):
            return False, self._denied_msg()

        if str(qos.get("Enable", "0")) not in ("1", "true", "True") and (dl_kbps > 0 or ul_kbps > 0):
            r_en = self._ajax_post("set_qoslimit_info", {"action": "enable", "X_FH_RateLimitEnable": "1"})
            if isinstance(r_en, dict) and r_en.get("success") in ("false", False):
                return False, f"Could not enable QoS limit: {r_en}"

        if str(qos.get("modeDown", "0")) != "2" and dl_kbps > 0:
            self._ajax_post("set_qoslimit_info", {"action": "down_mode_change", "X_FH_DownMode": "2"})
        if str(qos.get("modeUp", "0")) != "2" and ul_kbps > 0:
            self._ajax_post("set_qoslimit_info", {"action": "up_mode_change", "X_FH_UpMode": "2"})

        down_map = self._parse_qos_map(str(qos.get("downMac") or ""))
        up_map = self._parse_qos_map(str(qos.get("upMac") or ""))

        if dl_kbps > 0:
            down_map[mac_up] = int(dl_kbps)
        else:
            down_map.pop(mac_up, None)

        if ul_kbps > 0:
            up_map[mac_up] = int(ul_kbps)
        else:
            up_map.pop(mac_up, None)

        down_table = ",".join(f"{k}/{v}" for k, v in down_map.items())
        up_table = ",".join(f"{k}/{v}" for k, v in up_map.items())

        r1 = self._ajax_post("set_qoslimit_info", {"action": "down_mac", "tabledata": down_table})
        r2 = self._ajax_post("set_qoslimit_info", {"action": "up_mac", "tabledata": up_table})
        verify_q = self._ajax_get("get_qoslimit_info")
        v_down = self._parse_qos_map(str(verify_q.get("downMac") or ""))
        if dl_kbps > 0 and mac_up not in v_down:
            return False, f"Router did not save speed limit for {mac_up} (account '{self.username}' may lack permission; resp={r1})"
        return True, (f"Set {dl_kbps} Kbps limit on {mac_up}" if dl_kbps > 0 else f"Removed speed limit on {mac_up}")


class FiberHomeClient(ModemToolsMixin):
    """Client for FiberHome SR1041E (`/cgi-bin/JSONAPI`). Wi-Fi, speed test, parental control and restart
    come from ModemToolsMixin (modem_tools.py)."""

    BLOCK_KBPS = 8  # speed a "blocked" device is squeezed to (the MAC lists only cut 5 GHz clients)

    def __init__(self, base_url: str = "http://192.168.100.1") -> None:
        self.base_url = base_url.rstrip("/")
        self.uuid: str = "qwertyuiopasdfghjklzxcvbnm"
        self.logged_in: bool = False
        self.username: str = ""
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
            return {"ret": -1, "_http": exc.code}
        res = _parse_body(raw)
        if cmd != "SET_WEB_LOGIN" and (not cmd.startswith("GET_") or "MAC_FILTER" in cmd or "RATE" in cmd):
            _debug_log(f"FH {cmd} {_redact({k: v for k, v in payload.items() if k not in ('cmdType', 'CmdType')})} -> {raw[:900]}")
        return res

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
        _debug_log(f"FH login failed: { {k: v for k, v in data.items() if k not in ('uuid',)} }")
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

    def logout(self) -> None:
        """Release the modem's login session (same command the web UI sends)."""
        if not self.logged_in:
            return
        try:
            self._post_json({"cmdType": "SET_WEB_LOGOUT"})
        except Exception:
            pass
        self.logged_in = False

    # ---- MAC filter (modem UI: Security > MAC Filtering). macFiterMode: 2 = blacklist, 1 = whitelist ----

    def get_mac_filter(self) -> dict[str, Any]:
        return self._post_json({"cmdType": "GET_MAC_FILTER"})

    @staticmethod
    def _blocked_set(mf: dict[str, Any]) -> set[str]:
        out: set[str] = set()
        if mf.get("ret") == 0 and mf.get("MACFEnable") and mf.get("macFiterMode", 2) != 1:
            for item in mf.get("macBlackLists") or []:
                m = str(item.get("MAC") or item.get("MACAddress") or "").upper()
                if m and item.get("Enable", True):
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
            if not mac:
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
            raise RuntimeError(f"Router did not return a device list (ret={topo.get('ret')}, http={topo.get('_http')})")
        return devices

    # ---- block / unblock ----

    def block_mac(self, mac: str) -> tuple[bool, str]:
        """Block on BOTH the Wi-Fi list (Wlan Black Mac) and the wired/IPv4 MAC filter."""
        mac_up = mac.upper().strip()
        ok_l, msg_l = self._block_wlan(mac_up)
        ok_w, msg_w = self._block_wired(mac_up)
        # The modem's MAC lists cut 5 GHz clients but do not stop 2.4 GHz ones, so also squeeze the
        # device to a trickle with the QoS rate limit (which does work on both bands).
        try:
            ok_t, msg_t = self.set_speed_limit_mac(mac_up, self.BLOCK_KBPS, self.BLOCK_KBPS)
        except Exception as exc:
            ok_t, msg_t = False, f"{type(exc).__name__}: {exc}"
        if ok_l or ok_w or ok_t:
            return True, (
                f"Blocked {mac_up}  [Wi-Fi list: {'OK' if ok_l else 'failed'}, LAN filter: {'OK' if ok_w else 'failed'}, "
                f"throttle {self.BLOCK_KBPS} Kbps: {'OK' if ok_t else 'failed (' + msg_t + ')'}]"
            )
        return False, f"{msg_l} | {msg_w} | {msg_t}"

    def unblock_mac(self, mac: str) -> tuple[bool, str]:
        mac_up = mac.upper().strip()
        ok_l, msg_l = self._unblock_wlan(mac_up)
        ok_w, msg_w = self._unblock_wired(mac_up)
        # remove the block throttle (but keep a speed limit the user set on purpose)
        ok_t = True
        try:
            rl = self.get_ratelimit()
            mac_l = mac_up.lower()
            rates = (self._parse_rate_map(str(rl.get("MacLimitDown") or "")).get(mac_l),
                     self._parse_rate_map(str(rl.get("MacLimitUp") or "")).get(mac_l))
            if self.BLOCK_KBPS in rates:
                ok_t, _ = self.set_speed_limit_mac(mac_up, 0, 0)
        except Exception:
            ok_t = False
        if ok_l and ok_w and ok_t:
            return True, f"Unblocked {mac_up}"
        return False, f"{msg_l} | {msg_w}" + ("" if ok_t else " | could not remove the block throttle")

    # ---- Wi-Fi level list (modem UI: Basic Setup > WLAN > Wlan Black Mac). Here mode 1 = blacklist, 2 = whitelist ----

    def get_wlan_filter(self) -> dict[str, Any]:
        return self._post_json({"cmdType": "GET_MAP_MAC_FILTER"})

    @staticmethod
    def _wlan_blocked_set(wf: dict[str, Any]) -> set[str]:
        out: set[str] = set()
        if wf.get("ret") == 0 and wf.get("MACFEnable") not in (False, 0, "0", None, "false") and wf.get("macFiterMode", 1) != 2:
            for item in wf.get("mapmacLists") or []:
                m = str(item.get("MAC") or item.get("MACAddress") or "").upper()
                if m and item.get("Enable", True) not in (False, 0, "0"):
                    out.add(m)
        return out

    def _block_wlan(self, mac_up: str) -> tuple[bool, str]:
        wf = self.get_wlan_filter()
        if wf.get("ret") != 0:
            return False, f"Wi-Fi list unreadable (ret={wf.get('ret')}, http={wf.get('_http')})"
        if wf.get("macFiterMode") == 2 and wf.get("MACFEnable") not in (False, 0, "0", None):
            return False, "Wi-Fi MAC list is in Whitelist mode; switch to Blacklist in the modem first"
        if mac_up in self._wlan_blocked_set(wf):
            return True, "already in Wi-Fi block list"
        if wf.get("MACFEnable") in (False, 0, "0", None, "false"):
            r = self._post_json({"cmdType": "SET_MAP_MAC_FILTER_ENABLE", "MACFEnable": True})
            if r.get("ret") != 0:
                return False, f"Could not enable Wi-Fi MAC list (ret={r.get('ret')})"
            wf = self.get_wlan_filter()
        if wf.get("macFiterMode") != 1:
            self._post_json({"cmdType": "SET_MAP_MAC_FILTER_MODE", "macFiterMode": 1})
        res = self._post_json({"cmdType": "ADD_MAP_MAC_FILTER", "MAC": mac_up, "macFiterMode": 1})
        if mac_up in self._wlan_blocked_set(self.get_wlan_filter()):
            return True, "added to Wi-Fi block list"
        return False, f"Wi-Fi list did not save {mac_up} (ret={res.get('ret')})"

    def _unblock_wlan(self, mac_up: str) -> tuple[bool, str]:
        wf = self.get_wlan_filter()
        if wf.get("ret") != 0:
            return False, f"Wi-Fi list unreadable (ret={wf.get('ret')}, http={wf.get('_http')})"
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
        if not mf.get("MACFEnable"):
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

        if not rl.get("Enable") and (dl_kbps > 0 or ul_kbps > 0):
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

    def set_speed_limit(self, device_index: int, dl_kbps: int, ul_kbps: int) -> tuple[bool, str]:  # pragma: no cover
        return False, "Per-device limit needs the device MAC; use set_speed_limit_mac."
