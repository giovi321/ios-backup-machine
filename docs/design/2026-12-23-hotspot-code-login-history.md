# Hotspot, one-time code login, button hints and backup log

## Intent

Make the appliance usable from an iPhone when no known network is around, without typing a password, and make its state readable from the panel and the web UI: what the button does, when the last backup finished, and how earlier runs went.

Four parts, built in this order. Each works without the later ones.

## 1. Backup log and previous backup

- The daemon writes one record when a backup starts and one when it ends, to `backup_history.jsonl` in the persistent log directory: start, end, device name and UDID, result (`complete`, `interrupted`, `error`), reason, verified
- A start without an end (power cut, crash) is shown as interrupted, reason "Power lost or daemon stopped". A run in progress is not shown as interrupted
- The file keeps the newest 200 runs. A write failure never stops a backup
- Dashboard: "Previous backup" with date and age, shown in every state, including while a backup runs. Source: the existing `last_backup.json`, which only a successful backup updates
- Backups page: a "Backup log" table, newest first, 20 rows with a control to show the rest
- Panel: the backup progress screen adds a line "Previous: 23 dec 21:12"
- The log starts with the update. Earlier runs were never recorded and cannot be recovered

## 2. Button hints on the panel

- To the right of the status icons: button `x1` Info, button `x2` Backup, filled button followed by three dots (long press) Sync
- The gestures stay fixed. One table in the code holds gesture, icon and word, and the drawing reads it
- The four animated squares become one small spinner at the far right
- Landscape only, left or right. An unknown `orientation` in the config used to draw upright, with text cut off, and now counts as landscape right
- Not drawn on the power-off owner screen and the updating screen, where the button does nothing useful

## 3. One-time code login

- Opening the login page in a browser shows a 6-digit code on the panel as `482 913` with the time it expires. The page asks for it once it is visible: a mere redirect to the login page makes no code, because a dashboard tab whose session has ended keeps polling. The right code logs the browser in and puts the previous screen back
- A code lasts 120 seconds and works once. Five wrong entries cancel it and block new codes for 60 seconds. At most 3 codes every 10 minutes. Reloading the page while a code is valid does not make a new one
- A press of the button on the device lifts the limits on codes, so nobody on the network can keep the owner out by using them up. Requests from other websites are refused
- Used on the hotspot in every case, and on every network when "Use a one-time code instead of the password" is on. The switch is on the Password page and is off by default
- The switch needs a password to be set. The password is accepted only while the panel is not working, so a broken display does not lock the owner out
- The code uses the system's secure random source, is never logged, and lives only in the volatile runtime directory, readable by root
- Timing uses uptime, not the clock, because NTP and the RTC step the clock
- The code screen reuses the hold that the info screen uses: updates drawn meanwhile are queued, and the newest is shown afterwards. A tap does not replace a code
- The login page asks for the code itself, once it is visible in a browser. A redirect to the login page is not enough: a dashboard tab whose session has ended keeps polling and would put codes on the panel

## 4. Hotspot

- Starts when no iPhone is plugged in and the device has had no saved WiFi network for 60 seconds. Never during a backup or a sync
- Stops when an iPhone is plugged in, or when a saved network is back. The radio scans while the hotspot runs, so the normal WiFi interface keeps looking for saved networks and the hotspot is never paused
- Name `iosbackup-XXXX`, fixed per device. WPA2 password generated once per device and stored in `config.yaml`
- The panel shows a QR code to join, the name, the password and `10.42.0.1:8080`
- The web UI listens on the hotspot address whatever `webui.bind_interfaces` and the trusted list say. Login there always needs the code, also for the setup wizard
- The hotspot address must not count as a WiFi connection: sync, VPN auto-connect and the WiFi icon treat the device as offline
- Setting on the WiFi page: hotspot automatic (default) or off, and a new password on request
- The hotspot gives no internet access. Only the web UI and SSH of the device can be reached over it; without that firewall rule the hotspot does not start

## 5. VPN status and reconnect

Added during the build: the panel showed "VPN: connected" while the device could not be reached over the VPN.

- Connected means that the other side answers, judged by the age of the last WireGuard handshake. An interface that is up without an answer shows as "no response"
- Keepalives are switched on for the running tunnel when the config sets none, so an idle tunnel stays reachable from outside
- The rules are put back only for a tunnel that takes all traffic (IPv4, IPv6 or both), and only when they are missing on two checks in a row, because wg-quick sets them up in steps
- Cause found on the device: when systemd-networkd reloads, which `netplan apply` does on every WiFi change, it deletes the routing rules of a full-tunnel WireGuard connection. The interface stays up and the internet still works, but nothing on the VPN reaches the device. networkd is told to leave foreign rules alone, and the daemon checks every 10 seconds and puts missing rules back
- A tunnel with no handshake for 5 minutes is reconnected, only when auto-connect is on, a link is available and the config can be decrypted

## Approaches

Hotspot trigger:
1. No phone and no saved network in range (chosen). Keeps sync, VPN and SSH working at home
2. Whenever no phone is plugged in. Cuts all three after each unplug
3. Hotspot and WiFi at the same time. Depends on the WiFi chip and its driver, to be checked on the appliance

Hotspot software:
1. `wpa_supplicant` in access point mode with the systemd-networkd DHCP server (preferred). Both are already on the device
2. `hostapd` and `dnsmasq`. The fallback if the driver does not work with 1. Adds two packages

Code login:
1. The web UI creates and checks the code, and the display daemon only draws it (chosen). Follows the existing pattern of files in the runtime directory
2. The daemon owns the code. Rejected: login would depend on the daemon

Backup log:
1. Append-only file written by the daemon (chosen)
2. Rebuild it from the text logs. Rejected: they rotate and have no stable format

## Anti-goals

- The panel never shows a login code nobody asked for
- A backup or sync never fails or pauses because of the hotspot, the code or the log
- Updating never changes how an existing owner logs in on their own network

## Checked on the appliance (2026-12-23)

- The WiFi driver (`aicwf_sdio`, kernel 6.1.115-vendor-rk35xx) reports access point mode, and one client plus one access point at the same time on up to 3 channels
- `hostapd` and `dnsmasq` are not installed; `wpa_supplicant` is
- Tried on the device: `wpa_supplicant` runs the access point on a second interface next to `wlan0`, systemd-networkd gives it the address and runs DHCP, and a scan on `wlan0` meanwhile found 17 networks. `hostapd` and `dnsmasq` are not needed. Joining it with a phone has not been tried yet
- The trigger stays as decided: no phone and no saved network in range

## Release

All four parts ship together as v5.0.0.
