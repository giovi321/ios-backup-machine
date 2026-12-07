# Trusted Wi-Fi networks for the web UI

## Intent

The web UI should answer on Wi-Fi only when the device is on a network the owner trusts, such as home, and stay closed on a hotel or café network. The owner marks each saved network trusted or not in the web UI.

## Goals

- A per-network "Trusted (serve web UI)" setting on the Wi-Fi settings page
- With `wifi` in `webui.bind_interfaces`, the UI listens on the Wi-Fi address only while the current SSID belongs to a trusted saved network
- Moving between networks opens or closes the Wi-Fi listener without a restart, within the existing 20 s bind supervisor interval
- Upgrading never locks the owner out: networks saved before this change become trusted

## Non-goals

- No trust check on `usb_iphone` or `wireguard`: the USB link is a cable to the owner's phone, and WireGuard is already an authenticated tunnel
- No change to `all`: it stays a true wildcard (0.0.0.0) and ignores trust. The settings page says so
- No BSSID or certificate pinning. Trust is by SSID only

## Anti-goals

- The UI must not widen silently: an untrusted SSID never falls back to the wildcard (keeps the existing rule in `netutil.resolve_bind_addresses`)
- The owner must not lose the UI by surprise when they untick the network they are using

## Approaches

1. Trust flag on each saved network, checked in `resolve_bind_addresses` (chosen). Smallest change: reuses the bind supervisor, the saved-network list and the existing SSID lookup
2. Separate `webui.trusted_ssids` list. Rejected: duplicates SSIDs already stored in `wifi.networks` and can drift from them
3. A firewall (nftables) rule per SSID. Rejected: new dependency and a second place where exposure is decided

## Design

- Config: `wifi.networks[].trusted` (bool). Schema migration 4 to 5 sets `trusted: true` on every existing entry. Code treats a missing field as `false`
- New networks default to untrusted (decided by the owner). The checkbox sits next to the password field
- `netutil.resolve_bind_addresses`: for `wifi`, return the Wi-Fi IP only if `get_wifi_ssid()` matches a saved network with `trusted: true`. It needs the networks list, passed in from the bind supervisor's config rather than read from disk inside `netutil`
- The bind supervisor must re-read `wifi.networks` from config on each pass, so a change on the settings page takes effect within 20 s without a restart
- Settings form: unchecked checkboxes are not submitted, so each row carries a hidden index or value so `trusted` lines up with its SSID
- Lockout warning: when the submitted form makes the currently connected SSID untrusted, `wifi` is in `bind_interfaces`, and the request arrived over Wi-Fi, show a confirmation before saving
- Settings page for web UI: note under the interface choices that `wifi` follows the trusted list and `all` ignores it
- Log a line when the Wi-Fi listener closes or opens because of trust, with the SSID
- Docs: update `guide/networking.md` and `guide/web-ui.md`, note the SSID-only limit in `architecture/security.md`, CHANGELOG entry

## Known limit

Trust is by SSID. An open network's name can be broadcast by anyone, so trusting an open network gives weak protection. A WPA network can only be imitated by someone who has its password.

## Left to the builder

- Exact wording of the warning and labels
- Whether the setup wizard shows the checkbox (default bind is `all`, so the wizard is not affected unless changed)
- Tests: migration, resolve logic for trusted / untrusted / no SSID / missing field, form round-trip with mixed checkboxes
