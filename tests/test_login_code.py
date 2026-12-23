"""Unit tests for login_code.py - one-time login codes shown on the display."""
import json
import os

import pytest

import login_code as lc


@pytest.fixture
def clock(monkeypatch, tmp_path):
    t = [1000.0]
    monkeypatch.setattr(lc.time, "monotonic", lambda: t[0])
    monkeypatch.setattr(lc, "CODE_FILE", str(tmp_path / "rt" / "login_code.json"))
    monkeypatch.setattr(lc, "DISPLAY_FILE", str(tmp_path / "rt" / "display_ok.json"))
    monkeypatch.setattr(lc, "LIFT_FILE", str(tmp_path / "rt" / "lift.json"))
    return t


def _shown():
    return lc.current_code()["code"]


def _wrong():
    return "111111" if _shown() != "111 111" else "222222"


def test_the_code_on_the_display_logs_in_once(clock):
    codes = lc.LoginCodes()
    assert codes.request()["state"] == "shown"
    shown = _shown()
    assert len(shown) == 7 and shown[3] == " " and shown.replace(" ", "").isdigit()
    assert codes.check(shown) == "ok"
    assert lc.current_code() is None
    assert codes.check(shown) == "expired"


def test_leading_zeros_survive(clock, monkeypatch):
    monkeypatch.setattr(lc.secrets, "randbelow", lambda n: 42)
    codes = lc.LoginCodes()
    codes.request()
    assert _shown() == "000 042"
    assert codes.check("42") == "wrong"
    assert codes.check("000042") == "ok"


def test_a_reload_keeps_the_valid_code(clock):
    codes = lc.LoginCodes()
    codes.request()
    first = _shown()
    clock[0] += 100
    codes.request()
    assert _shown() == first


def test_a_code_expires(clock):
    codes = lc.LoginCodes()
    codes.request()
    shown = _shown()
    clock[0] += lc.LIFETIME_SEC
    assert lc.current_code() is None
    assert codes.check(shown) == "expired"
    assert not os.path.exists(lc.CODE_FILE)


def test_five_wrong_entries_cancel_the_code_and_block_new_ones(clock):
    codes = lc.LoginCodes()
    codes.request()
    good, bad = _shown(), _wrong()
    assert [codes.check(bad) for _ in range(5)] == ["wrong"] * 4 + ["cancelled"]
    assert codes.check(good) == "expired"
    r = codes.request()
    assert r["state"] == "blocked" and 59 <= r["wait"] <= 61
    clock[0] += 61
    assert codes.request()["state"] == "shown"


def test_at_most_three_codes_in_ten_minutes(clock):
    codes = lc.LoginCodes()
    for _ in range(3):
        assert codes.request()["state"] == "shown"
        clock[0] += lc.LIFETIME_SEC
    assert codes.request()["state"] == "blocked"
    clock[0] += 600 - 3 * lc.LIFETIME_SEC + 1
    assert codes.request()["state"] == "shown"


def test_an_unwritable_runtime_dir_is_a_failure_not_an_invisible_code(clock, monkeypatch, tmp_path):
    blocker = tmp_path / "f"
    blocker.write_text("")
    monkeypatch.setattr(lc, "CODE_FILE", str(blocker / "x" / "code.json"))
    codes = lc.LoginCodes()
    assert codes.request()["state"] == "failed"
    assert codes.check("000000") == "expired"


def test_files_from_another_boot_are_ignored(clock, monkeypatch):
    monkeypatch.setattr(lc, "_boot_id", lambda: "one")
    lc.LoginCodes().request()
    lc.report_display(True)
    assert lc.current_code() and lc.display_working()
    monkeypatch.setattr(lc, "_boot_id", lambda: "two")
    assert lc.current_code() is None
    assert lc.display_working() is False


def test_damaged_files_are_ignored(clock):
    os.makedirs(os.path.dirname(lc.CODE_FILE))
    for junk in ("", "[]", "{", '{"boot":"","code":5,"expires":1001}', '{"boot":"","code":"123456"}'):
        for path in (lc.CODE_FILE, lc.DISPLAY_FILE):
            with open(path, "w") as f:
                f.write(junk)
        assert lc.current_code() is None
        assert lc.display_working() is False


def test_display_report_goes_stale_and_can_be_withdrawn(clock):
    assert lc.display_working() is False
    lc.report_display(True)
    clock[0] += 30
    assert lc.display_working() is True
    clock[0] += 1
    assert lc.display_working() is False
    lc.report_display(True)
    lc.report_display(False)
    assert lc.display_working() is False


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_the_code_file_is_private(clock):
    lc.LoginCodes().request()
    assert os.stat(lc.CODE_FILE).st_mode & 0o777 == 0o600


def test_cancel_clears_the_display(clock):
    codes = lc.LoginCodes()
    codes.request()
    codes.cancel()
    assert lc.current_code() is None
