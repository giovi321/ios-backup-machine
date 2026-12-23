#!/usr/bin/env python3
"""
hotspot.py - The device's own WiFi network, for when nothing else connects it.

With no iPhone plugged in and no saved WiFi in range, the web UI cannot be reached
at all. The display daemon then opens a hotspot: an access point on a second
interface next to the normal one, so the normal one keeps looking for saved
networks meanwhile. It runs on wpa_supplicant, which the OS already has, and
systemd-networkd gives it its address and DHCP (config/05-iosbackup-hotspot.network).

It hands out no router and no DNS server, so a phone that joins keeps using its
mobile data for the internet. Of the device itself only the web UI and SSH, which
both ask for a login, can be reached.
"""
import hashlib
import os
import secrets
import shutil
import subprocess
import time

IFACE = "ap0"
ADDRESS = "10.42.0.1"
_CLIENTS = "10.42.0."
RUN_DIR = "/run/iosbackup-hotspot"
FREQUENCY = 2437             # channel 6, allowed everywhere

OFFLINE_SEC = 60             # no iPhone and no WiFi for this long before it starts
RETRY_SEC = 300              # after a failed start

# Without characters that are easy to mix up on the display.
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def new_password():
    def part():
        return "".join(secrets.choice(_ALPHABET) for _ in range(4))
    return f"{part()}-{part()}"


def new_name():
    return "iosbackup-" + secrets.token_hex(2).upper()


def usable(name, password):
    """Whether WPA2 accepts them: a name of 1 to 32 bytes, a password of 8 to 63
    printable ASCII characters."""
    return (isinstance(name, str) and 1 <= len(name.encode("utf-8")) <= 32
            and isinstance(password, str) and 8 <= len(password) <= 63
            and all(32 <= ord(c) < 127 for c in password))


def is_up():
    return os.path.exists(f"/sys/class/net/{IFACE}")


def is_client(address):
    """True for a request that came in over the hotspot."""
    return bool(address) and address.startswith(_CLIENTS) and is_up()


def join_text(name, password):
    """What the QR code on the display holds, so that a phone camera can join."""
    def esc(s):
        return "".join("\\" + c if c in '\\;,":' else c for c in s)
    return f"WIFI:T:WPA;S:{esc(name)};P:{esc(password)};;"


class Policy:
    """Decides when the hotspot should run."""

    def __init__(self):
        self._offline_since = None

    def wanted(self, now, *, enabled, iphone, wifi, busy, running):
        """``busy`` (a backup, sync or update) keeps it from starting but does not
        stop it."""
        if not enabled or iphone or wifi:
            self._offline_since = None
            return False
        if running:
            return True
        if busy:
            self._offline_since = None
            return False
        if self._offline_since is None:
            self._offline_since = now
        return now - self._offline_since >= OFFLINE_SEC


def _run(cmd, timeout=10):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


def _supplicant_config(name, password):
    # Both as hex, which needs no quoting whatever they contain.
    psk = hashlib.pbkdf2_hmac("sha1", password.encode(), name.encode("utf-8"), 4096, 32)
    return (f"ctrl_interface={RUN_DIR}/ctrl\n"
            "ap_scan=2\n"
            "network={\n"
            f"    ssid={name.encode('utf-8').hex()}\n"
            "    mode=2\n"
            f"    frequency={FREQUENCY}\n"
            "    key_mgmt=WPA-PSK\n"
            "    proto=RSN\n"
            "    pairwise=CCMP\n"
            "    group=CCMP\n"
            f"    psk={psk.hex()}\n"
            "}\n")


def _wait_for(check, seconds):
    deadline = time.monotonic() + seconds
    while True:
        if check():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.5)


def _set_firewall(web_port=None):
    """Let hotspot clients reach only DHCP, SSH and the web UI. Without a port, remove
    the rules. Returns False when they could not be set."""
    chain = "IOSBACKUP-HOTSPOT"
    jump = ["INPUT", "-i", IFACE, "-j", chain]
    while _run(["iptables", "-w", "-D", *jump])[0] == 0:
        pass
    _run(["iptables", "-w", "-F", chain])
    _run(["iptables", "-w", "-X", chain])
    if web_port is None:
        return True
    rules = [["-p", "udp", "--dport", "67", "-j", "ACCEPT"],
             ["-p", "tcp", "--dport", "22", "-j", "ACCEPT"],
             ["-p", "tcp", "--dport", str(web_port), "-j", "ACCEPT"],
             ["-p", "icmp", "-j", "ACCEPT"],
             ["-j", "DROP"]]
    return (_run(["iptables", "-w", "-N", chain])[0] == 0
            and all(_run(["iptables", "-w", "-A", chain, *r])[0] == 0 for r in rules)
            and _run(["iptables", "-w", "-I", *jump])[0] == 0)


class Radio:
    """Turns the access point on and off."""

    def __init__(self):
        self._proc = None

    def running(self):
        return self._proc is not None and self._proc.poll() is None and is_up()

    def _transmitting(self):
        _, out = _run(["wpa_cli", "-p", f"{RUN_DIR}/ctrl", "-i", IFACE, "status"], 5)
        return "wpa_state=COMPLETED" in out

    @staticmethod
    def _has_address():
        return ADDRESS in _run(["ip", "-4", "-o", "addr", "show", "dev", IFACE], 5)[1]

    def start(self, wifi_iface, name, password, web_port=8080):
        """Returns None, or what went wrong. Leaves nothing behind on failure."""
        self.stop()
        try:
            error = (self._start(wifi_iface, name, password) if _set_firewall(web_port)
                     else "cannot set the firewall rules that protect it")
        except OSError as e:
            error = str(e)
        if error:
            self.stop()
        return error

    def _start(self, wifi_iface, name, password):
        rc, out = _run(["iw", "dev", wifi_iface, "interface", "add", IFACE, "type", "__ap"])
        if rc != 0:
            return f"cannot create {IFACE}: {out.strip()[:200]}"
        os.makedirs(RUN_DIR, mode=0o700, exist_ok=True)
        conf = os.path.join(RUN_DIR, "wpa.conf")
        fd = os.open(conf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(_supplicant_config(name, password))
        self._proc = subprocess.Popen(
            ["wpa_supplicant", "-i", IFACE, "-D", "nl80211", "-c", conf],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not _wait_for(lambda: self._proc.poll() is not None or self._transmitting(), 10) \
                or self._proc.poll() is not None:
            return "the WiFi chip did not start the access point"
        if not _wait_for(self._has_address, 5):
            # Right after an update networkd has not read our .network file yet.
            _run(["networkctl", "reload"])
            if not _wait_for(self._has_address, 8):
                return f"{IFACE} got no address"
        return None

    def stop(self):
        """Safe to call at any time, also to clear what an earlier process left."""
        if self._proc is not None:
            if self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(5)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait(5)
            self._proc = None
        elif is_up():
            # wpa_supplicant of a daemon that died without stopping it.
            _run(["wpa_cli", "-p", f"{RUN_DIR}/ctrl", "-i", IFACE, "terminate"], 5)
        if is_up():
            _run(["iw", "dev", IFACE, "del"])
        _set_firewall(None)
        shutil.rmtree(RUN_DIR, ignore_errors=True)
