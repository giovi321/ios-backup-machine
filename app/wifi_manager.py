#!/usr/bin/env python3
"""
wifi_manager.py - WiFi configuration via netplan (systemd-networkd + wpa_supplicant).

This device has no NetworkManager, so the previous nmcli-based path could never
work. WiFi here is managed by netplan: we own a single drop-in,
/etc/netplan/90-iosbackup-wifi.yaml, that lists every configured network as an
access-point under the wireless interface. wpa_supplicant then associates to
whichever configured network is in range — so "connect to whatever's available"
and roaming between known networks are handled by the supplicant itself.

Design notes:
- We never edit the OS's own netplan files; ours sorts last (90-) so on an SSID
  clash our password wins, and netplan merges the rest. A network defined only in
  an OS file therefore stays available even if removed from our list (documented
  caveat) — the upside is the device can't lose its existing connection if our
  config is wrong.
- apply_networks validates with `netplan generate` before `netplan apply`, and
  restores the previous managed file on failure, so a bad config can't knock a
  portable device off the network.
- netplan files must be mode 0600 (they hold WiFi PSKs); netplan warns otherwise.
"""
import os
import glob
import time
import subprocess

import yaml

NETPLAN_DIR = "/etc/netplan"
MANAGED_FILE = os.path.join(NETPLAN_DIR, "90-iosbackup-wifi.yaml")


def _run(args, timeout=90):
    """Run a command; return (rc, combined_output). Never raises."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except FileNotFoundError:
        return 127, f"{args[0]} not found"
    except subprocess.TimeoutExpired:
        return 124, "timed out"
    except Exception as e:  # pragma: no cover - defensive
        return 1, str(e)


def get_wifi_interface():
    """Return the wireless interface name (e.g. wlan0), or None.

    Reads /sys/class/net/*/wireless, which exists only for wireless devices — no
    external tool required."""
    try:
        for path in sorted(glob.glob("/sys/class/net/*/wireless")):
            name = path.split(os.sep)[-2]
            if name != "ap0":           # the device's own hotspot (hotspot.py)
                return name
    except Exception:
        pass
    return None


# WiFi default-route metric. Higher = lower priority. We set it ABOVE the
# iPhone USB tether's metric (systemd-networkd's DHCP default is 1024) so that:
#   * when the iPhone hotspot is up, its route (1024) wins — traffic uses it;
#   * when the iPhone is unplugged, WiFi's route is the only one and takes over;
#   * WiFi keeps a stable, dedicated metric, so plugging/unplugging the iPhone
#     no longer disturbs (and drops) the WiFi default route.
WIFI_ROUTE_METRIC = 1500


def build_netplan(networks, iface):
    """Build the YAML for the managed netplan file. Pure and unit-testable.

    networks: list of {nickname, ssid, password}. Open networks (no password)
    become an empty access-point mapping."""
    aps = {}
    for net in networks:
        ssid = (net.get("ssid") or "").strip()
        if not ssid:
            continue
        password = net.get("password") or ""
        aps[ssid] = {"password": password} if password else {}
    # No explicit `renderer`: our file merges with the OS's own netplan files, and
    # declaring a global renderer risks a conflict. systemd-networkd is the active
    # default on this device, so the merged result uses it regardless.
    doc = {
        "network": {
            "version": 2,
            "wifis": {
                iface: {
                    "dhcp4": True,
                    "optional": True,   # don't block boot when WiFi is absent
                    # Stable metric so the iPhone hotspot is preferred when present
                    # and WiFi isn't dropped as the iPhone connects/disconnects.
                    "dhcp4-overrides": {"route-metric": WIFI_ROUTE_METRIC},
                    # The OS's own netplan file may set dhcp6: true on this
                    # interface (Armbian does). networkd needs one metric for
                    # both, and netplan rejects the merged config otherwise.
                    "dhcp6-overrides": {"route-metric": WIFI_ROUTE_METRIC},
                    "access-points": aps,
                }
            },
        }
    }
    return yaml.safe_dump(doc, default_flow_style=False, sort_keys=False,
                          allow_unicode=True)


def _write_managed(content):
    os.makedirs(os.path.dirname(MANAGED_FILE), exist_ok=True)
    tmp = MANAGED_FILE + ".tmp"
    with open(tmp, "w") as f:
        f.write(content)
    os.chmod(tmp, 0o600)   # netplan requires private perms for files with PSKs
    os.replace(tmp, MANAGED_FILE)


def _restore(prev):
    """Put the managed file back to its previous content (or remove it)."""
    try:
        if prev is None:
            if os.path.exists(MANAGED_FILE):
                os.remove(MANAGED_FILE)
        else:
            _write_managed(prev)
    except Exception:
        pass


