"""/api/start-backup must not report success when systemctl cannot start the
display daemon: nothing would consume the start_requested sentinel.
"""
import os
import subprocess
import tempfile

import pytest

SANDBOX = tempfile.mkdtemp(prefix="ibm_startbackup_")
os.environ.setdefault("IOSBACKUP_RUNTIME_DIR", os.path.join(SANDBOX, "rt"))
os.environ.setdefault("IOSBACKUP_LOG_DIR", os.path.join(SANDBOX, "log"))
os.environ.setdefault("IOSBACKUP_CONFIG", os.path.join(SANDBOX, "config.yaml"))

try:
    import webui
except Exception as exc:  # pragma: no cover - environment without flask
    pytest.skip(f"webui not importable: {exc}", allow_module_level=True)

webui.app.secret_key = "test-start-backup"


def _post(monkeypatch, returncode, stderr=""):
    with open(webui.CONFIG_PATH, "w") as f:
        f.write("setup_completed: true\n")
    sentinel = os.path.join(webui.RUNTIME_DIR, "start_requested")
    if os.path.exists(sentinel):
        os.remove(sentinel)
    calls = []

    def fake_run(argv, *args, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, returncode, stdout="", stderr=stderr)

    monkeypatch.setattr(webui, "_iphone_connected", lambda: True)
    monkeypatch.setattr(webui, "_read_backup_status", lambda: {})
    monkeypatch.setattr(webui.subprocess, "run", fake_run)
    client = webui.app.test_client()
    client.post("/api/start-backup")
    with client.session_transaction() as sess:
        flashed = sess.get("_flashes", [])
    return flashed, os.path.exists(sentinel), calls


def test_start_backup_reports_systemctl_failure(monkeypatch):
    flashed, sentinel, calls = _post(monkeypatch, 1, "Unit not found.")
    assert ["systemctl", "start", "iosbackupmachine.service"] in calls
    assert flashed and flashed[0][0] == "error"
    assert "Unit not found." in flashed[0][1]
    assert not sentinel


def test_start_backup_succeeds_when_systemctl_succeeds(monkeypatch):
    flashed, sentinel, _ = _post(monkeypatch, 0)
    assert flashed and flashed[0][0] == "success"
    assert sentinel
