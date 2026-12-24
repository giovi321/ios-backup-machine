"""The web UI's bind supervisor.

``webui.bind_interfaces`` is a multi-select, and this device's interfaces come
and go while it runs: the iPhone hotspot appears when a sync starts, WireGuard
comes up after it, WiFi drops and returns. Binding once at startup to a single
address strands the UI on whichever interface happened to be up at that moment,
with nothing systemd can see. The supervisor keeps one listener per resolved
address and reconciles the set on a timer.
"""
import os
import tempfile
import threading

import pytest

SANDBOX = tempfile.mkdtemp(prefix="ibm_bind_")
os.environ.setdefault("IOSBACKUP_RUNTIME_DIR", os.path.join(SANDBOX, "rt"))
os.environ.setdefault("IOSBACKUP_LOG_DIR", os.path.join(SANDBOX, "log"))
os.environ.setdefault("IOSBACKUP_CONFIG", os.path.join(SANDBOX, "config.yaml"))

try:
    import webui
except Exception as exc:  # pragma: no cover - environment without flask
    pytest.skip(f"webui not importable: {exc}", allow_module_level=True)


class FakeServer:
    """Stands in for a werkzeug server: blocks in serve_forever until shutdown."""

    def __init__(self, address, port):
        self.address = address
        self.port = port
        self.started = threading.Event()
        self._stop = threading.Event()
        self.shutdown_calls = 0

    def serve_forever(self):
        self.started.set()
        self._stop.wait(5)

    def shutdown(self):
        self.shutdown_calls += 1
        self._stop.set()


class Factory:
    """Records every server it is asked to build; can be told to refuse one."""

    def __init__(self, refuse=()):
        self.built = []
        self.refuse = set(refuse)

    def __call__(self, address, port):
        if address in self.refuse:
            raise OSError(f"cannot assign requested address {address}")
        server = FakeServer(address, port)
        self.built.append(server)
        return server

    def addresses_built(self):
        return [s.address for s in self.built]


def _supervisor(addresses, factory=None):
    """A supervisor whose resolver returns whatever `addresses` holds now."""
    factory = factory or Factory()
    sup = webui.BindSupervisor(
        app=webui.app,
        port=8080,
        bind_interfaces=["usb_iphone", "wireguard"],
        resolver=lambda: list(addresses),
        server_factory=factory,
    )
    return sup, factory


def test_binds_one_listener_per_resolved_address():
    addresses = ["172.20.10.2", "10.7.0.3"]
    sup, factory = _supervisor(addresses)
    try:
        sup.reconcile()
        assert sorted(sup.bound_addresses()) == ["10.7.0.3", "172.20.10.2"]
        assert sorted(factory.addresses_built()) == ["10.7.0.3", "172.20.10.2"]
    finally:
        sup.shutdown_all()


def test_binds_an_address_that_appears_later():
    # WireGuard coming up mid-sync. Fails if the address set is resolved once.
    addresses = ["172.20.10.2"]
    sup, factory = _supervisor(addresses)
    try:
        sup.reconcile()
        addresses.append("10.7.0.3")
        sup.reconcile()
        assert sorted(sup.bound_addresses()) == ["10.7.0.3", "172.20.10.2"]
    finally:
        sup.shutdown_all()


def test_drops_an_address_that_disappears():
    addresses = ["172.20.10.2", "10.7.0.3"]
    sup, factory = _supervisor(addresses)
    try:
        sup.reconcile()
        gone = next(s for s in factory.built if s.address == "10.7.0.3")
        addresses.remove("10.7.0.3")
        sup.reconcile()
        assert sup.bound_addresses() == ["172.20.10.2"]
        assert gone.shutdown_calls == 1
    finally:
        sup.shutdown_all()


def test_leaves_a_surviving_listener_untouched():
    # Fails if reconcile tears down and rebuilds the whole set each pass, which
    # would drop every open connection every interval.
    addresses = ["172.20.10.2"]
    sup, factory = _supervisor(addresses)
    try:
        sup.reconcile()
        first = factory.built[0]
        addresses.append("10.7.0.3")
        sup.reconcile()
        assert factory.addresses_built().count("172.20.10.2") == 1
        assert first.shutdown_calls == 0
    finally:
        sup.shutdown_all()


