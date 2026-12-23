"""Tests for Panel, the only writer to the e-ink panel.

Nothing else in the suite constructs a real Panel: the daemon tests all use a
FakePanel, so everything below the Animator was untested. That is where the
blank-display bug lived. Two properties matter and neither fails loudly when it
breaks:

1. _safe_init_call's EBUSY retry. The waveshare driver calls
   epdconfig.module_init() from both init() and init_fast(), and Panel uses both,
   so a kernel gpiochip can refuse the second request for a line this process
   already holds. Panel recovers by releasing the lines and retrying once,
   keyed on GPIOError.errno == 16. Wrapping that error in another type is what
   silently disabled the retry and left the panel dark for a whole daemon run.

2. The API-variant resolution in __init__. epd2in13_V4 has none of the primary
   names Panel looks for first (no init_Full, no init_Part, no display_Base, no
   display_Partial), so every one of them has to land on its fallback. If one
   silently resolved to None the panel would fall back to full refreshes for
   ever: a correct picture, flashing on every tick, with nothing in any log.

The waveshare driver ships with the hardware rather than pip, so a stand-in
modelled on the real epd2in13_V4 method set is injected here.
"""
import sys

import pytest

from test_daemon_hardening import ibm

GPIOError = sys.modules["periphery.gpio"].GPIOError


class FakeEPD:
    """The epd2in13_V4 surface Panel actually touches. Method names match the
    real driver exactly, including the ones Panel has to fall back to."""
    width, height = 122, 250

    def __init__(self, log):
        self.log = log

    def init(self):
        self.log.append("init")

    def init_fast(self):
        self.log.append("init_fast")

    def Clear(self, color=0xFF):
        self.log.append("Clear")

    def getbuffer(self, image):
        return b"buf"

    def display(self, buf):
        self.log.append("display")

    def displayPartBaseImage(self, buf):
        self.log.append("base")

    def displayPartial(self, buf):
        self.log.append("partial")

    def sleep(self):
        self.log.append("sleep")


@pytest.fixture
def panel_env(monkeypatch):
    """Build Panels against FakeEPD and a recording epdconfig."""
    log = []
    monkeypatch.setattr(ibm.epd2in13_V4, "EPD", lambda: FakeEPD(log), raising=False)
    monkeypatch.setattr(ibm.epdconfig, "module_exit",
                        lambda *a, **k: log.append("module_exit"), raising=False)
    return log


def _panel(log):
    p = ibm.Panel()
    log.clear()                 # construction noise; each test drives its own
    return p


# --- the EBUSY retry ------------------------------------------------------------

def test_a_busy_gpio_line_is_released_and_the_init_retried(panel_env):
    p = _panel(panel_env)
    attempts = []

    def fn():
        attempts.append(1)
        if len(attempts) == 1:
            err = GPIOError("Opening GPIO line 25: Device or resource busy")
            err.errno = 16      # what periphery sets on an EBUSY line request
            raise err

    p._safe_init_call(fn)
    assert len(attempts) == 2, "the second attempt never happened"
    assert "module_exit" in panel_env, "the held lines were not released first"


def test_a_non_ebusy_gpio_error_is_not_retried(panel_env):
    """Only EBUSY means "someone still holds the line". Retrying a genuine wiring
    or permission fault would just double the delay before reporting it."""
    p = _panel(panel_env)
    attempts = []

    def fn():
        attempts.append(1)
        err = GPIOError("Opening GPIO line 25: Permission denied")
        err.errno = 13
        raise err

    with pytest.raises(GPIOError):
        p._safe_init_call(fn)
    assert len(attempts) == 1


def test_an_unrelated_exception_is_not_retried(panel_env):
    p = _panel(panel_env)
    attempts = []

    def fn():
        attempts.append(1)
        raise RuntimeError("display init failed: something else")

    with pytest.raises(RuntimeError):
        p._safe_init_call(fn)
    assert len(attempts) == 1


# --- the API-variant resolution -------------------------------------------------

