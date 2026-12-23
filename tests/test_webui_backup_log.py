"""The dashboard's "Previous backup" and the "Backup log" on the Backups page."""
import json
import os
import time

import pytest

from test_webui_failsafe import _client, _write_config, webui


@pytest.fixture
def logdir(monkeypatch, tmp_path):
    _write_config(f"setup_completed: true\nbackup_dir: {json.dumps(str(tmp_path))}\n")
    monkeypatch.setattr(webui, "LOG_DIR", str(tmp_path))
    monkeypatch.setattr(webui.backup_history, "HISTORY_FILE",
                        str(tmp_path / "backup_history.jsonl"))
    monkeypatch.setattr(webui, "_read_backup_status", lambda: {"state": "backing_up", "percent": 5})
    return tmp_path


def _last(logdir, **fields):
    with open(os.path.join(logdir, "last_backup.json"), "w") as f:
        json.dump(fields, f)


def test_previous_backup_is_reported_while_one_is_running(logdir):
    ts = time.time() - 2 * 86400 - 60
    _last(logdir, completed_at=ts, seeded=False)
    data = _client().get("/api/backup-status").get_json()
    assert data["state"] == "backing_up"
    assert data["previous_backup"] == {
        "when": time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)),
        "age": "2 days ago", "estimated": False}
    assert b"2 days ago" in _client().get("/").data


def test_no_or_corrupt_record_reads_as_none(logdir):
    assert webui._previous_backup() is None
    for junk in ({}, {"completed_at": None}, {"completed_at": True}, [1]):
        with open(logdir / "last_backup.json", "w") as f:
            json.dump(junk, f)
        assert webui._previous_backup() is None


@pytest.mark.parametrize("seconds,text", [
    (-5, ""), (30, "just now"), (60, "1 minute ago"), (7200, "2 hours ago"), (86400, "1 day ago")])
def test_age_text(seconds, text):
    assert webui._age_text(seconds) == text


def test_backup_log_lists_runs_and_hides_the_older_ones(logdir):
    bh = webui.backup_history
    for i in range(22):
        bh.finish_run(bh.start_run("u", f"phone-{i}", now=1000.0 + i), "error",
                      "<b>disk</b>", now=1090.0 + i)
    bh.start_run("u", "phone-now", now=5000.0)
    html = _client().get("/backups").data.decode()
    assert html.index("phone-now") < html.index("phone-21") < html.index("phone-0<")
    assert "Running" in html and "1m" in html
    assert html.count('log-row" style="border-bottom:1px solid var(--border);" hidden') == 3
    assert "Show all 23" in html
    assert "&lt;b&gt;disk" in html


def test_empty_log_says_so(logdir):
    assert b"No backups logged yet" in _client().get("/backups").data
