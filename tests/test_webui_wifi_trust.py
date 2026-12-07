"""Trusted Wi-Fi networks on the Wi-Fi settings page.

Each saved network carries a trusted flag; the web UI answers on Wi-Fi only
while connected to a trusted one. The form posts parallel lists, and browsers
drop unticked checkboxes, so each row sends a hidden "trusted" value of 0 or 1
that must stay aligned with its SSID.
"""
import os
import tempfile

import pytest
import yaml

SANDBOX = tempfile.mkdtemp(prefix="ibm_wifitrust_")
os.environ.setdefault("IOSBACKUP_RUNTIME_DIR", os.path.join(SANDBOX, "rt"))
os.environ.setdefault("IOSBACKUP_LOG_DIR", os.path.join(SANDBOX, "log"))
os.environ.setdefault("IOSBACKUP_CONFIG", os.path.join(SANDBOX, "config.yaml"))

try:
    import webui
except Exception as exc:  # pragma: no cover - environment without flask
    pytest.skip(f"webui not importable: {exc}", allow_module_level=True)

import netutil

webui.app.secret_key = "test-wifitrust"


def _write_config(cfg):
    base = {"setup_completed": True, "wifi": {"enabled": False, "networks": []}}
    base.update(cfg)
    with open(webui.CONFIG_PATH, "w") as f:
        yaml.safe_dump(base, f)


def _saved_networks():
    with open(webui.CONFIG_PATH) as f:
        return yaml.safe_load(f)["wifi"]["networks"]


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(netutil, "get_wifi_ip", lambda: "192.168.1.68")
    monkeypatch.setattr(netutil, "get_wifi_ssid", lambda *a, **k: "Home")


def _post(ssids, trusted):
    _write_config({})
    client = webui.app.test_client()
    data = {"ssid": ssids, "nickname": [""] * len(ssids),
            "password": ["pw"] * len(ssids)}
    if trusted is not None:
        data["trusted"] = trusted
    return client.post("/settings/wifi", data=data)


def test_wifi_save_stores_trusted_aligned():
    _post(["A", "B", "C"], ["1", "0", "1"])
    assert [(n["ssid"], n["trusted"]) for n in _saved_networks()] == [
        ("A", True), ("B", False), ("C", True)]


def test_wifi_save_skips_blank_ssid_without_shifting_trust():
    _post(["A", "", "C"], ["0", "1", "1"])
    assert [(n["ssid"], n["trusted"]) for n in _saved_networks()] == [
        ("A", False), ("C", True)]


def test_wifi_save_missing_trusted_defaults_false():
    _post(["A", "B"], None)
    assert [n["trusted"] for n in _saved_networks()] == [False, False]


def _page(bind, host):
    _write_config({"webui": {"bind_interfaces": bind},
                   "wifi": {"enabled": True, "networks": [
                       {"nickname": "", "ssid": "Home", "password": "pw", "trusted": True}]}})
    client = webui.app.test_client()
    return client.get("/settings/wifi", base_url=f"http://{host}:8080")


def test_wifi_page_lockout_guard_true_over_wifi():
    r = _page(["wifi", "wireguard"], "192.168.1.68")
    assert r.status_code == 200
    assert b'data-lockout-guard="1"' in r.data
    assert b'data-current-ssid="Home"' in r.data


def test_wifi_page_lockout_guard_false_over_vpn():
    r = _page(["wifi", "wireguard"], "10.7.0.3")
    assert b'data-lockout-guard="0"' in r.data


def test_wifi_page_lockout_guard_false_with_all():
    r = _page(["all"], "192.168.1.68")
    assert b'data-lockout-guard="0"' in r.data


def test_wifi_page_renders_trusted_state():
    r = _page(["wifi"], "192.168.1.68")
    assert b'name="trusted" value="1"' in r.data
