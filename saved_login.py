"""The modem login kept by "Remember password": encrypted by Windows (DPAPI) for this Windows user.

The file is useless on another PC or for another Windows user. Nothing is written unless the box is ticked.
"""

from __future__ import annotations

import ctypes
import json
import os
from ctypes import wintypes
from typing import Optional

_NO_UI = 1  # CRYPTPROTECT_UI_FORBIDDEN


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(name: str, raw: bytes) -> bytes:
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buf = ctypes.create_string_buffer(raw, len(raw))
    src, out = _Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), _Blob()
    if not getattr(crypt32, name)(ctypes.byref(src), None, None, None, None, _NO_UI, ctypes.byref(out)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel32.LocalFree(out.data)


def _path() -> str:
    folder = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "HusnexaNetControl")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "modem_login.dat")


def save(url: str, user: str, password: str) -> bool:
    try:
        blob = _dpapi("CryptProtectData", json.dumps([url, user, password]).encode("utf-8"))
        tmp = _path() + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write(blob)
        os.replace(tmp, _path())
        return True
    except Exception:
        return False


def load() -> Optional[tuple[str, str, str]]:
    """(address, username, password), or None when nothing is saved or this Windows user cannot read it."""
    try:
        with open(_path(), "rb") as fh:
            url, user, password = json.loads(_dpapi("CryptUnprotectData", fh.read()))
        return str(url), str(user), str(password)
    except Exception:
        return None


def forget() -> bool:
    try:
        os.remove(_path())
    except FileNotFoundError:
        pass
    except OSError:
        return False
    return True
