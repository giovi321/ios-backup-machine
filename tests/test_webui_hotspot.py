"""The web UI on the device's own hotspot: reachable, and only with a code."""
import pytest

import login_code as lc
from test_webui_code_login import _config, web            # noqa: F401 (fixture)
from test_webui_failsafe import _client, _write_config, webui

HOT = {"REMOTE_ADDR": "10.42.0.17"}


@pytest.fixture
def hot(web, monkeypatch):                                # noqa: F811
    monkeypatch.setattr(webui.hotspot, "is_up", lambda: True)
    _write_config("setup_completed: true\n")              # no password at all
    return _client()


def _login(c):
    c.get("/login", environ_base=HOT)
    c.post("/login/code", environ_base=HOT)
    c.post("/login", data={"code": lc.current_code()["code"]}, environ_base=HOT)


@pytest.mark.parametrize("path", ["/", "/setup", "/api/health", "/settings/wifi", "/nope"])
def test_everything_asks_for_the_code_even_without_a_password(hot, path):
    r = hot.get(path, environ_base=HOT)
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_pairing_is_closed_too(hot):
    assert "/login" in hot.post("/api/pair", environ_base=HOT).headers["Location"]


def test_the_code_opens_it(hot):
    assert b'name="code"' in hot.get("/login", environ_base=HOT).data
    _login(hot)
    assert hot.get("/settings/wifi", environ_base=HOT).status_code == 200


def test_the_setup_wizard_works_after_the_code(hot):
    _write_config("setup_completed: false\n")
    _login(hot)
    assert hot.get("/setup", environ_base=HOT).status_code == 200


def test_without_a_display_and_a_password_there_is_no_way_in(hot):
    lc.report_display(False)
    assert b"display is not working" in hot.get("/login", environ_base=HOT).data
    hot.post("/login", data={"password": ""}, environ_base=HOT)
    assert hot.get("/", environ_base=HOT).status_code == 302


def test_without_a_display_a_password_still_works(hot):
    _config(False)
    lc.report_display(False)
    hot.post("/login", data={"password": "hunter22"}, environ_base=HOT)
    assert hot.get("/settings/wifi", environ_base=HOT).status_code == 200


def test_other_networks_are_not_affected(hot):
    assert hot.get("/settings/wifi", environ_base={"REMOTE_ADDR": "192.168.1.5"}).status_code == 200


def test_the_same_addresses_on_another_network_do_not_count(hot, monkeypatch):
    monkeypatch.setattr(webui.hotspot, "is_up", lambda: False)
    assert hot.get("/settings/wifi", environ_base=HOT).status_code == 200


def test_the_web_ui_listens_on_the_hotspot_whatever_is_selected(monkeypatch):
    up = [True]
    monkeypatch.setattr(webui.hotspot, "is_up", lambda: up[0])
    monkeypatch.setattr(webui.netutil, "get_wireguard_ip", lambda *a: "10.7.0.3")
    only_vpn = webui._make_bind_resolver(["wireguard"], load=lambda: {})
    assert only_vpn() == ["10.7.0.3", "10.42.0.1"]
    assert webui._make_bind_resolver(["all"], load=lambda: {})() == ["0.0.0.0"]
    up[0] = False
    assert only_vpn() == ["10.7.0.3"]


def test_settings(web):                                   # noqa: F811
    _write_config("setup_completed: true\nhotspot:\n  enabled: true\n  ssid: iosbackup-AB12\n  password: old-password\n")
    c = _client()
    assert b"iosbackup-AB12" in c.get("/settings/wifi").data
    c.post("/settings/wifi/hotspot", data={"action": "save"})
    assert webui.load_config()["hotspot"] == {"enabled": False, "ssid": "iosbackup-AB12",
                                             "password": "old-password"}
    c.post("/settings/wifi/hotspot", data={"action": "new_password"})
    h = webui.load_config()["hotspot"]
    assert h["enabled"] is False and h["password"] != "old-password"
