"""Tests for wg_manager.latest_handshake's None-vs-0 contract and the
stop_wireguard clear_full_tunnel warning."""
import wg_manager


class _FakeProc:
    def __init__(self, returncode, stdout=""):
        self.returncode = returncode
        self.stdout = stdout


def test_latest_handshake_none_on_command_error(monkeypatch):
    monkeypatch.setattr(wg_manager.subprocess, "run",
                        lambda *a, **k: _FakeProc(1, ""))
    assert wg_manager.latest_handshake("wg0") is None


def test_latest_handshake_none_when_wg_missing(monkeypatch):
    def boom(*a, **k):
        raise FileNotFoundError("wg")
    monkeypatch.setattr(wg_manager.subprocess, "run", boom)
    assert wg_manager.latest_handshake("wg0") is None


def test_latest_handshake_none_on_timeout(monkeypatch):
    def boom(*a, **k):
        raise wg_manager.subprocess.TimeoutExpired(cmd="wg", timeout=5)
    monkeypatch.setattr(wg_manager.subprocess, "run", boom)
    assert wg_manager.latest_handshake("wg0") is None


def test_latest_handshake_zero_when_never_handshaked(monkeypatch):
    # wg prints a 0 epoch for a peer that has never handshaked — a real answer.
    monkeypatch.setattr(wg_manager.subprocess, "run",
                        lambda *a, **k: _FakeProc(0, "pubkeyAAA\t0\n"))
    assert wg_manager.latest_handshake("wg0") == 0


def test_latest_handshake_parses_newest(monkeypatch):
    out = "pubkeyAAA\t1700000000\npubkeyBBB\t1700000500\n"
    monkeypatch.setattr(wg_manager.subprocess, "run",
                        lambda *a, **k: _FakeProc(0, out))
    assert wg_manager.latest_handshake("wg0") == 1700000500


def test_stop_wireguard_warns_when_clear_fails(monkeypatch, capsys):
    def boom(iface):
        raise RuntimeError("iptables gone")
    monkeypatch.setattr(wg_manager, "clear_full_tunnel", boom)
    monkeypatch.setattr(wg_manager.subprocess, "run",
                        lambda *a, **k: _FakeProc(0, ""))
    # wg-quick down still runs and its result is still returned.
    assert wg_manager.stop_wireguard("wg0") is True
    out = capsys.readouterr().out
    assert "could not clear full-tunnel rules" in out


# --- is the VPN answering, not just present ---------------------------------------

def _wg(monkeypatch, handshake="p\t1000\n", keepalive="p\t25\n", up=True, calls=None):
    def run(cmd, *a, **k):
        if calls is not None:
            calls.append(cmd)
        if cmd[:2] == ["ip", "link"]:
            return _FakeProc(0 if up else 1)
        if cmd[-1] == "latest-handshakes":
            return _FakeProc(1 if handshake is None else 0, handshake or "")
        if cmd[-1] == "persistent-keepalive":
            return _FakeProc(1 if keepalive is None else 0, keepalive or "")
        return _FakeProc(0)
    monkeypatch.setattr(wg_manager.subprocess, "run", run)


def test_connected_only_while_handshakes_are_recent(monkeypatch):
    _wg(monkeypatch)
    assert wg_manager.is_connected("wg0", now=1000 + 299) is True
    assert wg_manager.is_connected("wg0", now=1000 + 301) is False
    assert wg_manager.is_connected("wg0", now=900) is True      # clock stepped back


def test_not_connected_without_interface_or_handshake(monkeypatch):
    _wg(monkeypatch, up=False)
    assert wg_manager.is_connected("wg0", now=1000) is False
    _wg(monkeypatch, handshake="p\t0\n")
    assert wg_manager.is_connected("wg0", now=1000) is False


def test_unknown_state_and_idle_tunnel_without_keepalive_are_not_called_dead(monkeypatch):
    for kw in ({"handshake": None}, {"keepalive": None}, {"keepalive": "p\toff\n"}):
        _wg(monkeypatch, **kw)
        assert wg_manager.is_connected("wg0", now=99999) is True


def test_a_long_keepalive_interval_gets_a_longer_limit(monkeypatch):
    _wg(monkeypatch, keepalive="p\t120\n")
    assert wg_manager.is_connected("wg0", now=1000 + 400) is True


def test_keepalive_is_added_only_where_missing(monkeypatch):
    calls = []
    _wg(monkeypatch, keepalive="mine\t60\nother\toff\n", calls=calls)
    assert wg_manager.ensure_keepalive("wg0") == 60
    assert [c for c in calls if c[1] == "set"] == [
        ["wg", "set", "wg0", "peer", "other", "persistent-keepalive", "25"]]


def test_keepalive_unknown_when_it_cannot_be_read(monkeypatch):
    _wg(monkeypatch, keepalive=None)
    assert wg_manager.ensure_keepalive("wg0") is None


def test_dead_tunnel_detector():
    d = wg_manager.DeadTunnelDetector()
    assert d.is_dead(1000, 0, 300) is False
    assert d.is_dead(1000, 300, 300) is False
    assert d.is_dead(1000, 301, 300) is True
    assert d.is_dead(1120, 302, 300) is False       # it renewed after all
    assert d.is_dead(1120, 500, 300) is False


# --- routing rules of a full tunnel ------------------------------------------------

