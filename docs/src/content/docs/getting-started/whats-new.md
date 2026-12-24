---
title: "What's new in 5.0"
description: The changes in the major release 5.0.0 and in 5.0.1 to 5.0.3, what an update from 4.x changes on its own, and what to check afterwards.
---

Version 5.0.0 is a major update. The web UI can now be reached without any network, login works without a password, the display says what the button does, and a VPN that stopped answering is noticed and repaired. An update from 4.x keeps your settings, backups and logins, and needs no manual step.

![Hotspot screen: a QR code to join the network iosbackup-7F3A, its password, and the address 10.42.0.1:8080 to open in Safari](/ios-backup-machine/assets/images/screen-hotspot.png)

## New

- Hotspot: with no iPhone plugged in and no WiFi connection for a minute, the device opens its own WiFi network and shows a QR code to join it. See [Networking](../../guide/networking/#hotspot)
- One-time code login: the web UI can ask for a 6-digit code from the device's display instead of the password. See [Web UI](../../guide/web-ui/#one-time-code)
- Button hints: every live screen shows what one tap, two taps and a long press do. See [Display and controls](../../guide/display-and-controls/#button-hints-and-spinner)
- Backup log: past runs with their result, and the time of the previous backup on the dashboard and on the display during a backup. See [Backups](../../guide/backups/#previous-backup-and-backup-log)
- Trusted WiFi networks, from 4.13.0: choose per network whether the web UI answers there. See [Web UI](../../guide/web-ui/#access)

![One-time code screen: the code 482 913 in large digits and the time it is valid until](/ios-backup-machine/assets/images/screen-one-time-code.png)

## Fixed

- Saving or scanning WiFi could cut a full-tunnel VPN while it still showed as connected. The device now protects the VPN's routing rules, puts them back if they go missing, and reconnects a tunnel that stops answering. See [WireGuard VPN](../../guide/wireguard-vpn/#keepalive-and-reconnect)
- Saving WiFi networks failed with a `route-metric` error on systems whose own netplan file enables IPv6, as Armbian does (from 4.13.0)
- A crafted link to the login page could lead to another website after login

The full list is in the [changelog](https://github.com/giovi321/ios-backup-machine/blob/main/CHANGELOG.md).

## Changes in 5.0.1 to 5.0.3

The project's history on GitHub was replaced on 24 December 2026. A device on 5.0.2 or older cannot update until you run [four commands over SSH](../installation/#git-pull-failed-on-502-or-older), once. A device on 5.0.3 updates as usual.

- A remote sync that stops because the server's SSH key changed says so, on the display, in the web UI, in Test Connection and in notifications (reason code `host_key_changed`). See [Remote sync](../../guide/remote-sync/#when-the-servers-key-changed)
- Turning WiFi off on the WiFi page disconnects the device and keeps it off, also after a restart. A device that already had it off is left as it is. See [Networking](../../guide/networking/#turning-wifi-off)
- The failed-sync screen shows the whole reason, and how far the transfer got if it had started. See [Remote sync](../../guide/remote-sync/)
- `WiFi only` on the Web UI settings page is now called `Trusted WiFi networks`. Saved settings do the same as before
- A change to where the web UI answers applies within 20 seconds of saving. A new port still needs a restart. See [Web UI](../../guide/web-ui/#access)

## What changes by itself after the update

- The hotspot is on. Switch it off on the WiFi page if the device is kept where others can see its display: the display shows both the hotspot password and the login code
- The web UI answers over WiFi only on trusted networks when `wifi` is one of its selected interfaces. Networks saved before 4.13.0 are marked trusted; networks added later are not until you tick Trusted. The selection `all` ignores this
- "Connected" for the VPN means that the other side answers. A tunnel that is up without an answer shows as "no response"
- Peers without `PersistentKeepalive` get one of 25 seconds on the running interface. Your stored config is not changed
- The four moving squares on the display are replaced by one small spinner
- An unknown `orientation` in `config.yaml` now means landscape right. It used to draw the screen upright, with text cut off

Login on your own networks does not change: the password stays in use until you switch on the one-time code.

## Update from 4.x

Go to Tools > Update in the web UI, click "Check for Updates", then "Install Update". The device reboots when it finishes, and the reboot is needed: the setting that protects the VPN routing rules takes effect at boot. If you update over SSH with `update.sh`, reboot afterwards.

A device on 4.12.1 or older with a full-tunnel VPN can lose the VPN on a WiFi change until it runs 5.0.0. Update it while you can also reach it over the iPhone or the local network.

## Check after the update

1. The bottom of the sidebar says v5.0.3, or the later release you installed
2. The VPN shows as connected, and stays connected after you save the WiFi page
3. The display shows the button hints at the bottom, and one tap opens the system info screen
4. With the iPhone unplugged and no saved network in range, the hotspot screen appears after about a minute, and login with the code works
5. After the next backup, the Backup List page has a row in the Backup log