def test_binds_nothing_when_no_selected_interface_has_an_address():
    # No silent widening to 0.0.0.0: the operator restricted where the UI answers.
    addresses = ["172.20.10.2"]
    sup, factory = _supervisor(addresses)
    try:
        sup.reconcile()
        del addresses[:]
        sup.reconcile()
        assert sup.bound_addresses() == []
    finally:
        sup.shutdown_all()


def test_one_address_that_refuses_to_bind_does_not_block_the_others():
    # A stale WireGuard IP still in the interface list is EADDRNOTAVAIL. The
    # hotspot must still be served, and the failed address retried next pass.
    addresses = ["172.20.10.2", "10.7.0.3"]
    factory = Factory(refuse={"10.7.0.3"})
    sup, factory = _supervisor(addresses, factory)
    try:
        sup.reconcile()
        assert sup.bound_addresses() == ["172.20.10.2"]
        factory.refuse.clear()
        sup.reconcile()
        assert sorted(sup.bound_addresses()) == ["10.7.0.3", "172.20.10.2"]
    finally:
        sup.shutdown_all()


# --- trusted Wi-Fi ------------------------------------------------------------
# The trusted list lives in config.yaml and changes from the Wi-Fi settings page
# while the UI runs, so the resolver re-reads it on every pass.

import logging

import netutil


def _wifi(monkeypatch, ip="192.168.1.68", ssid="Home"):
    state = {"ssid": ssid}
    monkeypatch.setattr(netutil, "get_wifi_ip", lambda: ip)
    monkeypatch.setattr(netutil, "get_wifi_ssid", lambda *a, **k: state["ssid"])
    return state


def _cfg(*trusted):
    return {"wifi": {"networks": [{"ssid": s, "trusted": True} for s in trusted]}}


def test_bind_resolver_rereads_config_each_call(monkeypatch):
    _wifi(monkeypatch)
    configs = [_cfg("Home"), _cfg()]
    resolve = webui._make_bind_resolver(["wifi"], load=lambda: configs.pop(0))
    assert resolve() == ["192.168.1.68"]
    assert resolve() == []


def test_bind_resolver_logs_trust_change_once(monkeypatch, caplog):
    state = _wifi(monkeypatch, ssid="Cafe")
    logger = logging.getLogger("test.bind")
    resolve = webui._make_bind_resolver(["wifi"], load=lambda: _cfg("Home"), logger=logger)
    with caplog.at_level(logging.INFO, logger="test.bind"):
        resolve(); resolve(); resolve()
        state["ssid"] = "Home"
        resolve()
    lines = [r.getMessage() for r in caplog.records if r.name == "test.bind"]
    assert lines == [
        'Wi-Fi "Cafe" is not trusted; not serving web UI on Wi-Fi',
        'Wi-Fi "Home" is trusted; serving web UI on Wi-Fi',
    ]


def test_bind_resolver_silent_without_wifi_selected(monkeypatch, caplog):
    _wifi(monkeypatch, ssid="Cafe")
    monkeypatch.setattr(netutil, "get_wireguard_ip", lambda *a, **k: "10.7.0.3")
    logger = logging.getLogger("test.bind")
    resolve = webui._make_bind_resolver(["wireguard"], load=lambda: _cfg(), logger=logger)
    with caplog.at_level(logging.INFO, logger="test.bind"):
        assert resolve() == ["10.7.0.3"]
    assert not [r for r in caplog.records if r.name == "test.bind"]


def test_bind_resolver_load_failure_keeps_listeners(monkeypatch):
    _wifi(monkeypatch)
    calls = {"n": 0}

    def load():
        calls["n"] += 1
        if calls["n"] > 1:
            raise OSError("config unreadable")
        return _cfg("Home")

    factory = Factory()
    sup = webui.BindSupervisor(app=webui.app, port=8080, bind_interfaces=["wifi"],
                               resolver=webui._make_bind_resolver(["wifi"], load=load),
                               server_factory=factory)
    try:
        sup.reconcile()
        sup.reconcile()
        assert sup.bound_addresses() == ["192.168.1.68"]
    finally:
        sup.shutdown_all()


