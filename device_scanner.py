"""Local Wi-Fi/LAN device scanner, MAC vendor lookup, and device profile store."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Callable, Optional

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

BASE_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
    "HusnexaNetControl",
)
os.makedirs(BASE_DIR, exist_ok=True)
CONFIG_PATH = os.path.join(BASE_DIR, "devices_config.json")
OUI_CACHE_PATH = os.path.join(BASE_DIR, "oui_cache.json")
for _path in (CONFIG_PATH, OUI_CACHE_PATH):  # versions up to 1.2.0 kept these two in another folder
    _old = os.path.join(os.path.dirname(BASE_DIR), "StormFiberNetControl", os.path.basename(_path))
    if not os.path.exists(_path) and os.path.exists(_old):
        try:
            shutil.copy2(_old, _path)
        except OSError:
            pass
_vendor_misses: set[str] = set()  # prefixes the online list does not know: not asked again on every scan

# Common OUI prefixes for phones, laptops, and routers (including popular PK brands)
OUI_VENDORS: dict[str, str] = {
    "00:1A:2B": "Ayecom",
    "00:50:56": "VMware",
    "08:00:27": "VirtualBox",
    "00:15:5D": "Hyper-V",
    "D8:BB:C1": "MSI",
    "18:31:BF": "ASUS",
    "B0:6E:BF": "ASUS",
    "3C:7C:3F": "ASUS",
    "54:04:A6": "ASUS",
    "00:E0:4C": "Realtek",
    "70:85:C2": "ASRock",
    "A4:BB:6D": "Dell",
    "F8:B1:56": "Dell",
    "D4:BE:D9": "Dell",
    "D8:9E:F3": "Dell",
    "3C:52:82": "HP",
    "94:57:A5": "HP",
    "48:2A:E3": "Lenovo",
    "8C:16:45": "Lenovo",
    "68:F7:28": "Lenovo",
    "00:1B:21": "Intel",
    "34:13:E8": "Intel",
    "80:86:F2": "Intel",
    "AC:D1:B8": "Intel",
    "DC:A6:32": "Raspberry Pi",
    "B8:27:EB": "Raspberry Pi",
    # Routers / ONTs (StormFiber: Huawei / FiberHome / TP-Link)
    "00:E0:FC": "Huawei",
    "04:F9:38": "Huawei",
    "20:08:ED": "Huawei",
    "24:69:A5": "Huawei",
    "28:6E:D4": "Huawei",
    "48:46:FB": "Huawei",
    "70:72:3C": "Huawei",
    "88:28:B3": "Huawei",
    "AC:85:3D": "Huawei",
    "C8:D1:5E": "Huawei",
    "E0:24:7F": "Huawei",
    "F4:55:9C": "Huawei",
    "00:0A:C2": "FiberHome",
    "24:69:68": "TP-Link",
    "50:C7:BF": "TP-Link",
    "60:E3:27": "TP-Link",
    "98:DA:C4": "TP-Link",
    "B0:95:75": "TP-Link",
    "C0:25:E9": "TP-Link",
    "D8:07:B6": "TP-Link",
    "E8:48:B8": "TP-Link",
    "C8:3A:35": "Tenda",
    "D8:32:14": "Tenda",
    "CC:2D:E0": "MikroTik",
    "4C:5E:0C": "MikroTik",
    # Phones (Apple, Samsung, Xiaomi, Oppo, Vivo, Realme, OnePlus, Infinix, Tecno)
    "00:CD:FE": "Apple",
    "14:7D:DA": "Apple",
    "28:CF:E9": "Apple",
    "3C:22:FB": "Apple",
    "40:CB:C0": "Apple",
    "60:03:08": "Apple",
    "70:56:81": "Apple",
    "88:66:5A": "Apple",
    "A4:83:E7": "Apple",
    "AC:BC:32": "Apple",
    "D0:81:7A": "Apple",
    "F0:18:98": "Apple",
    "00:16:32": "Samsung",
    "08:D4:2B": "Samsung",
    "14:49:E0": "Samsung",
    "24:4B:81": "Samsung",
    "34:23:BA": "Samsung",
    "50:01:BB": "Samsung",
    "6C:F3:73": "Samsung",
    "84:25:DB": "Samsung",
    "98:52:B1": "Samsung",
    "BC:14:85": "Samsung",
    "CC:07:AB": "Samsung",
    "F4:42:8F": "Samsung",
    "04:D1:3A": "Xiaomi",
    "14:F6:5A": "Xiaomi",
    "28:6C:07": "Xiaomi",
    "34:CE:00": "Xiaomi",
    "50:64:2B": "Xiaomi",
    "64:CC:2E": "Xiaomi",
    "7C:1D:D9": "Xiaomi",
    "8C:BE:BE": "Xiaomi",
    "98:FA:E3": "Xiaomi",
    "AC:C1:EE": "Xiaomi",
    "F8:A4:5F": "Xiaomi",
    "2C:5B:B8": "Oppo",
    "A4:3B:FA": "Oppo",
    "E4:47:90": "Oppo",
    "90:17:AC": "Vivo",
    "C8:58:C0": "Vivo",
    "A0:91:A2": "OnePlus",
    "C0:EE:FB": "OnePlus",
    "94:65:2D": "OnePlus",
    "2C:D0:66": "Transsion (Infinix/Tecno)",
    "48:79:4D": "Transsion (Infinix/Tecno)",
    "88:C3:97": "Transsion (Infinix/Tecno)",
    "B4:A5:AC": "Realme",
}


@dataclass
class ConnectedDevice:
    """Represents a device discovered on the local network."""

    ip: str
    mac: str
    hostname: str
    vendor: str
    nickname: str
    role: str  # "Router", "This PC", "Device"
    trust_status: str  # "Trusted", "Unknown", "Blocked-Note"
    is_randomized_mac: bool


def is_randomized_mac(mac: str) -> bool:
    """Check if the MAC address has the locally-administered bit set (common on iOS/Android)."""
    parts = mac.replace("-", ":").split(":")
    if not parts or len(parts[0]) < 2:
        return False
    return parts[0][1].upper() in {"2", "6", "A", "E"}


def _load_json(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_json(path: str, data: dict) -> None:
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass


def lookup_vendor(mac: str, allow_online: bool = True) -> str:
    """Look up manufacturer name from local OUI table, cache, or online OUI API."""
    norm = mac.replace("-", ":").upper()
    prefix = norm[:8]
    if prefix in OUI_VENDORS:
        return OUI_VENDORS[prefix]
    if is_randomized_mac(norm):
        return "Mobile (Private MAC)"

    cache = _load_json(OUI_CACHE_PATH)
    if prefix in cache:
        return str(cache[prefix])

    if allow_online and len(prefix) == 8 and prefix not in _vendor_misses:
        try:
            url = f"https://api.macvendors.com/{prefix}"  # the maker half only, never the full address
            req = urllib.request.Request(url, headers={"User-Agent": "NetControl/1.0"})
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                vendor = resp.read().decode("utf-8", errors="ignore").strip()
                if vendor and "errors" not in vendor.lower() and len(vendor) < 60:
                    cache[prefix] = vendor
                    _save_json(OUI_CACHE_PATH, cache)
                    return vendor
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                _vendor_misses.add(prefix)
        except Exception:
            pass

    return "Unknown Vendor"


def load_device_config() -> dict[str, dict[str, str]]:
    """Load saved nicknames and trust statuses keyed by MAC address."""
    return _load_json(CONFIG_PATH)


def save_device_config(config: dict[str, dict[str, str]]) -> None:
    """Persist device nicknames and trust statuses."""
    _save_json(CONFIG_PATH, config)


def _ping_once(ip: str) -> None:
    """Fast silent ping to populate Windows ARP cache."""
    try:
        subprocess.run(
            ["ping", "-n", "1", "-w", "220", ip],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1.0,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        pass


def _resolve_netbios_name(ip: str) -> str:
    """Query Windows NetBIOS name table (`nbtstat -A`) for a local IP."""
    try:
        res = subprocess.run(
            ["nbtstat", "-A", ip],
            capture_output=True,
            text=True,
            timeout=1.2,
            creationflags=CREATE_NO_WINDOW,
        )
        for line in (res.stdout or "").splitlines():
            m = re.match(r"^\s*([A-Za-z0-9\-_]{1,15})\s+<00>\s+UNIQUE", line)
            if m:
                return m.group(1).strip()
    except Exception:
        pass
    return ""


def _resolve_device_name(ip: str) -> str:
    """Try reverse DNS first, then NetBIOS name."""
    try:
        name, _, _ = socket.gethostbyaddr(ip)
        if name and name != ip:
            return name.split(".")[0]
    except Exception:
        pass
    return _resolve_netbios_name(ip)


def _discover_ssdp_names() -> dict[str, str]:
    """Quick SSDP multicast discovery to grab device server/friendly hints by IP."""
    names: dict[str, str] = {}
    msg = (
        "M-SEARCH * HTTP/1.1\r\n"
        "HOST: 239.255.255.250:1900\r\n"
        "MAN: \"ssdp:discover\"\r\n"
        "MX: 1\r\n"
        "ST: ssdp:all\r\n\r\n"
    ).encode("utf-8")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as s:
            s.settimeout(1.1)
            s.sendto(msg, ("239.255.255.250", 1900))
            while True:
                try:
                    data, addr = s.recvfrom(2048)
                    ip = addr[0]
                    text = data.decode("utf-8", errors="ignore")
                    m = re.search(r"^SERVER:\s*(.+)$", text, re.MULTILINE | re.IGNORECASE)
                    if m and ip not in names:
                        srv = m.group(1).strip().split("/")[0].strip()
                        if srv:
                            names[ip] = srv[:36]
                except socket.timeout:
                    break
                except Exception:
                    break
    except Exception:
        pass
    return names


def _parse_arp_table(network: ipaddress.IPv4Network) -> list[tuple[str, str]]:
    """Read Windows `arp -a` and return (ip, mac) pairs inside `network`."""
    try:
        res = subprocess.run(
            ["arp", "-a"],
            capture_output=True,
            text=True,
            timeout=3.0,
            creationflags=CREATE_NO_WINDOW,
        )
        out = res.stdout or ""
    except Exception:
        return []

    seen: set[str] = set()
    entries: list[tuple[str, str]] = []
    for m in re.finditer(
        r"(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F]{2}(?:-[0-9a-fA-F]{2}){5})\s+(dynamic|static)",
        out,
    ):
        ip_str = m.group(1)
        mac_str = m.group(2).replace("-", ":").upper()
        if mac_str in ("FF:FF:FF:FF:FF:FF", "00:00:00:00:00:00"):
            continue
        try:
            ip_obj = ipaddress.IPv4Address(ip_str)
            if ip_obj not in network or ip_obj.is_multicast:
                continue
            if ip_obj == network.broadcast_address:
                continue
        except Exception:
            continue
        if ip_str not in seen:
            seen.add(ip_str)
            entries.append((ip_str, mac_str))

    return entries


def scan_network(
    subnet_cidr: str,
    local_ip: str,
    local_mac: str,
    gateway_ip: str,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> list[ConnectedDevice]:
    """Ping-sweep the local /24 subnet, read ARP table, and enrich device info."""
    try:
        network = ipaddress.IPv4Network(subnet_cidr, strict=False)
    except Exception:
        network = ipaddress.IPv4Network(f"{local_ip}/24", strict=False)

    if network.num_addresses > 256:  # checked before listing: a 255.0.0.0 mask has 16 million addresses
        network = ipaddress.IPv4Network(f"{local_ip}/24", strict=False)
    hosts = [str(ip) for ip in network.hosts()]

    total = len(hosts)
    done = 0
    with ThreadPoolExecutor(max_workers=64) as pool:
        futures = [pool.submit(_ping_once, ip) for ip in hosts]
        for _ in as_completed(futures):
            done += 1
            if progress_cb and (done % 16 == 0 or done == total):
                progress_cb(done, total)

    arp_entries = _parse_arp_table(network)
    config = load_device_config()

    arp_ips = {ip for ip, _ in arp_entries}
    if local_ip and local_ip not in arp_ips and local_mac:
        arp_entries.append((local_ip, local_mac))

    ssdp_names = _discover_ssdp_names()

    hostnames: dict[str, str] = {}
    vendors: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=16) as pool:
        name_futs = {pool.submit(_resolve_device_name, ip): ip for ip, _ in arp_entries}
        vendor_futs = {pool.submit(lookup_vendor, mac, True): mac for _, mac in arp_entries}
        for fut in as_completed(name_futs):
            ip = name_futs[fut]
            try:
                hostnames[ip] = fut.result()
            except Exception:
                hostnames[ip] = ""
        for fut in as_completed(vendor_futs):
            mac = vendor_futs[fut]
            try:
                vendors[mac] = fut.result()
            except Exception:
                vendors[mac] = "Unknown Vendor"

    devices: list[ConnectedDevice] = []
    for ip, mac in arp_entries:
        role = "Device"
        if ip == gateway_ip:
            role = "Router"
        elif ip == local_ip:
            role = "This PC"

        saved = config.get(mac, {})
        vendor = vendors.get(mac, "Unknown Vendor")
        hostname = hostnames.get(ip, "") or ssdp_names.get(ip, "")
        mac_tail = mac[-5:].replace(":", "")
        default_name = (
            "StormFiber Router"
            if role == "Router"
            else (
                socket.gethostname()
                if role == "This PC"
                else (hostname or f"{vendor} ({mac_tail})")
            )
        )
        nickname = saved.get("nickname", "") or default_name
        trust_status = saved.get(
            "trust",
            "Trusted" if role in ("Router", "This PC") else "Unknown",
        )

        devices.append(
            ConnectedDevice(
                ip=ip,
                mac=mac,
                hostname=hostname or "-",
                vendor=vendor,
                nickname=nickname,
                role=role,
                trust_status=trust_status,
                is_randomized_mac=is_randomized_mac(mac),
            )
        )

    def sort_key(d: ConnectedDevice) -> tuple[int, tuple[int, ...]]:
        rank = 0 if d.role == "Router" else (1 if d.role == "This PC" else 2)
        octets = tuple(int(x) for x in d.ip.split("."))
        return (rank, octets)

    devices.sort(key=sort_key)
    return devices
