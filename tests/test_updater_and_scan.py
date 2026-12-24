"""Update checks (local server only), the replace script, and the scanner's small rules."""

from __future__ import annotations

import hashlib
import ipaddress
import os
import sys
import tempfile
import threading
import time
import unittest

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # never the real settings or log
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402
from unittest import mock  # noqa: E402

import device_scanner  # noqa: E402
import network_monitor  # noqa: E402
import updater  # noqa: E402

EXE = b"MZ" + b"x" * 1000
HOSTS = ("127.0.0.1",)


class UpdaterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.asked: list[str] = []
        test = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a) -> None:  # noqa: ANN002
                pass

            def do_GET(self) -> None:  # noqa: N802
                test.asked.append(self.headers["Host"].split(":")[0] + self.path)
                if self.path == "/away":
                    self.send_response(302)
                    self.send_header("Location", f"http://localhost:{test.port}/evil")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(EXE)))
                self.end_headers()
                self.wfile.write(EXE)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.dir = tempfile.mkdtemp()
        self.dest = os.path.join(self.dir, "new.exe")

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()

    def get(self, path: str = "/a", size: int = len(EXE), sha: str = hashlib.sha256(EXE).hexdigest()) -> str:
        info = updater.UpdateInfo("9.9.9", "", f"http://127.0.0.1:{self.port}{path}", size, sha)
        return updater.download_update(info, self.dest, hosts=HOSTS, require_https=False)

    def test_good_download(self) -> None:
        self.assertEqual(self.dest, self.get())

    def test_wrong_or_missing_checksum_or_size_is_refused(self) -> None:
        for kw in ({"sha": "0" * 64}, {"sha": ""}, {"size": 0}, {"size": 5}):
            with self.assertRaises(ValueError):
                self.get(**kw)
            self.assertFalse(os.path.exists(self.dest))

    def test_redirect_to_another_host_is_refused_before_it_is_asked(self) -> None:
        with self.assertRaises(ValueError):
            self.get("/away")
        self.assertEqual(["127.0.0.1/away"], self.asked)

    def test_versions(self) -> None:
        self.assertTrue(updater.is_newer("v1.10.0", "1.9.9"))
        self.assertFalse(updater.is_newer("v1.2.0", "1.2.0"))

    def test_folder_writable(self) -> None:
        self.assertTrue(updater.folder_writable(self.dir))
        self.assertFalse(updater.folder_writable(os.path.join(self.dir, "missing")))

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_replace_script(self) -> None:
        folder = os.path.join(self.dir, "\u0627\u0631\u062f\u0648 100% folder")  # a name outside the console code page
        os.makedirs(folder)
        target, new, mark = (os.path.join(folder, n) for n in ("app.cmd", "new.cmd", "mark.txt"))

        def run(text: str) -> str:
            if os.path.exists(mark):
                os.remove(mark)
            updater.install_and_restart(new, target, tries=1)
            end = time.time() + 20
            while time.time() < end:
                if os.path.exists(mark):
                    time.sleep(0.2)
                    with open(mark) as f:
                        return f.read().strip()
                time.sleep(0.1)
            self.fail(text)

        for path, word in ((target, "old"), (new, "new")):
            with open(path, "w") as f:
                f.write(f'@echo {word} %1> "%~dp0mark.txt"\n@exit\n')
        self.assertEqual("new", run("the new program did not start"))
        # nothing to move now: the installed one is started and told that the update failed
        self.assertEqual(f"new {updater.UPDATE_FAILED_ARG}", run("the old program did not start again"))


class ScanTest(unittest.TestCase):
    def test_only_the_maker_half_of_a_mac_is_sent_and_misses_are_remembered(self) -> None:
        asked = []

        def gone(req, timeout=0):  # noqa: ANN001, ANN202
            asked.append(req.full_url)
            raise device_scanner.urllib.error.HTTPError(req.full_url, 404, "", None, None)

        with mock.patch.object(device_scanner.urllib.request, "urlopen", gone):
            for _ in range(2):
                self.assertEqual("Unknown Vendor", device_scanner.lookup_vendor("F0:11:22:33:44:55"))
        self.assertEqual(["https://api.macvendors.com/F0:11:22"], asked)

    def test_a_huge_network_is_cut_to_256_addresses(self) -> None:
        pinged = []
        with mock.patch.object(device_scanner, "_ping_once", pinged.append), \
                mock.patch.object(device_scanner, "_parse_arp_table", lambda n: []), \
                mock.patch.object(device_scanner, "_discover_ssdp_names", lambda: {}):
            start = time.time()
            device_scanner.scan_network("10.0.0.0/8", "10.1.2.3", "", "")
        self.assertEqual(254, len(pinged))
        self.assertTrue(all(ipaddress.ip_address(p) in ipaddress.ip_network("10.1.2.0/24") for p in pinged))
        self.assertLess(time.time() - start, 5)

    def test_speed_tracker_follows_the_adapter_and_keeps_the_total(self) -> None:
        t = network_monitor.SpeedTracker("a")
        counters = {"a": (1000, 100), "b": (50, 5)}
        t._read_counters = lambda: counters[t.interface_name]
        t._start_rx = t._start_tx = 0
        t.sample()
        t.set_interface("b")
        counters["b"] = (60, 6)
        s = t.sample()
        self.assertEqual((1010, 101), (s["session_rx"], s["session_tx"]))


if __name__ == "__main__":
    unittest.main()
