# Husnexa Net Control

Windows desktop app to see who is on your network and to **block** or **speed-limit** any device from your
FiberHome (StormFiber) modem. Built with Python and customtkinter. Crafted by M.Husnan.

![Router Control](docs/screenshots/router-control.png)

![Net Control demo](docs/screenshots/demo.gif)

*(All names, MACs and IPs in the screenshots are made-up demo data.)*

## Download

Get **`HusnexaNetControl.exe`** from the [latest release](../../releases/latest) and run it. No install and no Python needed
(Windows 10 / 11).

Windows SmartScreen may say "Windows protected your PC" because the file is not code-signed: click **More info → Run anyway**.
If you prefer, [run it from source](#run-from-source) instead.

**Quick start:** open *Router Control*, keep `http://192.168.100.1`, enter the modem **admin** username and password,
press **Login & Load**, then use **Block** or **Speed Limit** on any device.

## Android app

The phone version lives in its own repository: **[Husnexa-Net-Control-Android](https://github.com/Husnexa/Husnexa-Net-Control-Android)**.
Download the apk from its [latest release](https://github.com/Husnexa/Husnexa-Net-Control-Android/releases/latest).

## Features

- **Router Control** – log in to the modem, see every device with its real name, and per device:
  - **Block / Unblock** (works on both 2.4 GHz and 5 GHz Wi-Fi)
  - **Speed Limit** (Mbps) and **Reset Speed**
  - **Logout** (the modem allows only one login at a time; the app also logs out when it closes)
- **More modem tools** (FiberHome modem only; after login a bar shows *Devices / Wi-Fi / Speed test / Parental / Modem*):
  - **Wi-Fi** – change the name and the password of the 2.4 GHz and 5 GHz networks, switch each band on or off
    (the app reads the change back from the modem to confirm it)
  - **Speed test** – measures the modem's own internet line (download and upload)
  - **Parental control** – schedules with allowed times and days, add or remove devices, master switch
  - **Modem** – restart the modem and change its admin login password
- **Connected Devices** – network scan with names, MAC, vendor, nicknames and trust flags
- **Live Speed & Stats** – real-time traffic graph and ping
- **PC Apps & Hotspot** – apps running on this PC and hotspot info
- **Themes** – Dark, Light, Ocean, Purple (remembered between runs)
- System tray icon, optional "Start with Windows"
- **Updates** – the app checks this repository's latest release a few seconds after it starts. When a newer version
  exists, the sidebar button turns green ("Update to vX.Y.Z"): click it, confirm, and the app downloads the new
  `.exe`, verifies it (address, size and SHA-256 checksum) and restarts itself. You can also press
  "Check for updates" at any time.

## Screenshots

| Wi-Fi | Speed test |
|---|---|
| ![Wi-Fi](docs/screenshots/modem-wifi.png) | ![Speed test](docs/screenshots/modem-speedtest.png) |

| Parental control | Modem |
|---|---|
| ![Parental control](docs/screenshots/modem-parental.png) | ![Modem](docs/screenshots/modem-modem.png) |

| Connected Devices | Live Speed & Stats |
|---|---|
| ![Connected Devices](docs/screenshots/connected-devices.png) | ![Live Speed](docs/screenshots/live-speed.png) |

| PC Apps & Hotspot | Light theme |
|---|---|
| ![PC Apps](docs/screenshots/pc-apps.png) | ![Light theme](docs/screenshots/theme-light.png) |

| Ocean theme | Purple theme |
|---|---|
| ![Ocean theme](docs/screenshots/theme-ocean.png) | ![Purple theme](docs/screenshots/theme-purple.png) |

## How blocking works (FiberHome SR1041E modem, `http://192.168.100.1`)

Phones usually connect to the modem's Wi-Fi, and Android uses a **different private MAC for each Wi-Fi name**, so the
app remembers every MAC a device was seen with and applies Block / Speed Limit to all of them.

Block = Wi-Fi black MAC list + LAN MAC filter + a very small speed limit (8 Kbps). The MAC lists cut 5 GHz clients,
the speed limit covers 2.4 GHz clients, where the lists are not enforced by this firmware.

Notes:
- The modem keeps at most **5 speed-limit rules per direction** (a block uses one per MAC).
- Log in with the modem's **admin** account. A limited account (for example `user` on the 192.168.1.1 router) can read
  the device list but cannot block or limit.
- For devices with a private MAC, set the phone's Wi-Fi privacy option to "Use device MAC" so the MAC does not change.

## Run from source

```powershell
pip install -r requirements.txt
python app.py
```

## Build the .exe

```powershell
python -m PyInstaller --noconfirm --clean HusnexaNetControl.spec
```

The result is `dist\HusnexaNetControl.exe`.

## Re-create the screenshots

```powershell
python tools/make_screenshots.py
```

It runs the app with fake demo data and a temporary settings folder, so nothing real is shown or changed.
`python tools/make_modem_screenshots.py` does the same for the modem tool pictures, using a fake modem.

## Tests

```powershell
python -m unittest discover -s tests
```

The tests talk to a fake modem on `127.0.0.1` (`tests/fake_modem.py`), never to your real one.

## Privacy

Passwords are only typed into the app's login box and sent to your own router. Nothing is stored. Settings
(theme, remembered device names / MACs) live in `%LOCALAPPDATA%\HusnexaNetControl\settings.json`, and a debug log
with passwords and session ids redacted is written to `router_debug.log` in the same folder.

The update check is one anonymous HTTPS request to the GitHub API for this repository's latest release. Nothing about
you, your PC or your network is sent.

Use it only on a network you own or administer.

## Publishing a new version (for the maintainer)

1. Change `APP_VERSION` in `updater.py` (for example `1.2.0`), build the exe, and test it.
2. Create a GitHub Release whose tag is `v` + that number (`v1.2.0`) and attach the exe named exactly
   `HusnexaNetControl.exe`. Installed copies offer the update by themselves.
3. Copies older than v1.1.0 have no update button, so users of those download the new exe once by hand.
## Support

Questions, problems or ideas: email **[support@husnexa.pk](mailto:support@husnexa.pk)** or [open an issue](https://github.com/Husnexa/Husnexa-Net-Control/issues).

## License

[MIT](LICENSE) © M.Husnan
