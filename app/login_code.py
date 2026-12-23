#!/usr/bin/env python3
"""
login_code.py - One-time login codes shown on the e-ink display.

The web UI makes and checks the codes. The display daemon only draws the current
one, which it reads from a file in RUNTIME_DIR. In the other direction the daemon
reports that the display works, so the web UI knows whether a code can be seen at
all and falls back to the password when it cannot.

Both files carry times of the monotonic clock, which all processes share and which
does not jump when NTP sets the time of day. That clock restarts at boot and
RUNTIME_DIR may outlive one, so both files also name the boot they belong to.

A code is never written to a log.
"""
import hmac
import json
import os
import secrets
import threading
import time

import logutil

CODE_FILE = os.path.join(logutil.RUNTIME_DIR, "login_code.json")
DISPLAY_FILE = os.path.join(logutil.RUNTIME_DIR, "display_ok.json")
LIFT_FILE = os.path.join(logutil.RUNTIME_DIR, "login_limits_lifted.json")

LIFETIME_SEC = 120
MAX_WRONG = 5                # wrong entries before a code is cancelled
BLOCK_SEC = 60               # no new code for this long after that
MAX_CODES = 3                # new codes allowed per window
WINDOW_SEC = 600
DISPLAY_BEAT_SEC = 10        # how often the daemon reports a working display
DISPLAY_STALE_SEC = 30       # and how old that report may be


def _boot_id():
    try:
        with open("/proc/sys/kernel/random/boot_id") as f:
            return f.read().strip()
    except OSError:
        return ""


def _write(path, data):
    """Replace ``path`` in one step, readable by its owner only."""
    tmp = f"{path}.tmp.{os.getpid()}"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            os.remove(tmp)       # a leftover would keep its own permissions
        except OSError:
            pass
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({**data, "boot": _boot_id()}, f)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def _read(path):
    """The record in ``path``, or {} when missing, damaged or from another boot."""
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) and data.get("boot") == _boot_id() else {}
    except (OSError, ValueError):
        return {}


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# --- display daemon side ------------------------------------------------------------

def report_display(working):
    """Called by the daemon: the display paints, or it does not."""
    if working:
        _write(DISPLAY_FILE, {"at": time.monotonic()})
    else:
        _remove(DISPLAY_FILE)


def lift_limits():
    """Called by the daemon when the button is pressed: allow new codes again.

    Anyone on the network can use up the codes, and this is how the owner, who is
    the one at the device, gets in all the same."""
    _write(LIFT_FILE, {})


def current_code():
    """The code to draw: {id, code, until, left} with ``left`` in seconds, or None."""
    data = _read(CODE_FILE)
    code, expires = data.get("code"), data.get("expires")
    if not isinstance(code, str) or not _is_number(expires):
        return None
    left = expires - time.monotonic()
    if not 0 < left <= LIFETIME_SEC:
        return None
    return {"id": data.get("id"), "code": f"{code[:3]} {code[3:]}",
            "until": str(data.get("until") or ""), "left": left}


# --- web UI side ----------------------------------------------------------------------

def display_working():
    at = _read(DISPLAY_FILE).get("at")
    return _is_number(at) and 0 <= time.monotonic() - at <= DISPLAY_STALE_SEC


class LoginCodes:
    """The one code that can be valid at a time, and the limits on guessing it.

    Kept in memory: only the web UI process checks codes, and a restart of it
    leaves no valid code behind."""

    def __init__(self):
        self._lock = threading.Lock()
        self._code = None
        self._expires = 0.0
        self._until = ""
        self._wrong = 0
        self._blocked_until = 0.0
        self._issued = []

    def _drop(self):
        self._code = None
        _remove(CODE_FILE)

    def _valid(self, now):
        if self._code is not None and now >= self._expires:
            self._drop()
        return self._code is not None

    def request(self):
        """Put a code on the display, or keep the one that is still valid.

        {"state": "shown", "until": "21:42"}, {"state": "blocked", "wait": seconds},
        or {"state": "failed"} when the display cannot be given a code."""
        with self._lock:
            now = time.monotonic()
            if self._valid(now):
                return {"state": "shown", "until": self._until}
            if _read(LIFT_FILE):
                self._blocked_until, self._issued = 0.0, []
            _remove(LIFT_FILE)
            self._issued = [t for t in self._issued if now - t < WINDOW_SEC]
            wait = self._blocked_until - now
            if len(self._issued) >= MAX_CODES:
                wait = max(wait, self._issued[0] + WINDOW_SEC - now)
            if wait > 0:
                return {"state": "blocked", "wait": int(wait) + 1}
            code = f"{secrets.randbelow(1000000):06d}"
            until = time.strftime("%H:%M", time.localtime(time.time() + LIFETIME_SEC))
            if not _write(CODE_FILE, {"id": secrets.token_hex(8), "code": code,
                                      "expires": now + LIFETIME_SEC, "until": until}):
                return {"state": "failed"}
            self._code, self._expires, self._until = code, now + LIFETIME_SEC, until
            self._wrong = 0
            self._issued.append(now)
            return {"state": "shown", "until": until}

    def check(self, entry):
        """"ok", "wrong", "cancelled" (too many wrong entries) or "expired"."""
        digits = "".join(c for c in str(entry) if c in "0123456789")
        with self._lock:
            now = time.monotonic()
            if not self._valid(now):
                return "expired"
            if hmac.compare_digest(digits, self._code):
                self._drop()
                return "ok"
            self._wrong += 1
            if self._wrong >= MAX_WRONG:
                self._drop()
                self._blocked_until = now + BLOCK_SEC
                return "cancelled"
            return "wrong"

    def cancel(self):
        """Take a code off the display, for example one left by an earlier process."""
        with self._lock:
            self._drop()