def test_every_driver_call_resolves_to_the_v4_name(panel_env):
    """epd2in13_V4 has none of the primary names, so all four fall back."""
    p = _panel(panel_env)
    assert p._init_full0 is None                      # no init_Full on V4
    assert p._init_part0.__name__ == "init_fast"
    assert p._disp_base.__name__ == "displayPartBaseImage"
    assert p._disp_part.__name__ == "displayPartial"
    assert p._disp.__name__ == "display"


def test_construction_releases_stale_lines_before_touching_the_panel(monkeypatch):
    """A previous daemon instance may still hold the gpiochip lines through its
    stop timeout, so the first thing Panel does is let them go."""
    log = []
    monkeypatch.setattr(ibm.epd2in13_V4, "EPD", lambda: FakeEPD(log), raising=False)
    monkeypatch.setattr(ibm.epdconfig, "module_exit",
                        lambda *a, **k: log.append("module_exit"), raising=False)
    ibm.Panel()
    assert log[0] == "module_exit"
    assert log.index("module_exit") < log.index("init")


def test_construction_leaves_the_panel_in_full_mode(panel_env):
    p = ibm.Panel()
    assert p._mode == "full"
    assert "Clear" in panel_env


# --- mode transitions -----------------------------------------------------------

def test_a_redundant_full_init_is_skipped(panel_env):
    """Re-initialising costs a hardware reset and a visible flash."""
    p = _panel(panel_env)
    p._init_full()
    assert panel_env == []


def test_a_redundant_partial_init_is_skipped(panel_env):
    p = _panel(panel_env)
    p._init_part()
    assert "init_fast" in panel_env
    panel_env.clear()
    p._init_part()
    assert panel_env == []


def test_prepare_partial_sets_the_base_once_then_goes_partial(panel_env):
    p = _panel(panel_env)
    p.prepare_partial()
    assert panel_env == ["base", "init_fast", "partial"]
    assert p._partial_ready is True


def test_a_later_partial_refresh_does_not_reset_the_base(panel_env):
    """Re-sending the base image is a full refresh in disguise."""
    p = _panel(panel_env)
    p.prepare_partial()
    panel_env.clear()
    p._display_set_base_then_partial(object())
    assert "base" not in panel_env
    assert panel_env == ["partial"]


def test_a_full_refresh_forces_the_next_partial_to_re_base(panel_env):
    """After a full refresh the panel's partial reference frame is gone, so the
    next partial has to set the base again or it renders against stale pixels."""
    p = _panel(panel_env)
    p.prepare_partial()
    p._display_full(object())
    assert p._partial_ready is False
    panel_env.clear()
    p._display_set_base_then_partial(object())
    assert "base" in panel_env


# --- the bottom strip: status icons, button hints, spinner -------------------------

import json
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def real_font(monkeypatch):
    path = os.path.join(ROOT, "assets", "UbuntuMono-Regular.ttf")
    for name, size in (("F_SM", 12), ("F_MD", 12), ("F_LG", 12), ("F_14", 14), ("F_HINT", 10)):
        monkeypatch.setattr(ibm, name, ImageFont.truetype(path, size))


def _ink(draw, size):
    """Bounding box of what `draw` paints on a blank screen."""
    img = Image.new("1", size, 255)
    draw(ImageDraw.Draw(img))
    return img.convert("L").point(lambda v: 255 - v).getbbox()


@pytest.mark.parametrize("size", [(250, 122), (122, 250)])
def test_hints_icons_and_spinner_do_not_overlap(real_font, monkeypatch, size):
    LW, LH = size
    layers = []
    for draw in (lambda d: ibm.draw_button_hints(d, LW, LH),
                 lambda d: ibm.draw_spinner(d, LW, LH, 0)):
        img = Image.new("1", size, 255)
        draw(ImageDraw.Draw(img))
        layers.append(img)
    img = Image.new("1", size, 255)
    with monkeypatch.context() as m:
        m.setattr(ibm, "draw_button_hints", lambda *a: None)
        ibm.draw_status_bar(ImageDraw.Draw(img), LW, LH)
    layers.append(img)
    inks = [{i for i, v in enumerate(l.convert("L").tobytes()) if v == 0} for l in layers]
    assert all(inks)
    assert not (inks[0] & inks[1] or inks[0] & inks[2] or inks[1] & inks[2])


