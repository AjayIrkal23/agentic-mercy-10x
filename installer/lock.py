"""lock.py: one installer, update or daily run at a time, on every system.

``state/install.lock`` is an exclusive lock of the operating system: it goes away with the process that holds it, so a
crash or a reboot never leaves it behind. A second run changes nothing and says so. The installer hands its lock down to
the processes it starts (``AGENTIC_MERCY_LOCK_HELD``), because they are the same run. Pure standard library.
"""
from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path

_HOOKS = Path(__file__).resolve().parents[1] / "hooks"
if str(_HOOKS) not in sys.path:
    sys.path.insert(0, str(_HOOKS))
from lib import platform as plat  # noqa: E402

BUSY = "another install or update is running; nothing was changed"
HELD = "AGENTIC_MERCY_LOCK_HELD"


def _try(fh) -> bool:
    try:
        import fcntl  # noqa: PLC0415
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except ImportError:  # Windows: the first byte of the file
        import msvcrt  # noqa: PLC0415
        try:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    except OSError:
        return False


@contextlib.contextmanager
def hold(path: Path | None = None):
    """``with hold() as mine:`` is True while this run may change things."""
    if os.environ.get(HELD):
        yield True
        return
    path = path or plat.state_dir() / "install.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+", encoding="utf-8") as fh:
        mine = _try(fh)
        if mine:
            os.environ[HELD] = str(os.getpid())
        try:
            yield mine
        finally:
            if mine:
                os.environ.pop(HELD, None)