_RULES = ("0:\tfrom all lookup local\n"
          "5000:\tfrom all fwmark 0x40000/0x40000 lookup main\n"
          "32765:\tnot from all fwmark 0xca6c lookup 51820\n"
          "32766:\tfrom all lookup main\n")


def _routing(monkeypatch, rules=_RULES, fwmark="0xca6c\n", full_tunnel=True,
             allowed="0.0.0.0/0", rules6=_RULES):
    """A fake `ip rule` table that `ip rule add` really changes."""
    state, calls = {"rules": rules, "rules6": rules6}, []

    def run(cmd, *a, **k):
        calls.append(cmd)
        if cmd[-1] == "fwmark":
            return _FakeProc(0, fwmark)
        if cmd[-1] == "allowed-ips":
            return _FakeProc(0, f"p\t{allowed}\n")
        if cmd[:4] == ["ip", "-6", "rule", "show"]:
            return _FakeProc(0, state["rules6"])
        if cmd[:6] == ["ip", "-6", "rule", "add", "not", "fwmark"]:
            state["rules6"] += f"32765:\tnot from all fwmark {cmd[6]} lookup {cmd[8]}\n"
        if cmd[:4] == ["ip", "-4", "rule", "show"]:
            return _FakeProc(1 if state["rules"] is None else 0, state["rules"] or "")
        if cmd[:6] == ["ip", "-4", "rule", "add", "not", "fwmark"]:
            state["rules"] += f"32765:\tnot from all fwmark {cmd[6]} lookup {cmd[8]}\n"
        if cmd[-1] == "latest-handshakes":
            return _FakeProc(0, "p\t1000\n")
        if cmd[-1] == "persistent-keepalive":
            return _FakeProc(0, "p\t25\n")
        return _FakeProc(0)
    monkeypatch.setattr(wg_manager.subprocess, "run", run)
    monkeypatch.setattr(wg_manager, "_full_tunnel_enabled", lambda: full_tunnel)
    return calls


# What `networkctl reload` left on the appliance.
_FLUSHED = "0:\tfrom all lookup local\n32766:\tfrom all lookup main\n32767:\tfrom all lookup default\n"


def test_missing_rule_means_not_connected(monkeypatch):
    _routing(monkeypatch)
    assert wg_manager.routing_broken("wg0") is False
    assert wg_manager.is_connected("wg0", now=1010) is True
    _routing(monkeypatch, rules=_FLUSHED)
    assert wg_manager.routing_broken("wg0") is True
    assert wg_manager.is_connected("wg0", now=1010) is False


def test_split_tunnel_and_unreadable_rules_are_not_called_broken(monkeypatch):
    _routing(monkeypatch, rules=_FLUSHED, fwmark="off\n")
    assert wg_manager.routing_broken("wg0") is False
    _routing(monkeypatch, rules=None)
    assert wg_manager.routing_broken("wg0") is False


def test_repair_puts_the_rules_back(monkeypatch):
    calls = _routing(monkeypatch, rules=_FLUSHED)
    assert wg_manager.repair_routing("wg0") is True
    assert ["ip", "-4", "rule", "add", "not", "fwmark", "0xca6c", "table", "51820"] in calls
    assert any(c[:3] == ["ip", "rule", "add"] and "0x40000/0x40000" in c for c in calls)
    assert not any("suppress_prefixlength" in c for c in calls)


def test_repair_without_full_tunnel_restores_local_access(monkeypatch):
    calls = _routing(monkeypatch, rules=_FLUSHED, full_tunnel=False)
    assert wg_manager.repair_routing("wg0") is True
    assert ["ip", "-4", "rule", "add", "table", "main", "suppress_prefixlength", "0"] in calls
    assert not any("0x40000/0x40000" in c for c in calls)


def test_a_mark_alone_does_not_make_a_full_tunnel(monkeypatch):
    # A split tunnel with a FwMark of its own, and one that is full for IPv6 only.
    for allowed in ("10.0.0.0/24", "10.0.0.0/24 ::/0"):
        calls = _routing(monkeypatch, rules=_FLUSHED, allowed=allowed)
        assert wg_manager.routing_broken("wg0") is False
        wg_manager.repair_routing("wg0")
        assert not any(c[:2] == ["ip", "-4"] and "add" in c for c in calls)


def test_a_config_with_its_own_table_is_left_alone(monkeypatch):
    import builtins
    import io
    real = builtins.open
    text = ["[Interface]\nTable = off\n"]
    monkeypatch.setattr(builtins, "open", lambda p, *a, **k: io.StringIO(text[0])
                        if p == "/etc/wireguard/wg0.conf" else real(p, *a, **k))
    _routing(monkeypatch, rules=_FLUSHED)
    assert wg_manager.routing_broken("wg0") is False
    text[0] = "[Interface]\nTable = auto\n"
    assert wg_manager.routing_broken("wg0") is True


def test_ipv6_rules_are_checked_and_restored_too(monkeypatch):
    calls = _routing(monkeypatch, allowed="0.0.0.0/0 ::/0", rules6=_FLUSHED)
    assert wg_manager.routing_broken("wg0") is True
    assert wg_manager.repair_routing("wg0") is True
    assert ["ip", "-6", "rule", "add", "not", "fwmark", "0xca6c", "table", "51820"] in calls
    assert ["ip", "-4", "rule", "add", "not", "fwmark", "0xca6c", "table", "51820"] not in calls
