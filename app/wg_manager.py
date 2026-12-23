#!/usr/bin/env python3
"""wg_manager.py - WireGuard client management."""
import os, sys, subprocess, time
import yaml
import wg_crypto

CONFIG_PATH = os.getenv("IOSBACKUP_CONFIG", "/root/iosbackupmachine/config.yaml")


def _full_tunnel_enabled():
    try:
        with open(CONFIG_PATH) as f:
            cfg = yaml.safe_load(f) or {}
        return bool(cfg.get("wireguard", {}).get("full_tunnel"))
    except Exception:
        return False


# A dedicated fwmark bit for the "answer LAN connections over the LAN" exception.
# Must not collide with wg's own fwmark (0xca6c), so a high bit is used.
LAN_FWMARK = 0x40000
_LAN_RULE_PRIO = "5000"   # evaluated before wg's catch-all rule (~32765)


def _run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, timeout=5).returncode
    except Exception:
        return 1


def _remove_lan_bypass():
    """Delete wg-quick's `ip rule ... suppress_prefixlength 0` (v4 + v6), which is
    what lets same-subnet/local destinations skip the tunnel. Returns count removed."""
    removed = 0
    for base in (["ip", "rule", "del"], ["ip", "-6", "rule", "del"]):
        for _ in range(8):   # there can be several instances; remove them all
            if _run(base + ["table", "main", "suppress_prefixlength", "0"]) != 0:
                break
            removed += 1
    return removed


def _lan_exception_specs(iface):
    """iptables rule specs (table, chain, *args) that keep inbound LAN connections
    answerable over the LAN instead of the tunnel."""
    m = hex(LAN_FWMARK)
    return [
        # Mark NEW connections arriving on any non-VPN interface (WiFi, iPhone USB…).
        ("mangle", "PREROUTING", "!", "-i", iface, "-m", "conntrack", "--ctstate", "NEW",
         "-j", "CONNMARK", "--set-xmark", f"{m}/{m}"),
        # Stamp the connection's mark onto reply packets so the ip rule below sees it.
        # --mask touches only our bit, leaving wg's fwmark on its own packets intact.
        ("mangle", "OUTPUT", "-j", "CONNMARK", "--restore-mark", "--mask", m),
    ]


def _apply_lan_access_exception(iface):
    """Let SSH / the web UI stay reachable from the local network while full_tunnel
    routes everything else through the VPN: replies to connections that arrived on a
    non-VPN interface go back out via the main table (the LAN), not the tunnel.
    Idempotent (append only if absent; re-add the ip rule cleanly)."""
    m = hex(LAN_FWMARK)
    for table, chain, *spec in _lan_exception_specs(iface):
        if _run(["iptables", "-t", table, "-C", chain, *spec]) != 0:
            _run(["iptables", "-t", table, "-A", chain, *spec])
    for _ in range(4):
        if _run(["ip", "rule", "del", "fwmark", f"{m}/{m}", "table", "main",
                 "priority", _LAN_RULE_PRIO]) != 0:
            break
    _run(["ip", "rule", "add", "fwmark", f"{m}/{m}", "table", "main",
          "priority", _LAN_RULE_PRIO])


def _clear_lan_access_exception(iface):
    m = hex(LAN_FWMARK)
    for _ in range(4):
        if _run(["ip", "rule", "del", "fwmark", f"{m}/{m}", "table", "main",
                 "priority", _LAN_RULE_PRIO]) != 0:
            break
    for table, chain, *spec in _lan_exception_specs(iface):
        for _ in range(4):
            if _run(["iptables", "-t", table, "-D", chain, *spec]) != 0:
                break


