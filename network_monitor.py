"""Network interface, speed, and latency monitoring utilities for Windows."""

from __future__ import annotations

import ipaddress
import re
import socket
import subprocess
import time
from dataclasses import dataclass
from typing import Optional

import psutil

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


@dataclass
class NetworkInfo:
    """Active network interface details."""

    interface_name: str
    local_ip: str
    netmask: str
    subnet_cidr: str
    gateway_ip: str
    mac_address: str


def _run_silent(cmd: list[str], timeout: float = 3.0) -> str:
    """Run a subprocess on Windows without flashing a console window."""
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        return res.stdout or ""
    except Exception:
        return ""


def get_default_gateway() -> str:
    """Return the IPv4 default gateway address on Windows, or empty string."""
    out = _run_silent(["route", "print", "0.0.0.0"], timeout=3.0)
    # Match lines like: 0.0.0.0          0.0.0.0    192.168.100.1   192.168.100.12     35
    match = re.search(
        r"^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+(\d+\.\d+\.\d+\.\d+)\s+(\d+\.\d+\.\d+\.\d+)",
        out,
        re.MULTILINE,
    )
    if match:
        return match.group(1)

    # Fallback: parse ipconfig
    ip_out = _run_silent(["ipconfig"], timeout=3.0)
    for m in re.finditer(r"Default Gateway[^\d]*(\d+\.\d+\.\d+\.\d+)", ip_out):
        return m.group(1)
    return ""


def get_active_network_info() -> Optional[NetworkInfo]:
    """Detect the primary active IPv4 network interface."""
    gateway_ip = get_default_gateway()
    stats = psutil.net_if_stats()
    addrs = psutil.net_if_addrs()

    # Determine which local IP routes to the internet/gateway
    preferred_ip = ""
    try:
        target = gateway_ip if gateway_ip else "8.8.8.8"
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((target, 80))
            preferred_ip = s.getsockname()[0]
    except Exception:
        preferred_ip = ""

    best: Optional[NetworkInfo] = None

    for iface, addr_list in addrs.items():
        st = stats.get(iface)
        if not st or not st.isup:
            continue

        ipv4_addr = ""
        netmask = ""
        mac = ""
        for addr in addr_list:
            if addr.family == socket.AF_INET and not addr.address.startswith("127."):
                ipv4_addr = addr.address
                netmask = addr.netmask or "255.255.255.0"
            elif getattr(psutil, "AF_LINK", None) and addr.family == psutil.AF_LINK:
                mac = addr.address.replace("-", ":").upper()

        if not ipv4_addr:
            continue

        try:
            network = ipaddress.IPv4Network(f"{ipv4_addr}/{netmask}", strict=False)
            cidr = str(network)
        except Exception:
            cidr = f"{ipv4_addr}/24"

        info = NetworkInfo(
            interface_name=iface,
            local_ip=ipv4_addr,
            netmask=netmask,
            subnet_cidr=cidr,
            gateway_ip=gateway_ip,
            mac_address=mac,
        )

        if preferred_ip and ipv4_addr == preferred_ip:
            return info
        if best is None:
            best = info

    return best


def ping_host(host: str, timeout_ms: int = 900) -> Optional[float]:
    """Ping a host once and return latency in ms, or None if unreachable."""
    if not host:
        return None
    out = _run_silent(["ping", "-n", "1", "-w", str(timeout_ms), host], timeout=(timeout_ms / 1000.0) + 1.5)
    if not out:
        return None
    if "TTL=" not in out.upper():
        return None
    m = re.search(r"time[=<]\s*(\d+(?:\.\d+)?)\s*ms", out, re.IGNORECASE)
    if m:
        val = float(m.group(1))
        return 1.0 if "<1" in m.group(0) and val == 1.0 else val
    return 1.0


class SpeedTracker:
    """Tracks real-time download/upload rates and session totals."""

    def __init__(self, interface_name: Optional[str] = None) -> None:
        self.interface_name = interface_name
        self._last_time = time.monotonic()
        rx, tx = self._read_counters()
        self._start_rx = rx
        self._start_tx = tx
        self._last_rx = rx
        self._last_tx = tx

    def set_interface(self, interface_name: Optional[str]) -> None:
        """Follow a switch between Wi-Fi and cable; the session total goes on."""
        if interface_name == self.interface_name:
            return
        used_rx, used_tx = self._last_rx - self._start_rx, self._last_tx - self._start_tx
        self.interface_name = interface_name
        self._last_rx, self._last_tx = self._read_counters()
        self._start_rx, self._start_tx = self._last_rx - used_rx, self._last_tx - used_tx

    def _read_counters(self) -> tuple[int, int]:
        if self.interface_name:
            per_nic = psutil.net_io_counters(pernic=True)
            if self.interface_name in per_nic:
                c = per_nic[self.interface_name]
                return c.bytes_recv, c.bytes_sent
        c = psutil.net_io_counters()
        return c.bytes_recv, c.bytes_sent

    def sample(self) -> dict[str, float]:
        """Return current download/upload bytes/sec and session totals in bytes."""
        now = time.monotonic()
        dt = max(now - self._last_time, 0.05)
        rx, tx = self._read_counters()

        dl_bps = max(0.0, (rx - self._last_rx) / dt)
        ul_bps = max(0.0, (tx - self._last_tx) / dt)

        self._last_time = now
        self._last_rx = rx
        self._last_tx = tx

        return {
            "dl_bps": dl_bps,
            "ul_bps": ul_bps,
            "session_rx": max(0, rx - self._start_rx),
            "session_tx": max(0, tx - self._start_tx),
        }


def format_speed(bps: float) -> str:
    """Format bytes per second into human-readable speed (Mbps / KB/s)."""
    bits_per_sec = bps * 8.0
    if bits_per_sec >= 1_000_000:
        return f"{bits_per_sec / 1_000_000:.2f} Mbps"
    if bits_per_sec >= 1_000:
        return f"{bits_per_sec / 1_000:.0f} Kbps"
    return f"{bits_per_sec:.0f} bps"


def format_bytes(num_bytes: float) -> str:
    """Format byte count into B, KB, MB, GB."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num_bytes) < 1024.0:
            return f"{num_bytes:.1f} {unit}" if unit != "B" else f"{int(num_bytes)} B"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} PB"
