---
title: "First backup"
description: Complete the first-start wizard, set backup encryption on the iPhone, run the first backup, and restore when needed.
---

After installation, open the web UI at `http://<device-ip>:8080` and complete the first-start wizard, then set backup encryption on the iPhone and run the first backup. The first backup is a full, slow run; every later backup is incremental and much faster.

If the device has no network, open the wizard over its [hotspot](../../guide/networking/#hotspot): with no iPhone plugged in, the display shows a QR code to join it after about a minute. Log in with the code from the display. The hotspot closes when you plug the iPhone in, and the web UI is then reachable over the iPhone's Personal Hotspot.

![Hotspot screen: a QR code to join the network iosbackup-7F3A, its password, and the address 10.42.0.1:8080 to open in Safari](/ios-backup-machine/assets/images/screen-hotspot.png)

## First-start wizard

On the very first boot (when owner info has not been configured), the web UI automatically shows a guided setup wizard. It also re-engages if `config.yaml` ever has to be discarded, since the saved setup state goes with it.

The wizard opens with an unnumbered step: plug the iPhone in over USB, click Pair Device, and tap Trust on the phone. Do that before finishing setup, because two later steps (encryption and the device filter) need a readable phone. Then it walks through nine steps:

1. Owner information, displayed on the e-ink screen when idle
2. WiFi (optional), to connect to a wireless network for NTP sync, notifications, and remote access
3. Date and time, set manually or with automatic NTP synchronization
4. Backup directory, where backups are stored
5. Backup encryption, set directly on your iPhone (the password is never stored on this device)
6. Device filter (optional), to restrict which iPhones can trigger a backup; it auto-detects the connected device
7. Notifications (optional), webhook and MQTT alerts for backup events
8. Display orientation, landscape left or right
9. Web UI password (optional), to protect the settings interface

The Flask session `secret_key` is generated automatically on first start and saved to `config.yaml`, so no manual configuration is needed.

## Backup encryption

Set backup encryption during the wizard, or later from the Encryption page in the sidebar. Enter a password with your iPhone connected and unlocked. The password is sent directly to the iPhone.

:::caution
The encryption password is never stored on this device. Write it down. Without it you cannot restore an encrypted backup.
:::

If no iPhone is connected during setup, skip the encryption step and visit the Encryption page later when your iPhone is plugged in.

## Run the first backup

1. Plug in your iPhone, unlock it, and tap Trust when prompted
2. The first backup runs; this takes a long time depending on device storage
3. All subsequent backups are incremental and much faster

The display shows the progress while the backup runs. The `Previous:` line appears from the second backup on.

![Backup screen: progress bar at 43 percent, "Backing up (encrypted)...", the time of the previous backup, status icons, button hints and a spinner](/ios-backup-machine/assets/images/screen-backup-running.png)

When it finishes, the display shows the result until you unplug the iPhone.

![Backup result screen: completed at 21:40 on 23 Dec 2026, 39 percent memory usage, and owner details](/ios-backup-machine/assets/images/screen-backup-complete.png)

If the first backup is interrupted, encryption (if enabled) remains active on the iPhone. The next backup attempt proceeds normally and no data is lost.

## Restoring a backup

To restore a backup, plug your iOS device into a computer, plug the microSD card into the same computer, and run:

```bash
idevicebackup2 restore --password <your backup password> /media/sdcard/iosbackup/
```

## Related pages

- [Backups](../../guide/backups/)
- [Web UI](../../guide/web-ui/)
