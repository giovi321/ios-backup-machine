"""The device's own hotspot: when it runs, what it is called, how it is started."""
import types

import pytest

import config_schema
import hotspot
from test_daemon_hardening import ibm


# --- when it runs -------------------------------------------------------------------

def _wanted(p, now, **kw):
    args = dict(enabled=True, iphone=False, wifi=False, busy=False, running=False)
    return p.wanted(now, **{**args, **kw})


def test_starts_after_a_minute_without_any_connection():
    p = hotspot.Policy()
    assert [_wanted(p, t) for t in (0, 30, 59, 60)] == [False, False, False, True]


@pytest.mark.parametrize("kw", [{"iphone": True}, {"wifi": True}, {"busy": True}])
def test_the_minute_starts_over_after_a_connection_or_work(kw):
    p = hotspot.Policy()
    _wanted(p, 0)
    assert _wanted(p, 59, **kw) is False
    assert _wanted(p, 61) is False
    assert _wanted(p, 121) is True


@pytest.mark.parametrize("kw", [{"iphone": True}, {"wifi": True}, {"enabled": False}])
def test_stops_when_a_connection_is_back_or_it_is_switched_off(kw):
    p = hotspot.Policy()
    assert _wanted(p, 0, running=True) is True
    assert _wanted(p, 1, running=True, **kw) is False


def test_work_does_not_stop_a_running_hotspot():
    assert _wanted(hotspot.Policy(), 0, running=True, busy=True) is True


# --- name and password ----------------------------------------------------------------

def test_generated_credentials_are_usable_and_differ():
    assert hotspot.usable(hotspot.new_name(), hotspot.new_password())
    assert len({hotspot.new_password() for _ in range(20)}) == 20


@pytest.mark.parametrize("name,password", [
    ("", "longenough"), ("n" * 33, "longenough"), ("\u00e9" * 17, "longenough"),
    ("ok", "short"), ("ok", "x" * 64), ("ok", "p\u00e4sswords"), (None, "longenough"), ("ok", 12345678)])
def test_what_wpa2_would_refuse_is_not_usable(name, password):
    assert hotspot.usable(name, password) is False


def test_supplicant_config_uses_the_standard_key_and_cannot_be_broken_out_of():
    # Test vector from IEEE 802.11, annex on passphrase mapping.
    assert ("psk=f42c6fc52df0ebef9ebb4b90b38a5f902e83fe1b135a70e23aed762e9710a12e"
            in hotspot._supplicant_config("IEEE", "password"))
    text = hotspot._supplicant_config('a"\n}\nx', "password")
    assert text.count("}") == 1 and '"' not in text


def test_qr_text_escapes_special_characters():
    assert hotspot.join_text("a;b", 'p:"\\,') == 'WIFI:T:WPA;S:a\\;b;P:p\\:\\"\\\\\\,;;'


# --- switching it on ------------------------------------------------------------------

class _FakeRadioHost:
    """The commands Radio runs, answered from a small model of the machine."""

    def __init__(self, monkeypatch, tmp_path, add_ok=True, transmits=True, address_after=0):
        self.firewall_ok = True
        self.calls, self.up, self.reloads = [], False, 0
        self.add_ok, self.transmits, self.address_after = add_ok, transmits, address_after
        self.alive = False
        clock = [0.0]
        monkeypatch.setattr(hotspot, "RUN_DIR", str(tmp_path / "run"))
        monkeypatch.setattr(hotspot, "_run", self.run)
        monkeypatch.setattr(hotspot, "is_up", lambda: self.up)
        monkeypatch.setattr(hotspot, "time", types.SimpleNamespace(
            monotonic=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s)))
        monkeypatch.setattr(hotspot.subprocess, "Popen", self.popen)

    def popen(self, cmd, **kw):
        self.calls.append(cmd)
        self.alive = True
        host = self

        class Proc:
            def poll(self): return None if host.alive else 0
            def terminate(self): host.alive = False
            kill = terminate
            def wait(self, t=None): return 0
        return Proc()

    def run(self, cmd, timeout=10):
        self.calls.append(cmd)
        if cmd[0] == "iptables":
            return (1, "") if "-D" in cmd or not self.firewall_ok else (0, "")
        if "add" in cmd:
            self.up = self.add_ok
            return (0, "") if self.add_ok else (1, "Operation not supported")
        if "del" in cmd:
            self.up = False
        if cmd[0] == "networkctl":
            self.reloads += 1
        if cmd[-1] == "status":
            return 0, "wpa_state=COMPLETED\n" if self.transmits else "wpa_state=SCANNING\n"
        if cmd[0] == "ip":
            return 0, "inet 10.42.0.1/24" if self.reloads >= self.address_after else ""
        return 0, ""