def _apply_failed(prev, out):
    """Roll back after a failed `netplan apply` and build the failure message.

    Restores the previous managed file and re-applies it. When that rollback
    apply also fails, the device may have no working WiFi config at all — the
    message says so explicitly, because the original error alone would hide it."""
    _restore(prev)
    rc, _ = _run(["netplan", "apply"], timeout=90)
    msg = f"netplan apply failed: {out[:200]}"
    if rc != 0:
        msg += " — rollback also failed, WiFi may be down"
    return False, msg


def apply_networks(networks):
    """Write the managed netplan file and apply it. Returns (ok, message).

    Validates with `netplan generate` first and restores the previous managed
    file (re-applying it) on any failure, so a bad config can't drop networking."""
    iface = get_wifi_interface()
    if not iface:
        return False, "No wireless interface found."

    nets = [n for n in networks if (n.get("ssid") or "").strip()]

    prev = None
    if os.path.exists(MANAGED_FILE):
        try:
            with open(MANAGED_FILE) as f:
                prev = f.read()
        except Exception:
            prev = None

    # No networks left: stop managing WiFi (remove our file) and re-apply.
    if not nets:
        try:
            if os.path.exists(MANAGED_FILE):
                os.remove(MANAGED_FILE)
        except Exception as e:
            return False, f"Could not remove netplan config: {e}"
        rc, out = _run(["netplan", "apply"], timeout=90)
        if rc != 0:
            return _apply_failed(prev, out)
        return True, "No WiFi networks configured."

    try:
        _write_managed(build_netplan(nets, iface))
    except Exception as e:
        return False, f"Could not write netplan config: {e}"

    rc, out = _run(["netplan", "generate"], timeout=30)
    if rc != 0:
        _restore(prev)
        return False, f"netplan config invalid: {out[:200]}"

    rc, out = _run(["netplan", "apply"], timeout=90)
    if rc != 0:
        return _apply_failed(prev, out)   # bring the previous config back up

    let_connect()       # `netplan apply` alone does not undo hold_off
    return True, f"Applied {len(nets)} network(s) on {iface}."


def _wpa(iface, *cmd):
    return _run(["wpa_cli", "-i", iface, *cmd], timeout=5)


def hold_off():
    """Disconnect WiFi and keep every network from connecting. True if it had to act.

    This tells wpa_supplicant, and leaves the netplan files alone: a network the OS
    file defines would otherwise connect again. The interface stays up, which the
    hotspot needs. wpa_supplicant forgets it on a restart, so it has to be repeated.
    """
    iface = get_wifi_interface()
    if not iface:
        return False
    rc, out = _wpa(iface, "status")
    state = next((ln.split("=", 1)[1].strip() for ln in out.splitlines()
                  if ln.startswith("wpa_state=")), "")
    if rc != 0 or state in ("", "DISCONNECTED", "INACTIVE", "INTERFACE_DISABLED"):
        return False
    _wpa(iface, "disable_network", "all")
    _wpa(iface, "disconnect")
    return True


def let_connect():
    """Undo hold_off. Harmless when WiFi was not held off."""
    iface = get_wifi_interface()
    if iface:
        _wpa(iface, "enable_network", "all")
        _wpa(iface, "reconnect")


def current_ssid(iface=None):
    """Currently-associated SSID, or None. Tries iwgetid, then iw, then wpa_cli —
    no dependency on NetworkManager. wpa_cli is always present (wpa_supplicant)."""
    iface = iface or get_wifi_interface()

    rc, out = _run(["iwgetid", iface, "-r"] if iface else ["iwgetid", "-r"], timeout=5)
    if rc == 0 and out.strip():
        return out.strip()

    if iface:
        rc, out = _run(["iw", "dev", iface, "link"], timeout=5)
        if rc == 0:
            for line in out.splitlines():
                line = line.strip()
                if line.startswith("SSID:"):
                    ssid = line[len("SSID:"):].strip()
                    if ssid:
                        return ssid

        rc, out = _run(["wpa_cli", "-i", iface, "status"], timeout=5)
        if rc == 0:
            for line in out.splitlines():
                if line.startswith("ssid="):
                    ssid = line[len("ssid="):].strip()
                    if ssid:
                        return ssid
    return None


def scan_and_connect(networks, wait=16):
    """Re-apply the config (forcing wpa_supplicant to scan and associate to any
    configured network in range) and wait for an association. Returns (ok, message).
    The connected-SSID message is filled by the caller so it can add the nickname."""
    ok, msg = apply_networks(networks)
    if not ok:
        return False, msg
    iface = get_wifi_interface()
    waited = 0
    while waited < wait:
        ssid = current_ssid(iface)
        if ssid:
            return True, ssid
        time.sleep(2)
        waited += 2
    return False, "No configured network came into range."