def enforce_full_tunnel(iface="wg0"):
    """Route all traffic through the VPN while keeping the device reachable locally.

    1. Remove wg-quick's LAN-access bypass so even same-subnet destinations (e.g. a
       sync server whose IP overlaps the WiFi subnet) use the tunnel. wg's own
       fwmark'd handshake still uses the main table, so the link stays up.
    2. Install a connection-mark exception so inbound LAN connections (SSH, web UI)
       are answered over the LAN — local access keeps working.

    Best-effort and idempotent; re-applied on every connect (from start_wireguard),
    so it survives reconnects after errors/disconnects. Returns bypass rules removed."""
    removed = _remove_lan_bypass()
    _apply_lan_access_exception(iface)
    print(f"[WG] Full tunnel enforced (removed {removed} bypass rule(s); LAN access kept)",
          flush=True)
    return removed


def clear_full_tunnel(iface="wg0"):
    """Undo the LAN-access exception (when full_tunnel is off or on disconnect). The
    wg-quick LAN bypass is restored by wg-quick itself on the next connect."""
    _clear_lan_access_exception(iface)


def is_interface_up(iface="wg0"):
    try:
        return subprocess.run(["ip", "link", "show", iface], capture_output=True, text=True, timeout=5).returncode == 0
    except Exception:
        return False

def latest_handshake(iface="wg0"):
    """Newest peer handshake as a unix epoch (int), 0 if none has completed, or
    None when the handshake state could not be read (wg missing, error, timeout).

    A wg interface can exist ('up') without ever handshaking — e.g. brought up
    while the endpoint is unreachable, or before the clock is NTP-synced (a wrong
    clock makes the server reject the handshake). 0 means 'up but not actually
    connected'; any positive value means at least one handshake succeeded. None
    is deliberately distinct from 0: the probe itself failed, which says nothing
    about the tunnel, so callers must not treat it as 'no handshake'."""
    try:
        r = subprocess.run(["wg", "show", iface, "latest-handshakes"],
                           capture_output=True, text=True, timeout=5)
        if r.returncode != 0:
            return None
        best = 0
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2:
                try:
                    best = max(best, int(parts[-1]))
                except ValueError:
                    pass
        return best
    except Exception:
        return None

# Seconds between keepalive packets on a peer that has none configured. Without
# them an idle tunnel sends nothing, the NAT in front of the device (a phone's
# mobile network above all) forgets the mapping, and the device can no longer be
# reached from the VPN although both ends still count the tunnel as up.
KEEPALIVE_SEC = 25
# WireGuard renews a session that carries traffic every 2 minutes and discards it
# after 3. With keepalives always flowing, no renewal for this long means that the
# other side is not answering.
HANDSHAKE_DEAD_SEC = 300


def handshake_limit(interval=KEEPALIVE_SEC):
    """How old the last handshake may be before the tunnel counts as dead, for a
    peer that sends a keepalive every ``interval`` seconds."""
    return max(HANDSHAKE_DEAD_SEC, 180 + 2 * interval)


def _keepalives(iface):
    """[(peer, seconds)] with 0 for a peer without keepalive, or None when unreadable."""
    try:
        r = subprocess.run(["wg", "show", iface, "persistent-keepalive"],
                           capture_output=True, text=True, timeout=5)
        if r.returncode != 0:
            return None
        rows = [ln.split() for ln in r.stdout.splitlines()]
        return [(p[0], int(p[1]) if p[1].isdigit() else 0) for p in rows if len(p) == 2]
    except Exception:
        return None


def ensure_keepalive(iface="wg0"):
    """Turn keepalives on for peers that have none; a value from the user's own
    config is left alone. Only the running interface changes, never the stored
    config. Returns the longest interval in use, or None when it is unknown, in
    which case the age of a handshake proves nothing."""
    peers = _keepalives(iface)
    if not peers:
        return None
    for peer, seconds in peers:
        if seconds == 0 and _run(["wg", "set", iface, "peer", peer,
                                  "persistent-keepalive", str(KEEPALIVE_SEC)]) != 0:
            return None
    return max(seconds or KEEPALIVE_SEC for _, seconds in peers)