def test_supervisor_default_resolver_applies_trust(monkeypatch):
    # Fails if the default resolver ignores the config's trusted list.
    _wifi(monkeypatch, ssid="Home")
    monkeypatch.setattr(webui, "_load_config_for_bind", lambda: _cfg("Home"))
    factory = Factory()
    sup = webui.BindSupervisor(app=webui.app, port=8080, bind_interfaces=["wifi"],
                               server_factory=factory)
    try:
        sup.reconcile()
        assert sup.bound_addresses() == ["192.168.1.68"]
    finally:
        sup.shutdown_all()


def test_default_bind_load_corrupt_config_keeps_listeners(monkeypatch, tmp_path):
    # Fails if the resolver reads the config with load_config, which turns a
    # damaged file into defaults (no trusted networks) and closes Wi-Fi.
    _wifi(monkeypatch)
    path = tmp_path / "config.yaml"
    path.write_text("wifi:\n  networks:\n  - ssid: Home\n    trusted: true\n")
    monkeypatch.setattr(webui, "CONFIG_PATH", str(path))
    factory = Factory()
    sup = webui.BindSupervisor(app=webui.app, port=8080, bind_interfaces=["wifi"],
                               server_factory=factory)
    try:
        sup.reconcile()
        assert sup.bound_addresses() == ["192.168.1.68"]
        path.write_text("wifi: [unclosed\n")
        sup.reconcile()
        assert sup.bound_addresses() == ["192.168.1.68"]
        assert sorted(p.name for p in tmp_path.iterdir()) == ["config.yaml"]
    finally:
        sup.shutdown_all()


def test_a_saved_selection_applies_without_a_restart(monkeypatch):
    _wifi(monkeypatch)
    monkeypatch.setattr(netutil, "get_wireguard_ip", lambda *a, **k: "10.7.0.3")
    cfg = _cfg("Home")
    cfg["webui"] = {"bind_interfaces": ["wireguard"]}
    monkeypatch.setattr(webui, "_load_config_for_bind", lambda: cfg)
    sup = webui.BindSupervisor(app=webui.app, port=8080, bind_interfaces=["wireguard"],
                               server_factory=Factory())
    try:
        sup.reconcile()
        assert sup.bound_addresses() == ["10.7.0.3"]
        cfg["webui"]["bind_interfaces"] = ["wifi", "wireguard"]
        sup.reconcile()
        assert sorted(sup.bound_addresses()) == ["10.7.0.3", "192.168.1.68"]
        cfg["webui"]["bind_interfaces"] = ["wifi"]
        sup.reconcile()
        assert sup.bound_addresses() == ["192.168.1.68"]
    finally:
        sup.shutdown_all()


@pytest.mark.parametrize("webui_section", [None, 7, {}, {"bind_interfaces": 5},
                                           {"bind_interfaces": None}])
def test_an_unusable_saved_selection_never_widens_the_listeners(monkeypatch, webui_section):
    monkeypatch.setattr(netutil, "get_wireguard_ip", lambda *a, **k: "10.7.0.3")
    cfg = dict(_cfg(), webui=webui_section)
    assert webui._make_bind_resolver(["wireguard"], load=lambda: cfg)() == ["10.7.0.3"]


@pytest.mark.parametrize("text", ["config_version: 5\n", "webui: {port: 8080}\n",
                                  "webui: {bind_interfaces: 5}\n"])
def test_the_real_loader_does_not_widen_on_an_incomplete_file(monkeypatch, tmp_path, text):
    monkeypatch.setattr(netutil, "get_wireguard_ip", lambda *a, **k: "10.7.0.3")
    path = tmp_path / "config.yaml"
    monkeypatch.setattr(webui, "CONFIG_PATH", str(path))
    path.write_text(text)
    resolve = webui._make_bind_resolver(["wireguard"])
    assert resolve() == ["10.7.0.3"]
    path.write_text("webui: {bind_interfaces: [all]}\n")
    assert resolve() == ["0.0.0.0"]
