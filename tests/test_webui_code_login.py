"""Logging in with a one-time code from the display instead of the password."""
import logging

import pytest

import login_code as lc
from test_webui_failsafe import _client, _write_config, webui


@pytest.fixture
def web(monkeypatch, tmp_path):
    monkeypatch.setattr(lc, "CODE_FILE", str(tmp_path / "login_code.json"))
    monkeypatch.setattr(lc, "DISPLAY_FILE", str(tmp_path / "display_ok.json"))
    # Real time passes here, and a slow machine must not let a report or code lapse.
    monkeypatch.setattr(lc, "DISPLAY_STALE_SEC", 3600)
    monkeypatch.setattr(lc, "LIFETIME_SEC", 3600)
    monkeypatch.setattr(webui, "_login_codes", lc.LoginCodes())
    lc.report_display(True)
    monkeypatch.setattr(lc, "LIFT_FILE", str(tmp_path / "lift.json"))
    _config(True)
    c = _client()
    c.get("/login")
    return c


def _config(on, password="hunter22"):
    h = webui._hash_password(password) if password else ""
    _write_config("setup_completed: true\nauth:\n"
                  f"  password_hash: '{h}'\n  one_time_code: {str(on).lower()}\n")


def _ask(c):
    return c.post("/login/code", headers={"X-Requested-With": "fetch"}).get_json()


def _in(c):
    return c.get("/settings/password").status_code == 200


def test_login_with_the_code(web):
    assert b'name="code"' in web.get("/login").data
    assert _ask(web)["state"] == "shown"
    r = web.post("/login?next=/backups", data={"code": lc.current_code()["code"]})
    assert r.headers["Location"].endswith("/backups")
    assert _in(web)
    assert lc.current_code() is None


def test_being_redirected_to_login_does_not_make_a_code(web):
    web.get("/api/backup-status", follow_redirects=True)
    web.get("/logout", follow_redirects=True)
    assert lc.current_code() is None


def test_the_password_is_refused_while_the_display_works(web):
    _ask(web)
    web.post("/login", data={"password": "hunter22"})
    assert not _in(web)


def test_the_password_is_the_way_in_when_the_display_fails(web):
    lc.report_display(False)
    assert b'name="password"' in web.get("/login").data
    assert _ask(web)["state"] == "failed"
    web.post("/login", data={"password": "hunter22"})
    assert _in(web)


def test_off_by_default_and_no_code_can_be_asked_for(web):
    _config(False)
    assert b'name="password"' in web.get("/login").data
    assert _ask(web)["state"] == "failed"
    assert lc.current_code() is None


def test_wrong_codes_are_refused_and_then_blocked(web):
    _ask(web)
    bad = "111111" if lc.current_code()["code"] != "111 111" else "222222"
    for _ in range(5):
        web.post("/login", data={"code": bad})
    assert not _in(web)
    assert _ask(web)["state"] == "blocked"


def test_asking_without_javascript(web):
    r = web.post("/login/code", follow_redirects=True)
    assert b"The code is on the device" in r.data
    assert lc.current_code()["code"].encode() not in r.data


def test_the_code_reaches_neither_the_page_nor_the_log(web, caplog):
    with caplog.at_level(logging.DEBUG):
        reply = str(_ask(web))
        page = web.get("/login").data.decode()
    code = lc.current_code()["code"]
    for text in (reply, page, caplog.text):
        assert code not in text and code.replace(" ", "") not in text


@pytest.mark.parametrize("target", ["https://evil.example/", "//evil.example", "/\\evil.example"])
def test_login_only_redirects_within_the_site(web, target):
    lc.report_display(False)
    r = web.post("/login", query_string={"next": target}, data={"password": "hunter22"})
    assert "evil" not in r.headers["Location"]


def test_the_switch_needs_a_password_and_goes_off_with_it(web):
    lc.report_display(False)
    web.post("/login", data={"password": "hunter22"})
    web.post("/settings/password", data={"action": "one_time_code"})
    assert webui.load_config()["auth"]["one_time_code"] is False
    web.post("/settings/password", data={"action": "one_time_code", "one_time_code": "on"})
    assert webui.load_config()["auth"]["one_time_code"] is True
    web.post("/settings/password", data={"action": "remove_password", "current_password": "hunter22"})
    assert webui.load_config()["auth"] == {"password_hash": "", "one_time_code": False}
    web.post("/settings/password", data={"action": "one_time_code", "one_time_code": "on"})
    assert webui.load_config()["auth"]["one_time_code"] is False


@pytest.mark.parametrize("target", ["/%09/evil.example", "/%0a/evil.example", "/%0d/evil.example",
                                    "/%5cevil.example", "/x%5c", "/logout"])
def test_next_cannot_leave_the_site_or_log_out(web, target):
    _ask(web)
    r = web.post(f"/login?next={target}", data={"code": lc.current_code()["code"]})
    assert r.status_code == 302 and r.headers["Location"] == "/"


def test_another_website_can_neither_ask_for_a_code_nor_use_up_the_tries(web):
    # Its requests come without our session cookie, which is SameSite=Lax.
    assert webui.app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    other = _client()
    other.post("/login/code")
    assert lc.current_code() is None
    _ask(web)
    for _ in range(lc.MAX_WRONG):
        other.post("/login", data={"code": "x"})
    web.post("/login", data={"code": lc.current_code()["code"]})
    assert _in(web)


def test_the_button_lifts_the_limits(web):
    for _ in range(lc.MAX_CODES):
        _ask(web)
        webui._login_codes.cancel()
    assert _ask(web)["state"] == "blocked"
    lc.lift_limits()
    assert _ask(web)["state"] == "shown"
    webui._login_codes.cancel()
    for _ in range(lc.MAX_CODES - 1):
        _ask(web)
        webui._login_codes.cancel()
    assert _ask(web)["state"] == "blocked"      # one press, one new allowance
