#!/usr/bin/env python3
"""install.py: installs agentic-mercy into ~/.claude, repairs it, or brings it forward to the version in this folder.

    ./install.sh  (Linux, macOS)      install.cmd  (Windows)      bring a Python when there is none and end here
    python3 install.py [--headless | --ci]

Running it again is safe: it changes only what differs. Health: ``python3 check.py``. Remove: ``python3
installer/uninstall.py``. The work is in ``installer/bootstrap.py``. Pure standard library.
"""
import sys
from pathlib import Path

if sys.version_info < (3, 10):
    sys.exit("This needs Python 3.10 or newer (found %d.%d). install.sh and install.cmd bring one." % sys.version_info[:2])
sys.path.insert(0, str(Path(__file__).resolve().parent / "installer"))
import bootstrap  # noqa: E402

if __name__ == "__main__":
    import places
    places.leave_project()
    raise SystemExit(bootstrap.main(sys.argv[1:]))
