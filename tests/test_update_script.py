"""update.sh reaches origin/main, also after the history there was replaced."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "update.sh"


def _bash():
    if os.name != "nt":
        return shutil.which("bash")
    # On Windows a bare "bash" can be the WSL launcher; use the one Git ships.
    git = shutil.which("git")
    for parent in Path(git).parents if git else ():
        if (parent / "bin" / "bash.exe").is_file():
            return str(parent / "bin" / "bash.exe")
    return None


BASH = _bash()
pytestmark = pytest.mark.skipif(not (BASH and shutil.which("git")), reason="needs bash and git")


def _git(cwd, *args, check=True):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          cwd=cwd, env=env, check=check, capture_output=True, text=True).stdout.strip()


def _commit(repo, text, name="app.txt"):
    (repo / name).write_text(text)
    _git(repo, "add", name)
    _git(repo, "commit", "-qm", text)


def _pull(device):
    source = SCRIPT.read_text(encoding="utf-8")
    function = re.search(r"^pull_latest\(\) \{\n.*?^\}\n", source, re.S | re.M).group()
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run([BASH, "-c", f"set -euo pipefail\n{function}\ngit fetch -q origin\npull_latest"],
                          cwd=device, env=env, capture_output=True, text=True)


@pytest.fixture
def repos(tmp_path):
    origin, device = tmp_path / "origin", tmp_path / "device"
    origin.mkdir()
    _git(origin, "init", "-q", "-b", "main")
    _commit(origin, "one")
    _git(tmp_path, "clone", "-q", str(origin), str(device))
    return origin, device


def _replace_history(origin):
    _git(origin, "checkout", "-q", "--orphan", "new")
    _git(origin, "commit", "-qm", "one, again")
    _commit(origin, "two")
    _git(origin, "branch", "-M", "new", "main")


def _backups(device):
    return _git(device, "branch", "--list", "before-update-*").split()


def test_a_normal_update_makes_no_backup_branch(repos):
    origin, device = repos
    _commit(origin, "two")
    assert _pull(device).returncode == 0
    assert (device / "app.txt").read_text() == "two"
    assert _backups(device) == []


def test_a_replaced_history_is_followed_and_the_old_state_kept(repos):
    origin, device = repos
    old = _git(device, "rev-parse", "HEAD")
    _replace_history(origin)
    result = _pull(device)
    assert result.returncode == 0, result.stderr
    assert (device / "app.txt").read_text() == "two"
    assert _git(device, "rev-parse", "HEAD") == _git(origin, "rev-parse", "main")
    (backup,) = _backups(device)
    assert _git(device, "rev-parse", backup) == old

    # The next update is a normal one again.
    _commit(origin, "three")
    assert _pull(device).returncode == 0
    assert (device / "app.txt").read_text() == "three"
    assert len(_backups(device)) == 1


def test_a_local_edit_is_not_overwritten(repos):
    origin, device = repos
    old = _git(device, "rev-parse", "HEAD")
    (device / "app.txt").write_text("my edit")
    _replace_history(origin)
    assert _pull(device).returncode != 0
    assert (device / "app.txt").read_text() == "my edit"
    assert _git(device, "rev-parse", "HEAD") == old


def test_the_script_uses_it():
    assert "\npull_latest || {" in SCRIPT.read_text(encoding="utf-8")
