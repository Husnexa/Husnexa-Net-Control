"""A stand-in for the FiberHome modem: same JSON commands, same HMAC rule, made-up data, test password only.

Used by the tests and by tools/make_screenshots.py. Run it alone to try the app without a modem:
    python tests/fake_modem.py            (serves http://127.0.0.1:8080, user admin, password test1234)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import modem_crypto  # noqa: E402

UUID = "fakeuuid1234567890"
ACS_RANDOM = "VAf8XIVE3jdDEL2E2HVFd5dI5zVEA"


class FakeModem:
    def __init__(self, password: str = "test1234", port: int = 0) -> None:
        self.password = password
        self.key = modem_crypto.passphrase(ACS_RANDOM) or ""
        self.wlan = {"SSID1": ["Home-2G", "oldpass2G!"], "SSID5": ["Home-5G", "oldpass5G!"]}
        self.radio_on = True
        self.last_wlan: Optional[dict[str, Any]] = None
        self.rebooted = False
        self.logged = False
        self.parental_on = False
        self.next_id = 0
        self.temps: list[dict[str, Any]] = []
        self.macs: list[dict[str, Any]] = []
        self.speed_polls = 0
        self.commands: list[str] = []
        self.delay: dict[str, float] = {}  # command -> seconds it takes
        self.single_login = False
        self.active = self.max_active = 0  # requests handled at the same moment
        self._count = threading.Lock()
        self.lan_filter: dict[str, Any] = {"MACFEnable": False, "macFiterMode": 2, "macBlackLists": []}
        self.wifi_filter: dict[str, Any] = {"MACFEnable": False, "macFiterMode": 1, "mapmacLists": []}
        self.rates: dict[str, Any] = {"Enable": False, "ModeDown": 0, "ModeUp": 0, "MacLimitDown": "", "MacLimitUp": ""}
        self.rates_unreadable = False
        self.devices = [
            {"DevName": "Test-Laptop", "MACAddress": "AA:BB:CC:00:00:01", "IPAddress": "192.168.100.11", "AccessType": "5G"},
            {"DevName": "unknown", "HostName": "tv-livingroom", "MACAddress": "AA:BB:CC:00:00:02", "IPAddress": "192.168.100.12", "AccessType": "2.4G"},
            {"DevName": "Guest-Phone", "MACAddress": "AA:BB:CC:00:00:03", "IPAddress": "192.168.100.13", "AccessType": "5G"},
            {"DevName": "Desktop-PC", "MACAddress": "AA:BB:CC:00:00:04", "IPAddress": "192.168.100.14", "AccessType": "ethernet"},
        ]
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:  # silence
                pass

            def do_POST(self) -> None:  # noqa: N802
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                req = json.loads(raw)
                cmd = req.get("cmdType") or req.get("CmdType")
                with outer._count:
                    outer.commands.append(cmd)
                    outer.active += 1
                    outer.max_active = max(outer.max_active, outer.active)
                time.sleep(outer.delay.get(cmd, 0))
                try:
                    self.answer(cmd, req, raw)
                finally:
                    with outer._count:
                        outer.active -= 1

            def answer(self, cmd: str, req: dict[str, Any], raw: bytes) -> None:
                if cmd != "SET_WEB_LOGIN":
                    want = hmac.new(UUID.encode(), raw, hashlib.sha256).hexdigest()
                    if self.headers.get("X-XSRF-TOKEN") != want or not outer.logged:
                        self.send_response(403)
                        self.end_headers()
                        return
                body = json.dumps(outer.handle(cmd, req)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    # ---- the commands ----

    def handle(self, cmd: str, r: dict[str, Any]) -> dict[str, Any]:  # noqa: C901
        ok: dict[str, Any] = {"ret": 0}
        if cmd == "SET_WEB_LOGIN":
            if r.get("password") != hmac.new(b"fiberhome", self.password.encode(), hashlib.sha256).hexdigest():
                return {"ret": 1, "errCode": 1}
            if self.single_login and self.logged:
                return {"ret": 1, "errCode": 3, "waitTime": 300}
            self.logged = True
            return {**ok, "uuid": UUID}
        if cmd == "SET_WEB_LOGOUT":
            self.logged = False
            return ok
        if cmd == "GET_WEB_INIT_CFG":
            return {**ok, "acsRandom": ACS_RANDOM}
        if cmd == "GET_WLAN":
            w = self.wlan.get(r.get("ssidIndex", ""))
            if not w:
                return {"ret": -1}
            return {**ok, "SSID": w[0], "Enable": True, "noHiddenSSID": True, "Isolation": False, "Standard": "bgn", "shortGI": 4,
                    "RadioEnabled": self.radio_on, "BeaconType": "11i", "WPAEncryptionModes": "AESEncryption",
                    "KeyPassphrase": modem_crypto.encrypt(w[1], self.key)}
        if cmd == "SET_WLAN":
            w = self.wlan.get(r.get("ssidIndex", ""))
            kind = r.get("setType")
            if not w:
                return {"ret": -1}
            if kind == "OnlyEnabled":
                self.radio_on = bool(r["RadioEnabled"])
                return ok
            self.last_wlan = r
            if kind == "Basic":
                w[0] = r["SSID"]
                return ok
            if kind == "Security":
                plain = modem_crypto.decrypt(r["KeyPassphrase"], self.key)
                if plain is None:
                    return {"ret": -1}
                w[1] = plain
                return ok
            return {"ret": -1}
        if cmd == "SET_WEB_ACCOUNT_PASSWORD":
            if modem_crypto.decrypt(r["oldPassword"], self.key) != self.password:
                return {"ret": -2}
            self.password = modem_crypto.decrypt(r["newPassword"], self.key) or self.password
            self.logged = False
            return ok
        if cmd == "reboot":
            self.rebooted = True
            self.logged = False
            return ok
        if cmd == "GET_PARENTAL_CONTROLS":
            return {**ok, "enable": self.parental_on, "host_data": [],
                    "mac_lists": [{"index": m["index"], "MACAddress": m["mac"], "Description": m["desc"], "TemplateInst": m["tmpl"]} for m in self.macs],
                    "temp_lists": [{"index": t["index"], "Name": t["name"],
                                    "Duration": [{"index": d["index"], "StartTime": d["start"], "EndTime": d["end"], "RepeatDay": d["days"]} for d in t["times"]]}
                                   for t in self.temps]}
        if cmd == "SET_PARENTAL_CONTROLS_ENABLE":
            self.parental_on = bool(r.get("ParctlEnable"))
            return ok
        if cmd == "ADD_PARENTAL_CONTROLS_TEMP":
            self.next_id += 1
            self.temps.append({"index": self.next_id, "name": r["Name"], "times": []})
            return {**ok, "index": self.next_id}
        if cmd == "DEL_PARENTAL_CONTROLS_TEMP":
            self.temps = [t for t in self.temps if t["index"] != r["index"]]
            self.macs = [m for m in self.macs if m["tmpl"] != r["index"]]
            return ok
        if cmd == "ADD_PARENTAL_CONTROLS_DURATION":
            self.next_id += 1
            next(t for t in self.temps if t["index"] == r["tindex"])["times"].append(
                {"index": self.next_id, "start": r["StartTime"], "end": r["EndTime"], "days": r["RepeatDay"]})
            return ok
        if cmd == "DEL_PARENTAL_CONTROLS_DURATION":
            t = next(t for t in self.temps if t["index"] == r["tindex"])
            t["times"] = [d for d in t["times"] if d["index"] != r["index"]]
            return ok
        if cmd == "ADD_PARENTAL_CONTROLS_MAC":
            self.next_id += 1
            self.macs.append({"index": self.next_id, "mac": r["MACAddress"], "tmpl": r["TemplateInst"], "desc": r["Description"]})
            return ok
        if cmd == "DEL_PARENTAL_CONTROLS_MAC":
            self.macs = [m for m in self.macs if m["index"] != r["index"]]
            return ok
        if cmd == "TRIGER_SPEEDTESR":
            self.speed_polls = 0
            return ok
        if cmd == "GET_SPEEDTEST_RESULT":
            self.speed_polls += 1
            up = r.get("direction") == "up"
            done = self.speed_polls >= 2
            return {**ok, "speedvalue": "20.50" if up else "91.25", "progress": 5 if done else 2,
                    "speedaverage": ("19.80" if up else "90.10") if done else ""}
        if cmd == "GET_DEVICES_TOPO":
            return {**ok, "lanDeviceLists": self.devices}
        for name, table, rows in (("MAC_FILTER", self.lan_filter, "macBlackLists"), ("MAP_MAC_FILTER", self.wifi_filter, "mapmacLists")):
            if cmd == "GET_" + name:
                return {**ok, **table}
            if cmd == f"SET_{name}_ENABLE":
                table["MACFEnable"] = r["MACFEnable"]
                return ok
            if cmd == f"SET_{name}_MODE":
                table["macFiterMode"] = r["macFiterMode"]
                return ok
            if cmd == "ADD_" + name:
                self.next_id += 1
                table[rows].append({"index": self.next_id, "MAC": r["MAC"], "Enable": True})
                return ok
            if cmd == "DEL_" + name:
                table[rows] = [i for i in table[rows] if i["index"] != r["index"]]
                return ok
        if cmd == "GET_RATELMIT":
            return {"ret": -1} if self.rates_unreadable else {**ok, **self.rates}
        if cmd == "SET_RATELIMIT_ENABLE":
            self.rates["Enable"] = r["Enable"]
            return ok
        if cmd == "SET_RATELIMIT_TYPE":
            self.rates["ModeDown" if r["ratelimitDirection"] == 2 else "ModeUp"] = r["Mode"]
            return ok
        if cmd == "SET_RATELIMIT":
            self.rates["MacLimitDown" if r["ratelimitDirection"] == 2 else "MacLimitUp"] = r["mac"]
            return ok
        return {"ret": -1}


if __name__ == "__main__":
    m = FakeModem(port=int(sys.argv[1]) if len(sys.argv) > 1 else 8080)
    print(f"fake modem on {m.url}  (admin / test1234). Ctrl+C to stop.")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        m.stop()
