# Husnexa Net Control

Windows desktop app to see who is on your network and to **block** or **speed-limit** any device from your
FiberHome (StormFiber) modem. Built with Python and customtkinter. Crafted by M.Husnan.

![Router Control](docs/screenshots/router-control.png)

*(All names, MACs and IPs in the screenshots are made-up demo data.)*

## Download

Get **`HusnexaNetControl.exe`** from the [latest release](../../releases/latest) and run it. No install and no Python needed
(Windows 10 / 11).

Windows SmartScreen may say "Windows protected your PC" because the file is not code-signed: click **More info → Run anyway**.
If you prefer, [run it from source](#run-from-source) instead.

**Quick start:** open *Router Control*, keep `http://192.168.100.1`, enter the modem **admin** username and password,
press **Login & Load**, then use **Block** or **Speed Limit** on any device.

## Android app

The same modem control for your phone. Get **`HusnexaNetControl.apk`** from the [latest release](../../releases/latest),
open it on the phone and allow "install unknown apps" for the app you opened it from (Android asks once).
Android 8.0 or newer. The file is signed with the maintainer's own key (certificate name `M.Husnan`), not by Google Play.

- **Router** – log in to the modem (`http://192.168.100.1`, admin account) and use five sections:
  **Devices** (names, Block, Speed Limit), **Wi-Fi** (change name and password, switch 2.4 / 5 GHz on or off),
  **Speed test** (the modem's own internet line), **Parental** (schedules with allowed times and devices) and
  **Modem** (restart, change the modem login password).
- **Devices**, **Speed**, **Apps** and **Settings** tabs for the phone's own network view.
- **Updates** – the app checks this repository's latest release; the update is downloaded, checked (address, size and
  SHA-256) and handed to Android's installer.
- The modem allows one login at a time: press **Logout** when you are done. Changing the Wi-Fi password or restarting the
  modem disconnects your phone for a while.

The source is in [`android/`](android). Build it with JDK 17 and the Android SDK:

```powershell
cd android
.\gradlew.bat testDebugUnitTest assembleRelease
```

A release build needs your own `android/keystore.properties` and keystore (both are git-ignored and never committed).

## Features

- **Router Control** – log in to the modem, see every device with its real name, and per device:
  - **Block / Unblock** (works on both 2.4 GHz and 5 GHz Wi-Fi)
  - **Speed Limit** (Mbps) and **Reset Speed**
  - **Logout** (the modem allows only one login at a time; the app also logs out when it closes)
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
4. The Android app uses the same release: set `versionName` in `android/app/build.gradle.kts` to the tag without the `v`,
   raise `versionCode`, build and attach the apk named exactly `HusnexaNetControl.apk` to the same release.

## License

[MIT](LICENSE) © M.Husnan
