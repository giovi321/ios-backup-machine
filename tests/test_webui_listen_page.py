"""The "Where the web UI answers" options on the Web UI settings page.

The options add up, so the page must not read as if one excluded the others, and
it has to say what the WiFi option covers: the saved networks marked trusted.
"""
import os
import re
import tempfile

import pytest
import yaml

SANDBOX = tempfile.mkdtemp(prefix="ibm_listen_")
os.environ.setdefault("IOSBACKUP_RUNTIME_DIR", os.path.join(SANDBOX, "rt"))
os.environ.setdefault("IOSBACKUP_LOG_DIR", os.path.join(SANDBOX, "log"))
os.environ.setdefault("IOSBACKUP_CONFIG", os.path.join(SANDBOX, "config.yaml"))

try:
    import webui
except Exception as exc:  # pragma: no cover - environment without flask
    pytest.skip(f"webui not importable: {exc}", allow_module_level=True)

webui.app.secret_key = "test-listen"


def _write(bind, networks=()):
    with open(webui.CONFIG_PATH, "w") as f:
        yaml.safe_dump({"setup_completed": True,
                        "webui": {"port": 8080, "bind_interfaces": bind, "secret_key": "k" * 64},
                        "wifi": {"enabled": True, "networks": list(networks)}}, f)


def _page(bind, networks=()):
    _write(bind, networks)
    r = webui.app.test_client().get("/settings/webui")
    assert r.status_code == 200
    return r.get_data(as_text=True)


def _net(ssid, trusted):
    return {"ssid": ssid, "nickname": "", "password": "pw", "trusted": trusted}


def test_labels_do_not_say_only():
    html = _page(["wifi"])
    assert "WiFi only" not in html
    for label in ("Trusted WiFi networks", "iPhone USB connection", "VPN (WireGuard)",
                  "Everywhere, including untrusted WiFi"):
        assert label in html
    assert "every option you tick" in html


def test_trusted_networks_are_listed_and_untrusted_ones_are_not():
    html = _page(["wifi"], [_net("Home", True), _net("Cafe", False), _net("<b>x", True)])
    line = re.search(r'id="trusted-list".*?</div>', html, re.S).group(0)
    assert "Home" in line and "&lt;b&gt;x" in line
    assert "Cafe" not in line
    assert "/settings/wifi" in line


def test_page_says_when_no_network_is_trusted():
    assert "No saved network is marked trusted" in _page(["wifi"], [_net("Cafe", False)])


@pytest.mark.parametrize("bind", [["all"], ["wifi", "wireguard"], ["usb_iphone"]])
def test_saved_selection_stays_ticked(bind):
    html = _page(bind)
    ticked = re.findall(r'name="bind_interfaces" value="(\w+)" checked', html)
    assert sorted(ticked) == sorted(bind)


@pytest.mark.parametrize("posted, saved", [
    (["wifi", "usb_iphone", "wireguard"], ["wifi", "usb_iphone", "wireguard"]),
    (["all"], ["all"]),
    ([], ["all"]),
])
def test_saving_keeps_its_meaning(posted, saved):
    _write(["wifi"])
    webui.app.test_client().post("/settings/webui", data={
        "port": "8080", "secret_key": "k" * 64, "bind_interfaces": posted})
    with open(webui.CONFIG_PATH) as f:
        assert yaml.safe_load(f)["webui"]["bind_interfaces"] == saved