def _output(cmd):
    """stdout of a command, or None when it failed."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        return r.stdout if r.returncode == 0 else None
    except Exception:
        return None


def _tunnel_mark(iface):
    """The fwmark wg-quick sets when all traffic goes through the tunnel, or None."""
    mark = (_output(["wg", "show", iface, "fwmark"]) or "").strip()
    return mark if mark.startswith("0x") else None


def _full_families(iface):
    """["-4", "-6"], or the ones wg-quick made routing rules for: the peers must be
    allowed all addresses, and the config must not name a routing table of its own."""
    allowed = _output(["wg", "show", iface, "allowed-ips"])
    if allowed is None:
        return []
    try:
        with open(f"/etc/wireguard/{iface}.conf") as f:
            for ln in f:
                key, _, value = ln.partition("=")
                if key.strip().lower() == "table" and value.split("#")[0].strip() != "auto":
                    return []
    except OSError:
        pass
    words = allowed.split()
    return [family for family, everything in (("-4", "0.0.0.0/0"), ("-6", "::/0"))
            if everything in words]


def _broken_families(iface, mark):
    broken = []
    for family in _full_families(iface):
        rules = _output(["ip", family, "rule", "show"])
        if rules is not None and not any(
                "not from all" in ln and f"fwmark {mark} " in ln for ln in rules.splitlines()):
            broken.append(family)
    return broken


def routing_broken(iface="wg0"):
    """True when all traffic should go through the tunnel but the rule that sends it
    there is gone.

    The interface then stays up and the internet still works, past the tunnel, while
    nothing on the VPN can reach the device any more. systemd-networkd deletes the
    rule on a reload unless it is told not to (config/networkd-iosbackupmachine.conf)."""
    mark = _tunnel_mark(iface)
    return mark is not None and bool(_broken_families(iface, mark))


def repair_routing(iface="wg0"):
    """Put back the rules wg-quick and start_wireguard set up. Returns True when the
    tunnel carries the traffic again."""
    mark = _tunnel_mark(iface)
    if mark is None:
        return False
    table = str(int(mark, 16))
    full_tunnel = _full_tunnel_enabled()
    for family in _broken_families(iface, mark):
        _run(["ip", family, "route", "replace", "default", "dev", iface, "table", table])
        _run(["ip", family, "rule", "add", "not", "fwmark", mark, "table", table])
        if not full_tunnel:
            _run(["ip", family, "rule", "add", "table", "main", "suppress_prefixlength", "0"])
    if full_tunnel:
        _apply_lan_access_exception(iface)
    return not routing_broken(iface)


def is_connected(iface="wg0", now=None):
    """True when the VPN answers, not merely when its interface exists.

    False when the interface is missing, has never completed a handshake, its last
    one is too old, or traffic is not routed into it. When the handshake or the
    keepalive setting cannot be read, falls back to whether the interface exists: a failed probe is not a
    failed tunnel."""
    if not is_interface_up(iface):
        return False
    ts = latest_handshake(iface)
    if ts is None:
        return True
    if ts == 0 or routing_broken(iface):
        return False
    peers = _keepalives(iface)
    if not peers or any(seconds == 0 for _, seconds in peers):
        return True     # an idle tunnel without keepalive has old handshakes and is fine
    now = time.time() if now is None else now
    return now - ts <= handshake_limit(max(seconds for _, seconds in peers))


class DeadTunnelDetector:
    """Tells the reconnect loop when a tunnel that used to work has died.

    Measures how long the handshake has not changed on the monotonic clock instead
    of comparing its timestamp with the time of day, so an NTP step cannot make a
    healthy tunnel look dead."""

    def __init__(self):
        self._handshake = None
        self._since = None

    def reset(self):
        self._handshake = self._since = None

    def is_dead(self, handshake, now, limit):
        if handshake != self._handshake or self._since is None:
            self._handshake, self._since = handshake, now
            return False
        return now - self._since > limit


def can_reconnect():
    """Whether the stored config can be decrypted right now.

    With the config locked to the iPhone, a tunnel taken down while the phone is
    away could not be brought up again."""
    try:
        return bool((wg_crypto.decrypt_wg_config() or {}).get("wg_conf"))
    except Exception:
        return False


def start_wireguard(iface="wg0", passphrase=None):
    """Decrypt WireGuard config and bring up the interface.
    Returns (success: bool, error: str or None). On success, error is None, or a
    warning string when the tunnel came up but full-tunnel enforcement failed —
    routing may be half-applied, so callers should surface it rather than treat
    the connect as clean."""
    cfg = wg_crypto.decrypt_wg_config(passphrase=passphrase)
    if not cfg:
        serial = wg_crypto.get_iphone_serial()
        udid = wg_crypto.get_iphone_udid()
        if not udid:
            return False, "Cannot decrypt: no iPhone connected."
        elif not serial:
            return False, "iPhone connected but cannot read serial number. Unlock the iPhone and tap Trust."
        else:
            return False, "Decryption failed. Was the config encrypted with a different iPhone or passphrase?"

    wg_conf = cfg.get("wg_conf", "")
    if not wg_conf:
        return False, "Encrypted config is empty (no wg_conf key)."

    conf_path = f"/etc/wireguard/{iface}.conf"
    try:
        os.makedirs("/etc/wireguard", exist_ok=True)
        with open(conf_path, "w") as f:
            f.write(wg_conf)
        os.chmod(conf_path, 0o600)
    except Exception as e:
        return False, f"Cannot write config to {conf_path}: {e}"

    try:
        r = subprocess.run(["wg-quick", "up", iface], capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            ensure_keepalive(iface)
            # Force every connect (incl. reconnects after errors/disconnects) to
            # route everything through the tunnel when full_tunnel is enabled,
            # while keeping local SSH / web UI access. Otherwise clear any leftover.
            warning = None
            try:
                if _full_tunnel_enabled():
                    enforce_full_tunnel(iface)
                else:
                    clear_full_tunnel(iface)
            except Exception as e:
                warning = (f"full-tunnel rule enforcement failed: {e} — the tunnel is "
                           f"up but routing may be half-applied")
                print(f"[WG] WARNING: {warning}", flush=True)
            return True, warning
        else:
            # wg-quick prints commands to stderr; the actual error is usually the last few lines
            output = (r.stderr or "") + (r.stdout or "")
            # Extract only the last meaningful lines (skip the [#] command echo lines)
            lines = [ln for ln in output.strip().splitlines() if not ln.startswith("[#]")]
            err = "\n".join(lines[-5:]) if lines else output.strip()[-500:]
            return False, f"wg-quick failed: {err}"
    except FileNotFoundError:
        return False, "wg-quick not found. Install wireguard-tools."
    except subprocess.TimeoutExpired:
        return False, "wg-quick timed out after 30s."
    except Exception as e:
        return False, f"Unexpected error: {e}"

def stop_wireguard(iface="wg0"):
    try:
        clear_full_tunnel(iface)   # remove the LAN-access exception rules
    except Exception as e:
        print(f"[WG] WARNING: could not clear full-tunnel rules before "
              f"disconnect: {e} — stale iptables/ip rules may linger", flush=True)
    try:
        return subprocess.run(["wg-quick", "down", iface], capture_output=True, text=True, timeout=15).returncode == 0
    except Exception:
        return False

def get_wireguard_status(iface="wg0"):
    if not is_interface_up(iface):
        return {"up": False, "connected": False}
    try:
        r = subprocess.run(["wg", "show", iface], capture_output=True, text=True, timeout=5)
        return {"up": True, "connected": is_connected(iface), "details": r.stdout.strip()}
    except Exception:
        return {"up": True, "connected": is_connected(iface), "details": ""}