def test_start_and_stop(monkeypatch, tmp_path):
    host = _FakeRadioHost(monkeypatch, tmp_path)
    radio = hotspot.Radio()
    assert radio.start("wlan0", "iosbackup-AB12", "k7mp-29xd") is None
    assert radio.running() and host.reloads == 0
    radio.stop()
    assert not host.up and not host.alive and not (tmp_path / "run").exists()


def test_only_dhcp_ssh_and_the_web_ui_are_open_before_it_transmits(monkeypatch, tmp_path):
    host = _FakeRadioHost(monkeypatch, tmp_path)
    assert hotspot.Radio().start("wlan0", "n", "password", 9090) is None
    rules = [c[4:] for c in host.calls if c[0] == "iptables" and "-A" in c]
    assert [r[r.index("--dport") + 1] for r in rules if "--dport" in r] == ["67", "22", "9090"]
    assert rules[-1] == ["-j", "DROP"]
    jump = host.calls.index(["iptables", "-w", "-I", "INPUT", "-i", "ap0", "-j", "IOSBACKUP-HOTSPOT"])
    assert jump < next(i for i, c in enumerate(host.calls) if c[0] == "iw" and "add" in c)


def test_it_does_not_start_without_its_firewall(monkeypatch, tmp_path):
    host = _FakeRadioHost(monkeypatch, tmp_path)
    host.firewall_ok = False
    assert "firewall" in hotspot.Radio().start("wlan0", "n", "password")
    assert not any(c[0] == "iw" for c in host.calls)


def test_networkd_is_reloaded_only_when_the_address_is_missing(monkeypatch, tmp_path):
    host = _FakeRadioHost(monkeypatch, tmp_path, address_after=1)
    assert hotspot.Radio().start("wlan0", "n", "password") is None
    assert host.reloads == 1


@pytest.mark.parametrize("kw", [{"add_ok": False}, {"transmits": False}, {"address_after": 9}])
def test_a_failed_start_leaves_nothing_behind(monkeypatch, tmp_path, kw):
    host = _FakeRadioHost(monkeypatch, tmp_path, **kw)
    radio = hotspot.Radio()
    assert radio.start("wlan0", "n", "password")
    assert not host.up and not host.alive and not radio.running()


# --- the daemon -----------------------------------------------------------------------

class _Radio:
    def __init__(self, error=None):
        self.on, self.error, self.starts = False, error, []
    def running(self): return self.on
    def start(self, iface, name, password, port):
        self.starts.append((name, password))
        self.on = not self.error
        return self.error
    def stop(self): self.on = False


@pytest.fixture
def daemon(monkeypatch, tmp_path):
    import wifi_manager
    cfg = tmp_path / "config.yaml"
    cfg.write_text("owner_lines: [me]\nhotspot:\n  enabled: true\n")
    links = {"iphone": "absent", "wifi": False}
    monkeypatch.setattr(ibm, "CONFIG_PATH", str(cfg))
    monkeypatch.setattr(ibm, "get_icon_status", lambda: links)
    monkeypatch.setattr(ibm, "_sync_running", lambda: False)
    monkeypatch.setattr(ibm, "_updating_requested", lambda: False)
    monkeypatch.setattr(ibm, "_backup_running", False)
    monkeypatch.setattr(ibm, "_hotspot_info", None)
    monkeypatch.setattr(ibm, "_hotspot_made_up", {})
    monkeypatch.setattr(wifi_manager, "get_wifi_interface", lambda: "wlan0")
    return types.SimpleNamespace(cfg=cfg, links=links, policy=hotspot.Policy(), state={})