@pytest.mark.parametrize("size", [(250, 122), (122, 250)])
def test_the_strip_stays_inside_its_reserved_height(real_font, size):
    LW, LH = size
    box = _ink(lambda d: (ibm.draw_status_bar(d, LW, LH), ibm.draw_spinner(d, LW, LH, 1)), size)
    assert box[1] >= LH - ibm.status_bar_h(LW)
    assert box[2] <= LW - 1 and box[3] <= LH


def test_the_words_fit_whole(real_font):
    for size in ((250, 122), (122, 250)):
        ends = []
        orig = ibm._draw_hint
        img = ImageDraw.Draw(Image.new("1", size, 255))
        for g, w in ibm.BUTTON_HINTS:
            ends.append(orig(img, 0, 0, g, w))
        if size[0] >= 240:
            assert 80 + sum(ends) + 2 * ibm._HINT_GAP <= size[0] - 11
        else:
            assert 3 + ends[0] + ibm._HINT_GAP + ends[1] <= size[0] - 11
            assert 76 + ends[2] <= size[0]


def test_the_spinner_moves(real_font):
    frames = set()
    for step in range(4):
        img = Image.new("1", (250, 122), 255)
        ibm.draw_spinner(ImageDraw.Draw(img), 250, 122, step)
        frames.add(img.tobytes())
    assert len(frames) == 4


def test_no_hints_on_the_owner_and_updating_screens(panel_env, monkeypatch):
    monkeypatch.setattr(ibm, "draw_button_hints", lambda *a: pytest.fail("hints drawn"))
    p = _panel(panel_env)
    p.draw_owner()
    p.draw_updating()


def test_the_hints_match_what_the_button_does():
    with open(os.path.join(ROOT, "config", "[pisugar]config.json")) as f:
        cfg = json.load(f)
    assert "info_requested" in cfg["single_tap_shell"]
    assert "start_requested" in cfg["double_tap_shell"]
    assert "long-press-backup.sh" in cfg["long_tap_shell"]
    assert ibm.BUTTON_HINTS == (("x1", "Info"), ("x2", "Backup"), ("hold", "Sync"))


@pytest.mark.parametrize("orient", ["landscape_right", "portrait"])
def test_the_login_code_fits_the_panel(real_font, panel_env, monkeypatch, orient):
    monkeypatch.setitem(ibm.CFG, "orientation", orient)
    monkeypatch.setattr(ibm, "font", lambda n: ImageFont.truetype(
        os.path.join(ROOT, "assets", "UbuntuMono-Regular.ttf"), n))
    monkeypatch.setattr(ibm, "draw_status_bar", lambda *a: None)
    p = _panel(panel_env)
    shown = []
    monkeypatch.setattr(p, "_show_full", shown.append)
    p.draw(screen="code", code={"code": "000 000", "until": "21:42"})
    img = shown[0]
    box = img.convert("L").point(lambda v: 255 - v).getbbox()
    assert box[0] > 0 and box[2] < img.width
    assert box[3] <= img.height - ibm.status_bar_h(img.width)


@pytest.mark.parametrize("orient", ["landscape_right", "portrait"])
@pytest.mark.parametrize("with_qr", [True, False])
def test_the_hotspot_screen_fits(real_font, panel_env, monkeypatch, orient, with_qr):
    monkeypatch.setitem(ibm.CFG, "orientation", orient)
    monkeypatch.setattr(ibm, "draw_status_bar", lambda *a: None)
    qr = [[True] * 29 for _ in range(29)] if with_qr else None
    monkeypatch.setattr(ibm, "_qr_modules", lambda text: qr)
    p = _panel(panel_env)
    shown = []
    monkeypatch.setattr(p, "_show_full", shown.append)
    p.draw(screen="hotspot", hotspot_info={"ssid": "iosbackup-7F3A", "password": "k7mp-29xd",
                                           "address": "10.42.0.1:8080"})
    img = shown[0]
    box = img.convert("L").point(lambda v: 255 - v).getbbox()
    assert box[2] < img.width and box[3] <= img.height - ibm.status_bar_h(img.width)
