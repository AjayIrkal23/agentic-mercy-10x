"""The installer's last steps: a browser that loads slowly does not hold up an install, and nothing of it is left running or lying about."""
import os
import sys
import time

import pytest

# as Playwright does it: the program starts another one, and that one loads into the temporary folder
LOADS = """
import os, subprocess, sys, tempfile
child = "import os, sys, tempfile, time; open(os.path.join(tempfile.gettempdir(), 'part.zip'), 'w').close(); open(sys.argv[1], 'w').write(f'{os.getpid()} {tempfile.gettempdir()}'); time.sleep(float(sys.argv[2]))"
sys.exit(subprocess.run([sys.executable, "-c", child, *sys.argv[1:3]]).returncode or int(sys.argv[3]))
"""


@pytest.fixture
def step(machine, monkeypatch):
    import selfheal
    monkeypatch.setattr(selfheal, "INSTALL_MIN", 2 / 60)
    monkeypatch.setattr(selfheal, "DAILY_MIN", 2 / 60)
    said, state = machine.home / "said", selfheal.plat.state_dir() / "selfheal-daily.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text('{"at": "2999-01-01T00:00:00+00:00"}', encoding="utf-8")

    def run(seconds, code=0, daily=False, dry=False):
        cmd = [sys.executable, "-c", LOADS, str(said), str(seconds), str(code)]
        rows = dict(selfheal._post_steps({"post_steps": [{"id": "browser", "cmd": cmd, "network": True}]}, dry, daily))
        run.due = not state.exists()
        return rows["browser"]
    run.said, run.tools = said, machine.tools
    yield run
    state.unlink(missing_ok=True)


def alive(pid: int) -> bool:
    from lib import platform as plat
    for _ in range(40):
        if not plat.pid_alive(pid):
            return False
        time.sleep(0.05)
    return True


def test_a_slow_download_is_left_to_the_next_session(step):
    t = time.monotonic()
    assert step(60).startswith("LATER(") and time.monotonic() - t < 30
    pid, folder = step.said.read_text(encoding="utf-8").split(" ", 1)
    assert step.due and not alive(int(pid))
    assert str(step.tools) in folder and not os.path.exists(folder)  # /tmp may be memory


def test_the_daily_run_that_nobody_waits_for_says_so(step):
    assert step(60, daily=True).startswith("WARN(") and not step.due


def test_what_ends_in_time_is_judged_by_its_code(step):
    assert step(0) == "OK" and step(0, code=3).startswith("WARN(rc=3") and not step.due


def test_the_plan_starts_nothing(step):
    assert step(0, dry=True) == "WOULD-RUN" and not step.said.exists() and not (step.tools / "cache").exists()
