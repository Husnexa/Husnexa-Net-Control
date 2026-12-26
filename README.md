# Husnexa Net Control

Windows desktop app to see who is on your network and to **block** or **speed-limit** any device from your
FiberHome (StormFiber) modem. Built with Python and customtkinter. Crafted by M. Husnan.

![Router Control](docs/screenshots/router-control.png)

![Net Control demo](docs/screenshots/demo.gif)

*(All names, MACs and IPs in the screenshots are made-up demo data.)*

## Download

Get **`HusnexaNetControl.exe`** from the [latest release](https://github.com/Husnexa/Husnexa-Net-Control/releases/latest) and run it. No install and no Python needed
(Windows 10 / 11).

Windows SmartScreen may say "Windows protected your PC" because the file is not code-signed: click **More info → Run anyway**.
If you prefer, [run it from source](#run-from-source) instead.

**Quick start:** open *Router Control*, keep `http://192.168.100.1`, enter the modem **admin** username and password,
press **Login & Load** (tick **Remember password** to type it only once), then use **Block** or **Speed Limit** on any device.

## Android app

The phone version lives in its own repository: **[Husnexa-Net-Control-Android](https://github.com/Husnexa/Husnexa-Net-Control-Android)**.
Download the apk from its [latest release](https://github.com/Husnexa/Husnexa-Net-Control-Android/releases/latest).

## Features

- **Router Control** – log in to the modem, see every device with its real name, and per device:
  - **Block / Unblock** (works on both 2.4 GHz and 5 GHz Wi-Fi)
  - **Speed Limit** (Mbps) and **Reset Speed**
  - **Remember password** (optional, encrypted by Windows)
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
- **Updates** – the app checks this repository's latest release a few seconds after it starts and
  every 6 hours while it runs. When a newer version exists, a green bar over every page says so (**Update now** / **Later**) and Windows shows a message: click **Update now**, confirm, and the app downloads the new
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

Phones use a **different private MAC for each Wi-Fi name**, so the app remembers the last MACs a device name was seen
with. A name is no proof, so before it blocks or limits those other MACs too, it lists them and asks. Two devices with
the same name that are online together are never treated as one.

Block = Wi-Fi black MAC list + LAN MAC filter + a very small speed limit (8 Kbps). The MAC lists cut 5 GHz clients,
the speed limit covers 2.4 GHz clients, where the lists are not enforced by this firmware.

When one of the three parts fails, the card says **PARTLY BLOCKED**: the device may still have internet on 2.4 GHz.
Unblock puts back the speed limit the device had before.

Notes:
- The modem keeps at most **5 speed-limit rules per direction** (a block uses one per MAC).
- Log in with the modem's **admin** account. The router at 192.168.1.1 cannot block or
  limit, so the app does not log in to it.
- The app logs out by itself after 10 minutes in the tray, because the modem allows only one login at a time.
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

The modem password is sent only to your own modem. It is saved only when you tick **Remember password**: Windows encrypts it for your
Windows account (`modem_login.dat`), and removing the tick deletes it. Everything the app saves is in `%LOCALAPPDATA%\HusnexaNetControl`: `settings.json` (theme, remembered device names /
MACs, speed limits to put back), `devices_config.json` (your nicknames and trust flags), `oui_cache.json` (device makers)
and `router.log`, a debug log without passwords, keys and session ids. Versions up to 1.2.0 kept the nicknames in
`%LOCALAPPDATA%\StormFiberNetControl`; they are copied over at the first start and you can delete that folder.

The app talks to the internet for three things: the update check (one request to the GitHub API), the ping to `8.8.8.8` on
the Live Speed page, and the maker of an unknown device: `api.macvendors.com` gets the first three bytes
of its MAC, which name the maker and not the device.

Use it only on a network you own or administer.

## Publishing a new version (for the maintainer)

1. Change `APP_VERSION` in `updater.py` (for example `1.3.0`), build the exe, and test it.
2. Create a GitHub Release whose tag is `v` + that number (`v1.3.0`) and attach the exe named exactly
   `HusnexaNetControl.exe`. Installed copies offer the update by themselves.
3. Copies older than v1.1.0 have no update button, so users of those download the new exe once by hand.

## Support

Questions, problems or ideas: email **[support@husnexa.pk](mailto:support@husnexa.pk)** or [open an issue](https://github.com/Husnexa/Husnexa-Net-Control/issues).

Website: **[husnexa.pk/apps/net-control](https://husnexa.pk/apps/net-control/)**

## License

[MIT](LICENSE) © M. Husnan
