"""Which other MACs may belong to a device: a phone has one private MAC per Wi-Fi name. Same rules as the Android app."""

from __future__ import annotations

from typing import Any, Iterable

KEEP = 4  # a phone needs two (2.4 and 5 GHz); more is history
_GENERIC = {"", "-", "unknown", "unnamed device", "blocked device (offline)"}


def name_key(name: str) -> str:
    key = (name or "").strip().lower()
    return "" if key in _GENERIC else key


def extras(dev: Any, listed: Iterable[Any], known: dict[str, list[str]], is_this_pc: bool) -> list[str]:
    """Remembered MACs of `dev` besides its own.

    Names are not unique, so nothing is returned when another device with the same name is on the list now (it could
    be this PC), and never a MAC that is listed under its own row."""
    key = name_key(dev.name)
    if not key or is_this_pc:
        return []
    own = dev.mac.upper()
    others = [d for d in listed if d.mac.upper() != own and d.conn_type != "Offline"]
    if any(name_key(d.name) == key for d in others):
        return []
    taken = {d.mac.upper() for d in others} | {own}
    return [m for m in dict.fromkeys(x.upper() for x in known.get(key, [])) if m not in taken]


def remember(known: dict[str, list[str]], listed: Iterable[Any]) -> bool:
    """Adds what is on the list now. A MAC belongs to one name, each name keeps its newest KEEP MACs. True when changed."""
    before = {k: list(v) for k, v in known.items()}
    online = [d for d in listed if d.conn_type != "Offline" and name_key(d.name)]
    names = [name_key(d.name) for d in online]
    shared = {n for n in names if names.count(n) > 1}  # connected at once = two devices, not one with two MACs
    for n in shared:
        known.pop(n, None)
    for dev in online:
        key, mac = name_key(dev.name), dev.mac.upper()
        if key in shared:
            continue
        for macs in known.values():
            while mac in macs:
                macs.remove(mac)
        known.setdefault(key, []).append(mac)
    for key in list(known):
        known[key] = known[key][-KEEP:]
        if not known[key]:
            del known[key]
    return known != before
