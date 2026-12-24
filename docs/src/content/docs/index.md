---
title: "iOS Backup Machine"
description: Offline, automatic iPhone backup appliance on a Radxa Zero 3W, with an e-ink display, a UPS, and encrypted remote sync.
---

<div style="text-align: center; margin-bottom: 1rem;">
  <img src="/ios-backup-machine/assets/logo.svg" alt="iOS Backup Machine" width="96" height="96" style="border-radius: 12px;" />
</div>

Plug in an iPhone and it backs up on its own. No iCloud, no iTunes, no computer, no account. The whole thing runs on a Radxa Zero 3W (an upgraded Raspberry Pi Zero W) with a small e-ink screen and a battery UPS, and every backup stays on local storage you control.

When you connect a phone, the device runs an encrypted `idevicebackup2` backup to the microSD card, shows progress and any errors on the e-ink display, and writes a log you can read later. With no iPhone and no known WiFi it opens its own hotspot, so the web UI stays reachable. An optional rsync-over-SSH job ships each backup to a remote server, over WireGuard if you want it off your LAN.

:::tip[Version 5.0 is a major update]
The device opens its own hotspot when there is no network, the web UI can log in with a code from the display, the display shows what the button does, and VPN connections repair themselves. See [What's new in 5.0](getting-started/whats-new/).
:::

<div class="screens cards not-content">
  <img src="/ios-backup-machine/assets/images/card-backup-running.png" alt="Backup screen: progress bar at 43 percent, &quot;Backing up (encrypted)...&quot;, the time of the previous backup, status icons, button hints and a spinner" width="390" />
  <img src="/ios-backup-machine/assets/images/card-idle.png" alt="Idle screen: project icon, the title iOS Backup Machine and owner details, with status icons and button hints along the bottom" width="390" />
  <img src="/ios-backup-machine/assets/images/card-info.png" alt="System info screen: date and time, network, IP address, VPN state, last backup, last sync, temperature and free disk space" width="390" />
  <img src="/ios-backup-machine/assets/images/card-hotspot.png" alt="Hotspot screen: a QR code to join the network iosbackup-7F3A, its password, and the address 10.42.0.1:8080 to open in Safari" width="390" />
  <img src="/ios-backup-machine/assets/images/card-one-time-code.png" alt="One-time code screen: the code 482 913 in large digits and the time it is valid until" width="390" />
</div>

:::caution[Built for a trusted network]
This is a personal appliance, not a hardened internet service. The web UI password is optional and basic, so keep the device on your LAN or reach it over the VPN. The backup payload is encrypted by iOS with a password that never leaves your iPhone.
:::

## Start here

- [What's new in 5.0](getting-started/whats-new/): the changes, and what to check after updating from 4.x
- [Overview](getting-started/overview/): what the appliance does and how a backup runs
- [Hardware](getting-started/hardware/): the parts list and the software stack
- [Installation](getting-started/installation/): flash Armbian and run the installer
- [First backup](getting-started/first-backup/): the setup wizard and your first run

## How it fits together

One long-running display service owns the e-paper and draws every screen from a single status file. Everything else (the backup, remote sync, web UI, and the PiSugar button) only writes state. Backups land on the microSD card, and an optional rsync-over-SSH job copies them to a remote server.

![System architecture](/ios-backup-machine/assets/diagrams/architecture-dark.svg)

Read [Architecture overview](architecture/overview/) for why a single owner removes the SPI-bus conflicts that used to freeze the display.

## Inspect your backups with Apple Juicer

To browse the backups this device creates, point [Apple Juicer](https://github.com/giovi321/apple-juicer) at the backup directory. It parses artifacts such as WhatsApp and Messages (with Photos, Notes, Calendar, and Contacts in progress) and lets you search them in a browser, including unlocking encrypted backups with the password.

- Repository: https://github.com/giovi321/apple-juicer
- Documentation: https://giovi321.github.io/apple-juicer/
