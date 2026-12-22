"""memwatch_clerk.py: the thread of the memory guard that writes, reads and shows.

On a busy disk the write of the state file took up to nine seconds, 62 times in one afternoon (2026-12-22), and the next look at the memory waited for it. A desktop
that does not answer holds a notice for three seconds, `systemctl stop` for ten. So the loop only looks, decides and sends signals; what may wait is done here.
"""
from __future__ import annotations

import threading
from collections import deque

MOST = 200  # jobs that wait. So many come together only when the disk does not answer for a long time


class Clerk(threading.Thread):
    def __init__(self, say):
        super().__init__(daemon=True, name="memwatch-clerk")
        self._say, self._jobs, self._newest, self._bell, self._closing = say, deque(), {}, threading.Condition(), False

    def do(self, job, *args, only_newest: str = "", notice: bool = False) -> None:
        """Later and in this order, or at once while the thread does not run (`--once`, tests). Never waits. Of the jobs with the same name in ``only_newest`` that
        still wait, the last one is done: a state that is five seconds old interests nobody when a newer one is there. When too many wait, the oldest ``notice``
        goes first, then the oldest row of the log. Signals are sent by the loop itself and never stand here."""
        if not self.is_alive():
            return self._do(job, args)
        with self._bell:
            if only_newest:
                if only_newest not in self._newest:
                    self._jobs.append(only_newest)
                self._newest[only_newest] = (job, args)
            else:
                self._jobs.append((job, args, notice))
                if len(self._jobs) > MOST:
                    rows = [i for i, waiting in enumerate(self._jobs) if isinstance(waiting, tuple)]
                    del self._jobs[next((i for i in rows if self._jobs[i][2]), rows[0])]
            self._bell.notify()

    def _do(self, job, args) -> None:
        try:
            job(*args)
        except Exception as exc:  # noqa: BLE001 - one bad job never ends the guard
            self._say(f"{getattr(job, '__name__', 'job')}: {type(exc).__name__}: {exc}")

    def run(self) -> None:
        while True:
            with self._bell:
                while not self._jobs and not self._closing:
                    self._bell.wait()
                if not self._jobs:
                    return
                job = self._jobs.popleft()
                if isinstance(job, str):
                    job = self._newest.pop(job)
            self._do(*job[:2])

    def close(self, timeout: float) -> None:
        """What waits is still done, for this long."""
        with self._bell:
            self._closing = True
            self._bell.notify()
        if self.is_alive():
            self.join(timeout)
