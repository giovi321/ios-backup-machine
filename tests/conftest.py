"""Make the flat-installed app modules importable from the tests.

The app ships flat to /root/iosbackupmachine/ and imports siblings by bare name
(e.g. ``import sync_manager``). Mirror that by putting app/ on sys.path.

The app modules read their directories from the environment when they are first
imported, so a temporary place is set here, before any test file imports one.
"""
import os
import sys
import tempfile

_SANDBOX = tempfile.mkdtemp(prefix="iosbackup-tests-")
for _name, _sub in (("IOSBACKUP_RUNTIME_DIR", "rt"), ("IOSBACKUP_LOG_DIR", "log")):
    os.environ[_name] = os.path.join(_SANDBOX, _sub)
    os.makedirs(os.environ[_name])

APP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)
