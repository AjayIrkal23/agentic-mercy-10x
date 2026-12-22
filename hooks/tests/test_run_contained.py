"""run_contained.py and lib/turn_env.sh with real processes: nothing of a project's check survives it, however it ends.

On 2026-12-22 four workers of a crashed test runner kept 15 GB and froze the PC. "scope" is Linux with systemd, "plain" is every other system.
"""
import contextlib
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import platform as plat, turn_env  # noqa: E402

RUNNER = """import os, subprocess, sys, time
note, how, *step = sys.argv[1:]
if step:  # a process in between, which ends at once: the worker is detached, has no parent any more, and keeps the output open
    away = {"creationflags": 0x208} if os.name == "nt" else {"start_new_session": True}
    sleep = ["systemd-run", "--user", "--scope", "--quiet", "sleep", "97"] if how == "moves" else [sys.executable, "-c", "import time; time.sleep(97)"]
    worker = subprocess.Popen(sleep, **away)
    time.sleep(1 if how == "moves" else 0)
    with open(note + ".new", "w") as fh:
        fh.write(f"{step[0]} {worker.pid}")
    os.replace(note + ".new", note)
    os._exit(0)
subprocess.run([sys.executable, __file__, note, how, str(os.getpid())])
print("the runner speaks", flush=True)
if how == "hangs":
    time.sleep(97)
hog = []
while how == "eats" and len(hog) < 80:  # 800 MB at the most, should the cap fail
    hog.append(b"x" * (10 << 20))
    time.sleep(0.05)
sys.exit(3 if how == "crashes" else 0)
"""


@pytest.fixture(params=["scope", "plain"])
def mode(request, tmp_path, monkeypatch):
    monkeypatch.setattr(turn_env, "room", contextlib.nullcontext)
    if request.param == "scope" and not plat.systemd_user_bus():
        pytest.skip("no systemd user session")
    if request.param == "plain":
        monkeypatch.setattr(plat, "systemd_user_bus", lambda: None)
    (tmp_path / "runner.py").write_text(RUNNER, encoding="utf-8")
    return request.param


def runner(tmp_path, how):
    return [sys.executable, str(tmp_path / "runner.py"), str(tmp_path / "pids"), how]


def alive(tmp_path):
    """The runner and its worker, those of them that still run. A dead process that nobody collected yet does not count."""
    pids = (tmp_path / "pids").read_text(encoding="utf-8").split()
    if os.name != "nt":
        states = {p: subprocess.run(["ps", "-o", "stat=", "-p", p], capture_output=True, text=True).stdout.strip() for p in pids}
        return [p for p in pids if states[p] and not states[p].startswith("Z")]
    return [p for p in pids if plat.pid_alive(int(p))]


def wait_for(true, seconds=30):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.05)


@pytest.mark.parametrize("how, code", [("ends well", 0), ("crashes", 3), ("moves", 0)])
def test_when_the_runner_is_done_its_worker_is_gone(mode, tmp_path, how, code):
    if how == "moves" and mode == "plain":
        pytest.skip("needs a scope to move to")
    assert turn_env.sh("test", runner(tmp_path, how), tmp_path, 60) == (code, "the runner speaks\n")
    assert alive(tmp_path) == []


def test_a_runner_without_an_end_is_stopped_with_everything_it_started(mode, tmp_path):
    with pytest.raises(turn_env.Skip, match="stopped after 2 s"):
        turn_env.sh("test", runner(tmp_path, "hangs"), tmp_path, 2)
    assert alive(tmp_path) == []


def test_a_runner_that_eats_memory_stops_at_its_cap_and_does_not_count_as_a_failing_test(mode, tmp_path, monkeypatch):
    monkeypatch.setitem(turn_env.CAP_MB, "test", 200)
    with pytest.raises(turn_env.Skip, match="memory cap of 0.2 GB"):
        turn_env.sh("test", runner(tmp_path, "eats"), tmp_path, 60)
    assert alive(tmp_path) == []


def kill_tree(pid):
    """What Claude Code does to a hook that takes too long: the process and everything below it, found by parent id."""
    if os.name == "nt":
        return subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
    rows = [tuple(map(int, line.split())) for line in subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True).stdout.splitlines()]
    tree = [pid]
    for parent in tree:
        tree += [child for child, up in rows if up == parent]
    for each in tree:
        with contextlib.suppress(ProcessLookupError):
            os.kill(each, signal.SIGKILL)


@pytest.mark.parametrize("end", [subprocess.Popen.terminate, subprocess.Popen.kill, lambda proc: kill_tree(proc.pid)], ids=["asked to end", "killed", "killed with its tree"])
def test_when_the_hook_dies_the_check_dies(mode, tmp_path, end):
    hook = subprocess.Popen([sys.executable, "-c", f"""import contextlib, sys
sys.path.insert(0, {str(HOOKS)!r})
from pathlib import Path
from lib import turn_env
turn_env.room = contextlib.nullcontext
if {mode!r} == "plain":
    turn_env.plat.systemd_user_bus = lambda: None
turn_env.sh("test", {runner(tmp_path, "hangs")!r}, Path({str(tmp_path)!r}), 90)
"""])
    wait_for((tmp_path / "pids").exists)
    assert len(alive(tmp_path)) == 2
    end(hook)
    hook.wait()
    wait_for(lambda: alive(tmp_path) == [])


def test_when_claude_code_is_killed_the_hook_ends_too(tmp_path):
    """Nobody ends the hook then: its parent is gone, and it would wait for the check until the time limit."""
    child = f"""import importlib.util, time
spec = importlib.util.spec_from_file_location("finish_check", {str(HOOKS / "finish-check.py")!r})
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)
hook.in_the_background()
open({str(tmp_path / "ready")!r}, "w").close()
time.sleep(97)
"""
    claude = subprocess.Popen([sys.executable, "-c", f"import subprocess, sys; p = subprocess.Popen([sys.executable, '-c', {child!r}]); "
                               f"open({str(tmp_path / 'pids')!r}, 'w').write(str(p.pid)); p.wait()"])
    wait_for((tmp_path / "ready").exists)
    assert alive(tmp_path)
    claude.kill()
    claude.wait()
    wait_for(lambda: alive(tmp_path) == [])


def test_other_processes_of_the_user_are_left_alone(mode, tmp_path):
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        turn_env.sh("test", runner(tmp_path, "ends well"), tmp_path, 60)
        assert other.poll() is None
    finally:
        other.kill()
        other.wait()


def test_a_command_that_cannot_start_says_so(mode, tmp_path):
    with pytest.raises(turn_env.Skip, match="could not start"):
        turn_env.sh("test", [str(tmp_path / "nothing")], tmp_path, 20)
