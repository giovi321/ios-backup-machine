#!/usr/bin/env python3
"""Render the e-ink screens shown in the README and the docs.

Every picture is drawn by the daemon's own Panel.draw with made-up data, so it
matches the display pixel for pixel. Run from anywhere:

    python docs/scripts/render_screens.py

It needs the packages from requirements.txt and requirements-dev.txt, no
e-paper hardware.
"""
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "public" / "assets" / "images"
FONT = str(ROOT / "assets" / "UbuntuMono-Regular.ttf")
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "tests")]
sys.dont_write_bytecode = True

from PIL import Image, ImageDraw, ImageFont

from test_daemon_hardening import ibm   # loads the daemon without the hardware
from test_panel import FakeEPD

NOW = datetime(2026, 12, 23, 21, 40)
OWNER = ["Property of Titius Caius", "If found: +41 00 000 00 00"]


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def font(size):
    return ImageFont.truetype(FONT, size)


ibm.font = font
ibm.F_SM = ibm.F_MD = ibm.F_LG = font(12)
ibm.F_14 = font(14)
ibm.F_HINT = font(10)
ibm.epd2in13_V4.EPD = lambda: FakeEPD([])
ibm.CFG["owner_lines"] = OWNER
ibm.CFG["orientation"] = "landscape_right"
ibm.datetime = FixedClock
ibm.get_connection_line = lambda: "Net: WiFi Home"
ibm.get_ip_addr = lambda: "192.168.1.50"
ibm.get_vpn_status = lambda: "VPN: connected"
ibm.get_last_backup_str = lambda: "21:12 / 23 Dec 2026"
ibm.get_last_sync_str = lambda: "OK 21:30 / 23 Dec 2026"
ibm.get_soc_temp = lambda: 44.0
ibm.get_free_disk_pct = lambda: 39.0

ONLINE = dict(vpn=True, internet=True, wifi=True, iphone="absent")
PHONE = dict(ONLINE, iphone="trusted")
OFFLINE = dict(vpn=False, internet=False, wifi=False, iphone="absent")

DONE_AT = NOW.strftime("%H:%M / %d %b %Y")
SYNC_PROGRESS = (f"Syncing to remote server...\n"
                 f"{ibm.fmt_bytes(21 * 1024**3)} / {ibm.fmt_bytes(50 * 1024**3)} | 8.20MB/s")
SYNC_ERROR = ibm._sync_manager.build_failure(
    "ssh_connection_failed",
    detail="Sync server unreachable (nas.example.com).")["message"]
COMPLETE = "\n".join([f"Backup completed at {DONE_AT}.", "39% memory usage.", "  "] + OWNER)

# file name -> (status icons, arguments the daemon passes to Panel.draw)
SCREENS = {
    "idle": (ONLINE, dict(screen="boot")),
    "info": (ONLINE, dict(screen="info", info_lines=ibm.build_button_info_lines())),
    "backup-running": (PHONE, dict(
        subtitle="Backing up (encrypted)...\nPrevious: 23 dec 21:12", percent=43)),
    "backup-complete": (PHONE, dict(
        screen="complete", center_block=COMPLETE, show_header=False, animate=False)),
    "backup-stopped": (PHONE, dict(
        subtitle="Backup stopped.\nBackup drive disappeared (marker file gone)",
        animate=False)),
    "interrupted": (ONLINE, dict(screen="interrupted", subtitle=DONE_AT)),
    "sync-running": (ONLINE, dict(subtitle=SYNC_PROGRESS, percent=42)),
    "sync-failed": (ONLINE, dict(
        screen="complete", center_block=f"Sync failed\n{SYNC_ERROR[:60]}", animate=False)),
    "hotspot": (OFFLINE, dict(screen="hotspot", hotspot_info={
        "ssid": "iosbackup-7F3A", "password": "k7mp-29xd", "address": "10.42.0.1:8080"})),
    "one-time-code": (OFFLINE, dict(screen="code", code={"code": "482 913", "until": "21:42"})),
    "updating": (ONLINE, dict(screen="updating")),
    "power-off": (ONLINE, dict(screen="owner")),
}

# Screens that also get a captioned card, for the galleries
CARDS = {
    "backup-running": "Backup running",
    "idle": "Idle, with owner details",
    "info": "One tap: system info",
    "hotspot": "Hotspot: scan to join",
    "one-time-code": "One-time login code",
}

SCALE = 3     # whole pixels only, so the edges stay sharp
BEZEL = 16
CHIN = 52     # room for the caption under the screen
SMOOTH = 4    # oversampling for the rounded corners


def render(icons, arguments):
    ibm._icon_status.update(icons)
    panel = ibm.Panel()
    panel._now_str = lambda: NOW.strftime("%H:%M / %d %b %Y").lower()
    frames = []

    def capture(image):
        frames.append(image.copy())
        return Image.new("1", (panel.pw, panel.ph), 255)

    panel._rotate_for_display = capture
    panel.draw(**arguments)
    return frames[-1].convert("L")


def framed(screen, caption=None):
    screen = screen.resize((screen.width * SCALE, screen.height * SCALE), Image.NEAREST)
    width = screen.width + 2 * BEZEL
    height = screen.height + 2 * BEZEL + (CHIN - BEZEL if caption else 0)
    body = Image.new("RGBA", (width * SMOOTH, height * SMOOTH), (0, 0, 0, 0))
    ImageDraw.Draw(body).rounded_rectangle(
        (0, 0, body.width - 1, body.height - 1), radius=22 * SMOOTH,
        fill=(45, 51, 59, 255), outline=(118, 126, 138, 255), width=2 * SMOOTH)
    body = body.resize((width, height), Image.LANCZOS)
    body.paste(screen.convert("RGBA"), (BEZEL, BEZEL))
    if caption:
        middle = BEZEL + screen.height + (height - BEZEL - screen.height) // 2
        ImageDraw.Draw(body).text((width // 2, middle), caption, font=font(30),
                                  fill=(230, 237, 243, 255), anchor="mm")
    # A palette keeps the files small; the screen itself is only black and white
    return body.quantize(colors=64, method=Image.Quantize.FASTOCTREE,
                         dither=Image.Dither.NONE)


def main():
    for name, (icons, arguments) in SCREENS.items():
        screen = render(icons, arguments)
        framed(screen).save(OUT / f"screen-{name}.png", optimize=True)
        if name in CARDS:
            framed(screen, CARDS[name]).save(OUT / f"card-{name}.png", optimize=True)


if __name__ == "__main__":
    main()
