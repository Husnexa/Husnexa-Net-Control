"""In-app update from this project's public GitHub Releases (Crafted by M.Husnan).

The check is one anonymous HTTPS request to the GitHub API. Nothing about the user, the PC or the
network is sent. The download is verified (host, size and SHA-256) before it
replaces the running exe.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional
from urllib.parse import urlparse

APP_VERSION = "1.2.2"  # keep equal to the release tag (without the "v") when you publish a new release
REPO = "Husnexa/Husnexa-Net-Control"
ASSET_NAME = "HusnexaNetControl.exe"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
ALLOWED_HOSTS = (
    "api.github.com",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
)
UPDATE_FAILED_ARG = "--update-failed"  # the app is started with it when the new exe could not be put in place
USER_AGENT = "HusnexaNetControl-updater"


@dataclass
class UpdateInfo:
    version: str  # e.g. "1.0.1"
    notes: str
    url: str
    size: int
    sha256: str  # "" when the release does not report one: then it is not installed


def parse_version(text: str) -> tuple[int, ...]:
    """'v1.2.10' -> (1, 2, 10). Anything that is not a number part is ignored."""
    nums = re.findall(r"\d+", text.split("-")[0])
    return tuple(int(n) for n in nums) or (0,)


def is_newer(latest: str, current: str = APP_VERSION) -> bool:
    a, b = parse_version(latest), parse_version(current)
    width = max(len(a), len(b))
    return a + (0,) * (width - len(a)) > b + (0,) * (width - len(b))


def _host_ok(url: str, hosts: tuple[str, ...], require_https: bool) -> bool:
    parts = urlparse(url)
    if require_https and parts.scheme != "https":
        return False
    return (parts.hostname or "").lower() in hosts


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    """Every address is checked before anything is asked from it."""

    def __init__(self, hosts: tuple[str, ...], require_https: bool) -> None:
        self.hosts, self.require_https = hosts, require_https

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ANN201
        if not _host_ok(newurl, self.hosts, self.require_https):
            raise ValueError(f"Download was redirected to an untrusted address: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, timeout: float, hosts: tuple[str, ...], require_https: bool):
    if not _host_ok(url, hosts, require_https):
        raise ValueError(f"Refusing to use an untrusted address: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    return urllib.request.build_opener(_CheckedRedirect(hosts, require_https)).open(req, timeout=timeout)


def check_for_update(
    api_url: str = API_URL,
    current: str = APP_VERSION,
    timeout: float = 8.0,
    hosts: tuple[str, ...] = ALLOWED_HOSTS,
    require_https: bool = True,
) -> Optional[UpdateInfo]:
    """Return the newer release, or None when this version is the latest. Raises on network errors."""
    with _open(api_url, timeout, hosts, require_https) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    tag = str(data.get("tag_name", ""))
    if not tag or not is_newer(tag, current):
        return None
    for asset in data.get("assets", []):
        if asset.get("name") == ASSET_NAME:
            digest = str(asset.get("digest") or "")
            return UpdateInfo(
                version=tag.lstrip("vV"),
                notes=str(data.get("body") or "").strip(),
                url=str(asset.get("browser_download_url", "")),
                size=int(asset.get("size") or 0),
                sha256=digest.split(":", 1)[1].lower() if digest.lower().startswith("sha256:") else "",
            )
    return None  # a newer tag without our exe attached: nothing to install yet


def can_self_update() -> bool:
    """Only the packaged exe in a folder the user can write to can replace itself."""
    if not getattr(sys, "frozen", False):
        return False
    return folder_writable(os.path.dirname(sys.executable))


def folder_writable(folder: str) -> bool:
    """Really creates a file: os.access says yes even for C:\\Program Files."""
    try:
        fd, path = tempfile.mkstemp(prefix="husnexa_", dir=folder)
        os.close(fd)
        os.remove(path)
        return True
    except OSError:
        return False


def download_update(
    info: UpdateInfo,
    dest: str,
    progress: Optional[Callable[[int, int], None]] = None,
    hosts: tuple[str, ...] = ALLOWED_HOSTS,
    require_https: bool = True,
) -> str:
    """Download to `dest` (a temporary name next to the exe) and verify it. Returns the path."""
    if not info.size or not info.sha256:
        raise ValueError("This release has no size or checksum, so it cannot be verified.")
    sha = hashlib.sha256()
    done = 0
    try:
        with _open(info.url, 30.0, hosts, require_https) as resp, open(dest, "wb") as out:
            total = int(resp.headers.get("Content-Length") or info.size or 0)
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                sha.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if done != info.size:
            raise ValueError(f"Download is incomplete ({done} of {info.size} bytes).")
        if sha.hexdigest() != info.sha256:
            raise ValueError("Download is corrupt: its checksum does not match the release.")
        with open(dest, "rb") as f:
            if f.read(2) != b"MZ":
                raise ValueError("Download is not a Windows program.")
    except Exception:
        try:
            os.remove(dest)
        except OSError:
            pass
        raise
    return dest


def install_and_restart(new_exe: str, target_exe: Optional[str] = None, tries: int = 30) -> None:
    """Start a tiny script that waits for this app to exit, swaps the exe and starts it again.

    The caller must close the app right after this returns."""
    target = target_exe or sys.executable
    script = os.path.join(tempfile.gettempdir(), "husnexa_update.cmd")
    # The paths go in as variables: written into the file, a folder name outside the console code page becomes "?????".
    # ping (by full path) is the wait: `timeout` can be another program that comes first in PATH.
    lines = [
        "@echo off",
        "set PYINSTALLER_RESET_ENVIRONMENT=1",
        "set tries=0",
        ":wait",
        "set /a tries+=1",
        '"%SystemRoot%\\System32\\PING.EXE" -n 2 127.0.0.1 >nul',
        'move /y "%HUSNEXA_NEW%" "%HUSNEXA_TARGET%" >nul 2>&1',
        "if not errorlevel 1 goto done",
        f"if %tries% lss {tries} goto wait",
        'del "%HUSNEXA_NEW%" >nul 2>&1',
        f'start "" "%HUSNEXA_TARGET%" {UPDATE_FAILED_ARG}',
        "goto end",
        ":done",
        'start "" "%HUSNEXA_TARGET%"',
        ":end",
        '(goto) 2>nul & del "%~f0"',
    ]
    with open(script, "w", encoding="ascii", newline="") as f:
        f.write("\r\n".join(lines) + "\r\n")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen(["cmd", "/c", script], creationflags=flags, close_fds=True,
                     env={**os.environ, "HUSNEXA_NEW": new_exe, "HUSNEXA_TARGET": target})
