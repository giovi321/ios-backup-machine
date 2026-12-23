"""Unit tests for backup_history.py - the log of past backup runs."""
import backup_history as bh


def _p(tmp_path):
    return str(tmp_path / "log" / "backup_history.jsonl")


def test_a_finished_run_is_read_back(tmp_path):
    p = _p(tmp_path)
    rid = bh.start_run("udid1", "Test iPhone", path=p, now=100.0)
    bh.finish_run(rid, "complete", verified=True, path=p, now=160.0)
    (run,) = bh.read_runs(p)
    assert (run["start"], run["end"], run["result"]) == (100.0, 160.0, "complete")
    assert (run["udid"], run["device"], run["verified"]) == ("udid1", "Test iPhone", True)


def test_newest_run_comes_first(tmp_path):
    p = _p(tmp_path)
    for t in (1.0, 2.0, 3.0):
        bh.finish_run(bh.start_run(path=p, now=t), "complete", path=p, now=t)
    assert [r["start"] for r in bh.read_runs(p)] == [3.0, 2.0, 1.0]


def test_a_run_without_an_end_was_cut_off(tmp_path):
    p = _p(tmp_path)
    bh.start_run(path=p, now=1.0)
    (run,) = bh.read_runs(p)
    assert (run["result"], run["reason"]) == ("interrupted", bh.NO_END_REASON)


def test_only_the_newest_open_run_counts_as_running(tmp_path):
    p = _p(tmp_path)
    bh.start_run(path=p, now=1.0)
    bh.start_run(path=p, now=2.0)
    assert [r["result"] for r in bh.read_runs(p, backup_active=True)] == ["running", "interrupted"]


def test_a_finished_run_is_not_running_while_the_next_one_prepares(tmp_path):
    p = _p(tmp_path)
    bh.finish_run(bh.start_run(path=p, now=1.0), "complete", path=p)
    assert bh.read_runs(p, backup_active=True)[0]["result"] == "complete"


def test_first_failure_is_kept_and_a_completed_retry_wins(tmp_path):
    p = _p(tmp_path)
    a = bh.start_run(path=p, now=1.0)
    bh.finish_run(a, "error", "iPhone is out of space", path=p)
    bh.finish_run(a, "interrupted", "iPhone unplugged", path=p)
    b = bh.start_run(path=p, now=2.0)
    bh.finish_run(b, "error", "Unknown error", path=p)
    bh.finish_run(b, "complete", path=p)
    newest, older = bh.read_runs(p)
    assert (newest["result"], newest["reason"]) == ("complete", "")
    assert (older["result"], older["reason"]) == ("error", "iPhone is out of space")


def test_a_torn_line_costs_only_itself(tmp_path):
    p = _p(tmp_path)
    bh.finish_run(bh.start_run(path=p, now=1.0), "complete", path=p)
    with open(p, "ab") as f:
        f.write(b'{"event": "start", "id": "x", "t')
    rid = bh.start_run(path=p, now=2.0)
    bh.finish_run(rid, "complete", path=p)
    assert [r["start"] for r in bh.read_runs(p)] == [2.0, 1.0]


def test_valid_json_that_is_not_a_record_is_ignored(tmp_path):
    p = tmp_path / "h.jsonl"
    p.write_text('[]\n3\nnull\n{"event":"start"}\n{"event":"start","id":"a","ts":"x"}\n'
                 '{"event":"end","id":"nobody","ts":1}\n')
    assert bh.read_runs(str(p)) == []


def test_only_the_newest_runs_are_kept(tmp_path):
    p = _p(tmp_path)
    for t in range(6):
        bh.finish_run(bh.start_run(path=p, now=float(t), keep=3), "complete", path=p)
    assert [r["start"] for r in bh.read_runs(p)] == [5.0, 4.0, 3.0]


def test_an_unwritable_log_never_raises(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("")
    p = str(blocker / "sub" / "h.jsonl")
    rid = bh.start_run(path=p)
    assert bh.finish_run(rid, "complete", path=p) is False
    assert bh.read_runs(p) == []
