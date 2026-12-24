"""The failed-sync screen names the reason once, whole, and inside the screen."""
import re

import pytest

from test_daemon_hardening import ibm

sm = ibm._sync_manager


def test_the_heading_is_not_repeated():
    message = sm.build_failure("ssh_connection_failed", exit_code=255)["message"]
    block = ibm.sync_failed_block(message)
    assert block == f"Sync failed\n{sm.SYNC_REASONS['ssh_connection_failed']}"


def test_a_partial_transfer_shows_how_far_it_got_and_still_the_reason():
    message = sm.build_failure("remote_timeout", exit_code=30, pct=40,
                               bytes_transferred=20 * 1024**3, bytes_total=50 * 1024**3,
                               duration=4200)["message"]
    assert ibm.sync_failed_block(message) == (
        f"Sync failed at 40%\n{sm.SYNC_REASONS['remote_timeout']}")


@pytest.mark.parametrize("code", sorted(sm.SYNC_REASONS))
def test_every_reason_is_shown_whole(code):
    message = sm.build_failure(code, exit_code=12, pct=99, duration=4200)["message"]
    assert ibm.sync_failed_block(message).endswith(f"\n{sm.SYNC_REASONS[code]}")


def test_a_reason_with_a_colon_is_kept():
    message = sm.build_failure("internal_error", detail="cannot open: no such file")["message"]
    assert ibm.sync_failed_block(message) == "Sync failed\ncannot open: no such file"


def test_a_message_in_another_form_is_shown_as_it_is():
    assert ibm.sync_failed_block("Sync already running") == "Sync failed\nSync already running"
    assert ibm.sync_failed_block("") == "Sync failed"
    assert ibm.sync_failed_block(None) == "Sync failed"


def test_a_very_long_reason_is_cut_with_dots():
    reason = ibm.sync_failed_block("Sync failed: " + "word " * 60).split("\n")[1]
    assert len(reason) <= ibm.SYNC_REASON_MAX and reason.endswith("...")


def test_no_screen_builds_the_text_by_hand():
    source = open(ibm.__file__, encoding="utf-8").read()
    assert not re.search(r'center_block=f"Sync failed', source)
    assert source.count("sync_failed_block(") == 3
