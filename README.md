<p align="center">
  <img src="app/webui_static/icon.svg" alt="iOS Backup Machine" width="120" height="120">
</p>

<h1 align="center">iOS Backup Machine</h1>

<p align="center">
  <a href="https://github.com/giovi321/ios-backup-machine/actions/workflows/ci.yml"><img src="https://github.com/giovi321/ios-backup-machine/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/giovi321/ios-backup-machine/actions/workflows/docs.yml"><img src="https://github.com/giovi321/ios-backup-machine/actions/workflows/docs.yml/badge.svg" alt="Docs"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/giovi321/ios-backup-machine" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/version-5.0.3-brightgreen" alt="Version 5.0.3">
  <img src="https://img.shields.io/badge/Python-3.13-blue?logo=python&logoColor=white" alt="Python 3.13">
</p>

<p align="center">
  <a href="https://img.shields.io/badge/Board-Radxa%20Zero%203W-lightgrey.svg"><img src="https://img.shields.io/badge/Board-Radxa%20Zero%203W-lightgrey.svg" alt="Radxa Zero 3W"></a>
  <img src="https://img.shields.io/badge/Display-Waveshare%202.13%E2%80%9D%20ePaper-lightgrey.svg" alt="Waveshare 2.13 inch ePaper">
  <img src="https://img.shields.io/badge/UPS-PiSugar%203-green.svg" alt="PiSugar 3">
</p>

<p align="center">
  <a href="https://giovi321.github.io/ios-backup-machine/"><img src="https://img.shields.io/badge/Read_the_docs-2563eb?style=for-the-badge&logo=readthedocs&logoColor=white" alt="Read the documentation"></a>
</p>

