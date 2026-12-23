#!/usr/bin/env python3
"""
backup_history.py - The log of past backup runs.

One JSON object per line in LOG_DIR, which survives reboots and power loss. A run
is two records with the same id: a start, written before the backup begins, and an
end with its result. Power loss between the two leaves a start without an end,
which is how an unfinished run is recognised later.

The display daemon is the only writer; the web UI only reads. No function here
raises: a log that cannot be written must never stop a backup.
"""
import json
import os
import time

import logutil

HISTORY_FILE = os.path.join(logutil.LOG_DIR, "backup_history.jsonl")
KEEP_RUNS = 200
NO_END_REASON = "Power lost or daemon stopped"


def _parse(line):
    """One record, or None for a line that is torn or is not a record."""
    try:
        rec = json.loads(line)
    except ValueError:
        return None
    if not isinstance(rec, dict) or rec.get("event") not in ("start", "end"):
        return None
    if not isinstance(rec.get("id"), str):
        return None
    if isinstance(rec.get("ts"), bool) or not isinstance(rec.get("ts"), (int, float)):
        return None
    return rec


def _read_records(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return [r for r in map(_parse, f) if r]
    except OSError:
        return []


def _append(rec, path):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "ab+") as f:
            # Power loss can leave half a line behind. Start on a fresh line so
            # that half cannot take this record down with it.
            if f.seek(0, os.SEEK_END) > 0:
                f.seek(-1, os.SEEK_END)
                if f.read(1) != b"\n":
                    f.write(b"\n")
            f.write(json.dumps(rec).encode("utf-8") + b"\n")
            f.flush()
            os.fsync(f.fileno())
        return True
    except (OSError, TypeError, ValueError):
        return False


def _prune(path, keep):
    """Drop everything but the newest ``keep`` runs, replacing the file in one step."""
    records = _read_records(path)
    ids = [r["id"] for r in records if r["event"] == "start"]
    if len(ids) <= keep:
        return
    wanted = set(ids[-keep:])
    tmp = f"{path}.tmp.{os.getpid()}"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            for r in records:
                if r["id"] in wanted:
                    f.write(json.dumps(r) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def start_run(udid="", device="", path=None, keep=KEEP_RUNS, now=None):
    """Record that a backup is starting. Returns the run id for finish_run."""
    path = path or HISTORY_FILE
    now = time.time() if now is None else now
    run_id = f"{int(now * 1000)}-{os.getpid()}"
    _append({"event": "start", "id": run_id, "ts": now,
             "udid": udid or "", "device": device or ""}, path)
    _prune(path, keep)
    return run_id


def finish_run(run_id, result, reason="", verified=None, path=None, now=None):
    """Record how a run ended: "complete", "interrupted" or "error"."""
    return _append({"event": "end", "id": run_id,
                    "ts": time.time() if now is None else now,
                    "result": result, "reason": reason or "",
                    "verified": verified}, path or HISTORY_FILE)


def read_runs(path=None, backup_active=False):
    """Past runs, newest first.

    ``backup_active`` says whether a backup is running now. Only then is the
    newest run without an end shown as "running"; any other run without an end
    was cut off.
    """
    runs, by_id = [], {}
    for rec in _read_records(path or HISTORY_FILE):
        if rec["event"] == "start":
            run = {"id": rec["id"], "start": rec["ts"], "end": None,
                   "udid": str(rec.get("udid") or ""),
                   "device": str(rec.get("device") or ""),
                   "result": None, "reason": "", "verified": None}
            by_id[rec["id"]] = run
            runs.append(run)
            continue
        run = by_id.get(rec["id"])
        if run is None:
            continue
        # A run that failed, was retried and then finished has two ends. The
        # first failure explains the run better than what followed it (the phone
        # being unplugged after an error), but a completed backup always counts.
        if run["result"] is None or rec.get("result") == "complete":
            run.update(end=rec["ts"], result=rec.get("result"),
                       reason=str(rec.get("reason") or ""),
                       verified=rec.get("verified"))
    for i, run in enumerate(runs):
        if run["result"] is None:
            if backup_active and i == len(runs) - 1:
                run["result"] = "running"
            else:
                run["result"], run["reason"] = "interrupted", NO_END_REASON
    runs.reverse()
    return runs
