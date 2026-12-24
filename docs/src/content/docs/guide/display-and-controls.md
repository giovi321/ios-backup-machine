---
title: "Display and controls"
description: The e-ink screens the daemon renders, the status icons and button hints, the PiSugar button gestures, and what happens when the panel will not come up.
---

The 2.13" e-ink display (Waveshare 2.13" e-Paper HAT V4, 250x122) is driven by a single always-on daemon that renders every screen from a shared status file, and the PiSugar button gives you three actions without a browser: system info, start a backup, and start a remote sync. This page lists the screens, the status icons and button hints at the bottom of every live screen, what each button gesture does, and how the daemon carries on when the panel is unavailable.

## Who owns the display

The always-on `iosbackupmachine.service` daemon is the only process that opens the e-paper panel. It holds the panel for the whole uptime and draws every screen from state. Everything else (backup, remote sync, web UI, PiSugar button) only writes state and never touches the display. Each screen-type transition does one full refresh; animated progress uses partial refresh.

:::note
Because one process owns the panel, screens never fight over the SPI bus. The daemon samples icon state in the background, so the status row never blocks or overlaps the screen text.
:::

## When the panel does not come up

A display that will not initialise does not take the daemon down with it. The daemon logs the failure, switches to a no-op panel, and keeps doing everything else: backups still run, the web UI still works, notifications still go out.

Headless is not a final state. The daemon retries the panel in the background, first 30 seconds after it dropped out and then doubling up to a 15 minute gap. A panel that only needed a moment recovers within about half a minute: `spidev` or `gpiochip` not enumerated yet at boot, the previous instance still holding the GPIO lines through its 20 second stop timeout, or BUSY stuck from an interrupted refresh. A unit built with no panel at all pays one failed SPI open every 15 minutes, and repeated failures are logged only when the reason changes, so that unit prints one line for the whole run.

A panel that initialised and then starts failing draws is handled from the other end: after 30 consecutive draw failures the daemon re-initialises it once, since a stale SPI or GPIO handle can recover, and falls back to headless only if that also fails.

## Screens

The daemon renders these screens from state:

- Boot / idle: the project icon, the "iOS Backup Machine" title, and owner info. It is the screen shown when there is no backup or sync to report and no hotspot is running
- Backup progress: prompts to unlock the phone if needed, then shows encryption status and progress percentage. Under the percentage, `Previous: 23 dec 21:12` names the last backup that finished; the line is left out when none is recorded
- Backup result: a success confirmation with timestamp, disk usage, and owner info, kept until the iPhone is unplugged
- Sync progress and result: transferred / total size, current speed, and a progress bar, then `Sync complete` or `Sync failed` with the reason, cut to 60 characters (see [Remote sync](../remote-sync/))
- Hotspot: shown while the device runs its own WiFi network and is idle. A QR code to join it, the network name, the password, and the web UI address (see [Networking](../networking/#hotspot))
- One-time code: shown while someone logs in to the web UI with a code (see [Web UI](../web-ui/#one-time-code))
- System info: shown for 30 seconds after a single button tap (see below), then returns to whatever was on screen before the tap. Its `Backup:` line gains a `(stale)` suffix when no backup has succeeded for `backup.stale_after_sec`, since this is the screen someone taps when they wonder whether the thing is still working
- Interrupted: unplugging the iPhone mid-backup, Stop Backup in the web UI, a backup that hangs or one that exceeds its time limit ends the run, and the screen shows the interruption timestamp
- Backup stopped by a guard: the backup drive disappearing, the drive filling up, or the battery draining stops the run and names the reason on the normal error screen. The interrupted screen has room for a header and a timestamp and nothing else, so the aborts that have something specific to say use the error screen instead. See [Backups](../backups/#guards-during-a-backup)
- Updating: shown for the whole of an update started from the web UI, and painted again as the daemon's last frame before the installer stops it. E-paper holds the image with the daemon down and through the reboot that ends the update
- Power-off owner screen: owner info only. The daemon paints it on shutdown and sleeps the panel, so the image persists on e-paper after power-off or power loss

Errors appear directly on the display. The pictures below are drawn by the daemon's own code with made-up data.

<div class="screens not-content">
  <figure>
    <img src="/ios-backup-machine/assets/images/screen-idle.png" alt="Idle screen: project icon, the title iOS Backup Machine and owner details, with status icons and button hints along the bottom" loading="lazy" />
    <figcaption>Boot / idle</figcaption>
  </figure>
  <figure>
    <img src="/ios-backup-machine/assets/images/screen-info.png" alt="System info screen: date and time, network, IP address, VPN state, last backup, last sync, temperature and free disk space" loading="lazy" />
    <figcaption>System info, after one tap</figcaption>
  </figure>
  <figure>
    <img src="/ios-backup-machine/assets/images/screen-backup-running.png" alt="Backup screen: progress bar at 43 percent, &quot;Backing up (encrypted)...&quot;, the time of the previous backup, status icons, button hints and a spinner" loading="lazy" />
    <figcaption>Backup progress</figcaption>
  </figure>
  <figure>
    <img src="/ios-backup-machine/assets/images/screen-backup-complete.png" alt="Backup result screen: completed at 21:40 on 23 Dec 2026, 39 percent memory usage, and owner details" loading="lazy" />
    <figcaption>Backup result</figcaption>
  </figure>
  <figure>
    <img src="/ios-backup-machine/assets/images/screen-interrupted.png" alt="Interrupted screen: &quot;Backup interrupted&quot; with the time and owner details" loading="lazy" />
    <figcaption>Interrupted</figcaption>
  </figure>
  <figure>
    <img src="/ios-backup-machine/assets/images/screen-backup-stopped.png" alt="Error screen: &quot;Backup stopped. Backup drive disappeared (marker file gone)&quot;" loading="lazy" />
    <figcaption>Backup stopped by a guard</figcaption>
  </figure>
  <figure>
    <img src="/ios-backup-machine/assets/images/screen-sync-running.png" alt="Sync progress screen: progress bar at 42 percent, 21.0 GB of 50.0 GB at 8.20MB/s" loading="lazy" />
    <figcaption>Sync progress</figcaption>
  </figure>
  <figure>
    <img src="/ios-backup-machine/assets/images/screen-sync-failed.png" alt="Sync result screen: &quot;Sync failed: Sync server unreachable (nas.example.com)&quot;" loading="lazy" />
    <figcaption>Sync result</figcaption>
  </figure>
  <figure>
    <img src="/ios-backup-machine/assets/images/screen-hotspot.png" alt="Hotspot screen: a QR code to join the network iosbackup-7F3A, its password, and the address 10.42.0.1:8080 to open in Safari" loading="lazy" />
    <figcaption>Hotspot</figcaption>
  </figure>
  <figure>
    <img src="/ios-backup-machine/assets/images/screen-one-time-code.png" alt="One-time code screen: the code 482 913 in large digits and the time it is valid until" loading="lazy" />
    <figcaption>One-time code</figcaption>
  </figure>
  <figure>
    <img src="/ios-backup-machine/assets/images/screen-updating.png" alt="Updating screen: &quot;Device will reboot, Web UI back shortly&quot;" loading="lazy" />
    <figcaption>Updating</figcaption>
  </figure>
  <figure>
    <img src="/ios-backup-machine/assets/images/screen-power-off.png" alt="Power-off screen: owner details only" loading="lazy" />
    <figcaption>Power-off owner screen</figcaption>
  </figure>
</div>

### The code screen

The code screen holds the panel until the code is used, cancelled or expired, then the previous screen comes back. Screen updates that arrive meanwhile are queued, and a single tap does not replace the code. A backup that starts takes the panel, and the code is drawn again within a second. The updating screen takes precedence over the code.

## Status icons

Every live screen (boot/idle, backup, sync, info, hotspot, code, interrupted, complete) draws status icons in the bottom-left corner: power (always on), VPN, internet, WiFi, and iPhone. The VPN, internet, and WiFi icons are crossed out with a "/" when that connection is inactive. For the VPN, inactive means that the other side does not answer, even if the interface is up (see [WireGuard VPN](../wireguard-vpn/#status)). The hotspot does not count as a WiFi connection.

## Button hints and spinner

Next to the icons, three hints show what the button does:

| Hint | Press | Action |
|------|-------|--------|
| `x1 Info` | One tap | System info |
| `x2 Backup` | Two taps | Start a backup |
| Filled button followed by three dots, `Sync` | Long press | Start a remote sync |

While a backup or a sync is running, or a phone is being prepared, a small spinner turns at the far right.

The power-off owner screen and the updating screen have neither icons nor hints - during an update the icons would freeze mid-run and read as live.

### The three-state iPhone icon

The iPhone icon has three states, so the trust state (which udid-mode decryption depends on) is visible at a glance:

- Crossed out: no iPhone seen on USB
- Closed padlock: iPhone plugged in but not readable yet, because Trust has not been granted or the phone is locked
- Checkmark: iPhone plugged in and trusted, lockdown is readable, so the WireGuard config can be decrypted

## PiSugar button controls

The daemon's button listener handles the PiSugar power button. Three gestures, the same ones the hints on the panel name:

- Single tap: shows the system-info screen for 30 seconds, then returns to whatever was on screen before. It works whatever the device is doing, including mid-backup and mid-sync. It lists date/time, active network (WiFi / iPhone hotspot / Ethernet), IP, VPN state (`connected`, `no response` or `off`), last backup, last sync, SoC temperature, and disk free %. It also lifts the limits on [one-time codes](../web-ui/#one-time-code)
- Double tap: starts an iPhone backup, the same action as the web UI Start Backup. It needs an allowed iPhone connected and works even when auto-start is off (see [Backups](../backups/))
- Long press: triggers a remote sync to the configured server over rsync-over-SSH. The display then shows transferred / total size, current speed, and a progress bar (see [Remote sync](../remote-sync/))

:::tip
The double-tap backup and long-press sync work without opening the web UI, so the device is fully usable headless.
:::

For how the single-owner display model fits the rest of the system, see the [Architecture overview](../../architecture/overview/).