<!-- Remove this notice after 24 January 2027 -->
> [!IMPORTANT]
> The history of this repository was replaced on 24 December 2026. Devices on 5.0.2 or older stop with "git pull failed" when they update, and need [four commands over SSH, once](https://giovi321.github.io/ios-backup-machine/getting-started/installation/#git-pull-failed-on-502-or-older). Settings and backups are not touched. Devices on 5.0.3 update as usual. If you have a clone or a fork, clone it again before you contribute.

Plug in an iPhone and it backs up on its own. No iCloud, no iTunes, no computer, no account.

<p align="center">
  <img src="docs/public/assets/images/card-backup-running.png" alt="Backup screen: progress bar at 43 percent, &quot;Backing up (encrypted)...&quot;, the time of the previous backup, status icons, button hints and a spinner" width="390">
  <img src="docs/public/assets/images/card-idle.png" alt="Idle screen: project icon, the title iOS Backup Machine and owner details, with status icons and button hints along the bottom" width="390">
  <img src="docs/public/assets/images/card-info.png" alt="System info screen: date and time, network, IP address, VPN state, last backup, last sync, temperature and free disk space" width="390">
  <img src="docs/public/assets/images/card-hotspot.png" alt="Hotspot screen: a QR code to join the network iosbackup-7F3A, its password, and the address 10.42.0.1:8080 to open in Safari" width="390">
  <img src="docs/public/assets/images/card-one-time-code.png" alt="One-time code screen: the code 482 913 in large digits and the time it is valid until" width="390">
</p>

The whole appliance runs on a Radxa Zero 3W (an upgraded Raspberry Pi Zero W) with a small e-ink screen and a battery UPS. When you connect a phone, it runs an encrypted `idevicebackup2` backup to the microSD card, shows progress and any errors on the display, and keeps a log you can read later. An optional rsync-over-SSH job ships each backup to a remote server, over WireGuard if you want it off your LAN.

Every backup stays on storage you control, and it can be restored anytime with tools from [libimobiledevice](https://libimobiledevice.org).

## Version 5.0 is a major update

- Reach the web UI without any network: the device opens its own hotspot and shows a QR code to join it
- Log in with a one-time code shown on the display, optional on your own network and required on the hotspot
- See what the button does on every live screen, and when the previous backup finished
- VPN connections survive WiFi changes and are repaired and reconnected automatically

Updating from 4.x keeps your settings and needs no manual step. The hotspot is on after the update. Read [What's new in 5.0](https://giovi321.github.io/ios-backup-machine/getting-started/whats-new/) for what else changes and what to check.

> **Personal appliance, not an internet service.** The web UI password is optional and basic, so keep the device on your LAN or reach it over the VPN. The backup payload is encrypted by iOS with a password that never leaves your iPhone.

## Quick start

Flash Armbian on the Radxa Zero 3W, then from the device as root:

```bash
cd /root
git clone https://github.com/giovi321/ios-backup-machine.git
bash ios-backup-machine/install.sh
```

The installer enables the I2C and SPI overlays, installs the packages, builds the Python environment, links the e-Paper driver, installs the systemd services and udev rules, prepares the backup storage, and sets up the PiSugar UPS. When it finishes, open `http://<device-ip>:8080` and complete the first-start wizard.

To update an installed device, use Tools > Update in the web UI.

Full flashing steps, the manual install, and updating are in the [Installation guide](https://giovi321.github.io/ios-backup-machine/getting-started/installation/).

## What it does

- Starts a backup automatically when an iPhone is plugged in, using the iPhone's own encryption
- Shows progress, status, and errors on the e-ink display, with status icons for power, VPN, internet, WiFi, and a three-state iPhone icon, and hints for what the button does
- Roams between several saved WiFi networks, and can limit the web UI to the ones you trust
- Opens its own WiFi hotspot when no iPhone and no known network is around, with a QR code on the display to join it
- Logs in to the web UI with a one-time code from the display, optional on your own network and required on the hotspot
- Keeps a log of past backup runs and shows when the previous one finished
- Keeps running on a UPS so a power cut does not corrupt a backup or the filesystem
- Stops a running backup when the backup drive disappears, the drive fills up, or the battery drains, and reports which of the three it was
- Kills a backup that has gone silent, and restarts the daemon if its main loop wedges, so a stuck run does not look like a working one
- Sends one alert when no backup has succeeded for a week, because every other notification only fires when something actually happens
- Ships backups to a remote server over rsync and SSH, with a WireGuard client for off-LAN transfers that reconnects a tunnel that stops answering
- Optionally verifies the sync server's SSH host key against a fingerprint you pin
- Configures everything from a web UI, with a log and journal viewer and a health endpoint for external monitoring
- Encrypts WireGuard, remote sync, and webhook auth credentials at rest with AES-256-GCM

## Documentation

The full documentation is at **[giovi321.github.io/ios-backup-machine](https://giovi321.github.io/ios-backup-machine/)**:

- [What's new in 5.0](https://giovi321.github.io/ios-backup-machine/getting-started/whats-new/)
- [Overview](https://giovi321.github.io/ios-backup-machine/getting-started/overview/) and [Hardware](https://giovi321.github.io/ios-backup-machine/getting-started/hardware/)
- [Installation](https://giovi321.github.io/ios-backup-machine/getting-started/installation/) and [First backup](https://giovi321.github.io/ios-backup-machine/getting-started/first-backup/)
- Guides for [backups](https://giovi321.github.io/ios-backup-machine/guide/backups/), [remote sync](https://giovi321.github.io/ios-backup-machine/guide/remote-sync/), [networking](https://giovi321.github.io/ios-backup-machine/guide/networking/), the [display and button](https://giovi321.github.io/ios-backup-machine/guide/display-and-controls/), [WireGuard VPN](https://giovi321.github.io/ios-backup-machine/guide/wireguard-vpn/), the [web UI](https://giovi321.github.io/ios-backup-machine/guide/web-ui/), and [logs](https://giovi321.github.io/ios-backup-machine/guide/logs/)
- [Architecture](https://giovi321.github.io/ios-backup-machine/architecture/overview/), including [device connectivity](https://giovi321.github.io/ios-backup-machine/architecture/device-connectivity/) and [security](https://giovi321.github.io/ios-backup-machine/architecture/security/)

## Inspect your backups with Apple Juicer

To browse the backups this device creates, point [Apple Juicer](https://github.com/giovi321/apple-juicer) at the backup directory. It parses artifacts such as WhatsApp and Messages (with Photos, Notes, Calendar, and Contacts in progress), unlocks encrypted backups with the password, and lets you search everything in a browser. Docs: https://giovi321.github.io/apple-juicer/

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and the [development docs](https://giovi321.github.io/ios-backup-machine/development/contributing/). Report security issues privately through [Security Advisories](https://github.com/giovi321/ios-backup-machine/security/advisories/new).

## License

MIT License. Includes code adapted from Waveshare's [e-Paper library](https://github.com/waveshareteam/e-Paper).
