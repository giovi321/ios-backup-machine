"""Turning WiFi off on the WiFi page disconnects it, until it is turned on again.

"Off" is also the default on a device whose WiFi was set up outside the app, so
only a switch from on to off counts: an update must not cut such a device off.
"""
import os
import tempfile

import pytest
import yaml

SANDBOX = tempfile.mkdtemp(prefix="ibm_wifioff_")
os.environ.setdefault("IOSBACKUP_RUNTIME_DIR", os.path.join(SANDBOX, "rt"))
os.environ.setdefault("IOSBACKUP_LOG_DIR", os.path.join(SANDBOX, "log"))
os.environ.setdefault("IOSBACKUP_CONFIG", os.path.join(SANDBOX, "config.yaml"))

try:
    import webui
except Exception as exc:  # pragma: no cover - environment without flask
    pytest.skip(f"webui not importable: {exc}", allow_module_level=True)

import config_schema
import netutil
import wifi_manager

webui.app.secret_key = "test-wifioff"
NET = {"nickname": "", "ssid": "Home", "password": "pw", "trusted": True}


class Supplicant:
    """wpa_cli against a pretend wpa_supplicant."""

    def __init__(self, monkeypatch, state="COMPLETED"):
        self.state, self.enabled, self.calls = state, True, []
        monkeypatch.setattr(wifi_manager, "get_wifi_interface", lambda: "wlan0")
        monkeypatch.setattr(wifi_manager, "_run", self.run)

    def run(self, args, timeout=90):
        self.calls.append(list(args))
        if args[0] != "wpa_cli":
            return 0, ""
        assert args[1:3] == ["-i", "wlan0"]
        cmd = args[3:]
        if cmd == ["status"]:
            return 0, f"wpa_state={self.state}\nip_address=1.2.3.4"
        if cmd == ["disable_network", "all"]:
            self.enabled = False
        elif cmd == ["disconnect"]:
            self.state = "DISCONNECTED"
        elif cmd == ["enable_network", "all"]:
            self.enabled = True
        elif cmd == ["reconnect"] and self.enabled:
            self.state = "COMPLETED"
        else:
            raise AssertionError(cmd)
        return 0, "OK"


@pytest.mark.parametrize("state", ["COMPLETED", "SCANNING", "ASSOCIATING", "4WAY_HANDSHAKE"])
def test_hold_off_disconnects_and_keeps_networks_from_coming_back(monkeypatch, state):
    s = Supplicant(monkeypatch, state)
    assert wifi_manager.hold_off() is True
    assert s.state == "DISCONNECTED" and s.enabled is False
    s.calls.clear()
    assert wifi_manager.hold_off() is False      # nothing left to do
    assert s.calls == [["wpa_cli", "-i", "wlan0", "status"]]


def test_let_connect_undoes_it(monkeypatch):
    s = Supplicant(monkeypatch)
    wifi_manager.hold_off()
    wifi_manager.let_connect()
    assert s.enabled and s.state == "COMPLETED"


def test_applying_networks_lets_them_connect(monkeypatch, tmp_path):
    s = Supplicant(monkeypatch)
    monkeypatch.setattr(wifi_manager, "MANAGED_FILE", str(tmp_path / "90.yaml"))
    wifi_manager.hold_off()
    assert wifi_manager.apply_networks([NET])[0] is True
    assert s.state == "COMPLETED"


def test_nothing_happens_without_an_interface_or_an_answer(monkeypatch):
    monkeypatch.setattr(wifi_manager, "get_wifi_interface", lambda: None)
    assert wifi_manager.hold_off() is False
    monkeypatch.setattr(wifi_manager, "get_wifi_interface", lambda: "wlan0")
    monkeypatch.setattr(wifi_manager, "_run", lambda *a, **k: (1, "Failed to connect"))
    assert wifi_manager.hold_off() is False


@pytest.mark.parametrize("wifi, off", [
    ({"enabled": False, "switched_off": True}, True),
    ({"enabled": False}, False),                 # the default, or an older config
    ({"enabled": True, "switched_off": True}, False),
    (None, False), (5, False),
])
def test_only_a_deliberate_switch_counts(wifi, off):
    assert config_schema.wifi_switched_off({"wifi": wifi}) is off


def _write(wifi):
    with open(webui.CONFIG_PATH, "w") as f:
        yaml.safe_dump({"config_version": 5, "setup_completed": True, "wifi": wifi}, f)


def _save(on):
    data = {"ssid": ["Home"], "nickname": [""], "password": ["pw"], "trusted": ["1"]}
    if on:
        data["wifi_enabled"] = "on"
    r = webui.app.test_client().post("/settings/wifi", data=data)
    assert r.status_code == 302
    with open(webui.CONFIG_PATH) as f:
        return config_schema.wifi_switched_off(yaml.safe_load(f))


@pytest.fixture
def page(monkeypatch):
    monkeypatch.setattr(netutil, "get_wifi_ip", lambda: "192.168.1.68")
    monkeypatch.setattr(netutil, "get_wifi_ssid", lambda *a, **k: "Home")
    monkeypatch.setattr(webui, "_apply_wifi_networks", lambda n: (True, "ok"))


def test_saving_the_page(page):
    _write({"enabled": True, "networks": [NET]})
    assert _save(on=False) is True
    assert _save(on=False) is True               # stays off when saved again
    assert _save(on=True) is False


def test_saving_a_page_that_was_never_on_does_not_disconnect(page):
    _write({"enabled": False, "networks": [NET]})
    assert _save(on=False) is False


def test_page_asks_before_it_disconnects(page):
    _write({"enabled": True, "networks": [NET]})
    html = webui.app.test_client().get("/settings/wifi").get_data(as_text=True)
    assert 'data-wifi-connected="1"' in html and "disconnects the device from" in html


def test_daemon_holds_it_off_only_when_switched_off(monkeypatch):
    from test_daemon_hardening import ibm
    held = []
    monkeypatch.setattr(wifi_manager, "hold_off", lambda: held.append(1) or True)
    monkeypatch.setattr(ibm, "CONFIG_PATH", webui.CONFIG_PATH)
    _write({"enabled": False, "networks": [NET]})
    ibm._wifi_switch_step()
    assert held == []
    _write({"enabled": False, "switched_off": True, "networks": [NET]})
    ibm._wifi_switch_step()
    assert held == [1]
    with open(webui.CONFIG_PATH, "w") as f:
        f.write("wifi: [unclosed")
    ibm._wifi_switch_step()                      # unreadable: leave WiFi alone
    assert held == [1]