def _step(d, radio, now):
    ibm._hotspot_step(d.policy, radio, d.state, now)


def test_daemon_starts_it_shows_it_and_stops_it(daemon):
    r = _Radio()
    _step(daemon, r, 0)
    assert not r.on
    _step(daemon, r, 60)
    assert r.on and ibm._hotspot_info["address"] == "10.42.0.1:8080"
    daemon.links["iphone"] = "untrusted"
    _step(daemon, r, 65)
    assert not r.on and ibm._hotspot_info is None


def test_credentials_are_made_once_and_the_rest_of_the_config_is_kept(daemon):
    first = ibm._hotspot_settings()
    assert ibm._hotspot_settings() == first
    cfg = config_schema.read_config_strict(str(daemon.cfg))
    assert cfg["owner_lines"] == ["me"]
    assert (cfg["hotspot"]["ssid"], cfg["hotspot"]["password"]) == first[1:]


def test_a_new_password_restarts_it(daemon):
    r = _Radio()
    _step(daemon, r, 0)
    _step(daemon, r, 60)
    cfg = config_schema.read_config_strict(str(daemon.cfg))
    cfg["hotspot"]["password"] = "new-password"
    config_schema.atomic_save(cfg, str(daemon.cfg))
    _step(daemon, r, 65)
    assert r.on and r.starts[-1][1] == "new-password" and len(r.starts) == 2


def test_a_failed_start_is_not_retried_at_once(daemon):
    r = _Radio(error="no")
    for now in (0, 60, 65, 359):
        _step(daemon, r, now)
    assert len(r.starts) == 1 and ibm._hotspot_info is None
    _step(daemon, r, 360)
    assert len(r.starts) == 2


def test_a_damaged_config_is_neither_overwritten_nor_used(daemon):
    daemon.cfg.write_text("wifi: [unclosed\n")
    r = _Radio()
    _step(daemon, r, 0)
    _step(daemon, r, 60)
    assert not r.starts and daemon.cfg.read_text() == "wifi: [unclosed\n"


@pytest.mark.parametrize("case", ["missing", "unwritable"])
def test_credentials_that_cannot_be_saved_stay_the_same(daemon, monkeypatch, case):
    if case == "missing":
        daemon.cfg.unlink()
    else:
        def fail(*a):
            raise OSError("read-only file system")
        monkeypatch.setattr(ibm._config_schema, "atomic_save", fail)
    r = _Radio()
    for now in range(0, 200, 5):
        _step(daemon, r, now)
    assert r.on and len(r.starts) == 1


def test_off_means_off(daemon):
    for text in ("off", "false", "no"):
        daemon.cfg.write_text(f"hotspot:\n  enabled: {text}\n")
        assert ibm._hotspot_settings()[0] is False


# --- it is not a connection -------------------------------------------------------------

def test_the_qr_library_makes_a_code():
    pytest.importorskip("segno")
    rows = ibm._qr_modules(hotspot.join_text("iosbackup-7F3A", "k7mp-29xd"))
    assert len(rows) == len(rows[0]) == 29


def test_the_hotspot_interface_is_not_the_wifi_interface(monkeypatch):
    import glob
    import os
    import netutil
    import wifi_manager
    monkeypatch.setattr(glob, "glob", lambda p: ["/sys/class/net/ap0/wireless",
                                                 "/sys/class/net/wlan0/wireless"])
    monkeypatch.setattr(os, "sep", "/")
    assert netutil._wireless_iface() == "wlan0"
    assert wifi_manager.get_wifi_interface() == "wlan0"
    monkeypatch.setattr(netutil, "get_all_interfaces", lambda: {"ap0": ["10.42.0.1"]})
    assert netutil.get_active_ip() == (None, None)
