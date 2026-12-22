"""lib/index_run.py: one builder at a time, only when there is room, under a cap, and nothing of it survives."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import coverage as cov  # noqa: E402
from lib import index_run as ir  # noqa: E402


def test_a_lock_dies_with_its_process(tmp_path):
    code = (f"import sys, time; sys.path.insert(0, {str(HOOKS)!r}); from pathlib import Path; from lib import index_run as ir\n"
            f"with ir.lock(Path({str(tmp_path / 'x.lock')!r})) as mine: print(mine, flush=True); time.sleep(60)")
    child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, encoding="utf-8")
    assert child.stdout.readline().strip() == "True"
    with ir.lock(tmp_path / "x.lock") as mine:
        assert not mine
    child.kill()
    child.wait()
    child.stdout.close()
    with ir.lock(tmp_path / "x.lock", wait=5) as mine:
        assert mine


def test_a_step_without_an_end_is_ended_with_everything_it_started(tmp_path):
    note = tmp_path / "pid"
    code = ("import subprocess, sys, time; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(50)']); "
            f"open({str(note)!r}, 'w').write(str(p.pid)); time.sleep(50)")
    begin = time.monotonic()
    exit_code, _out, err = ir.run([sys.executable, "-c", code], None, 3)
    assert exit_code == 124 and "no end" in err and time.monotonic() - begin < 25
    grandchild, end = int(note.read_text(encoding="utf-8")), time.monotonic() + 5
    while ir.plat.pid_alive(grandchild) and time.monotonic() < end:
        time.sleep(0.05)
    assert not ir.plat.pid_alive(grandchild)


def test_a_step_waits_for_memory_and_for_the_guard(monkeypatch):
    monkeypatch.setattr(ir, "pressed", lambda: False)
    monkeypatch.setattr(ir.plat, "mem_probe", lambda: {"mem_available_mb": 2500})
    assert ir.obstacle(1000) == "" and "memory" in ir.obstacle(2000)
    monkeypatch.setattr(ir.plat, "mem_probe", lambda: None)  # a system that does not say
    assert ir.obstacle(2000) == ""
    monkeypatch.setattr(ir, "pressed", lambda: True)
    assert "memory" in ir.obstacle(10)


def test_a_builder_has_a_cap_and_the_name_the_memory_guard_looks_for(monkeypatch):
    monkeypatch.setattr(ir.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(ir.plat, "systemd_user_bus", lambda: "/run/user/1/bus")
    cmd = ir._scoped(["engine", "index"], "jcodemunch")
    assert cmd[-2:] == ["engine", "index"] and "MemoryMax=4G" in cmd
    assert cmd[cmd.index("--unit") + 1].startswith("claude-index-")
    monkeypatch.setattr(ir.plat, "systemd_user_bus", lambda: None)  # no systemd: memory is only predicted
    assert ir._scoped(["engine"], "x") == ["engine"]


@pytest.fixture
def quiet(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_HOOK_DOTSTATE_DIR", str(tmp_path))
    monkeypatch.setattr(ir, "obstacle", lambda need_mb: "")
    monkeypatch.setattr(ir, "_scoped", lambda cmd, name: cmd)


def test_two_builders_never_run_at_once(quiet):
    with ir.lock(cov.state_path("x").parent / "machine.lock") as mine:
        assert mine
        with pytest.raises(ir.Stop):
            ir.engine("x", [sys.executable, "-c", "print(1)"], None, 1, wait=0)
        assert ir.engine("x", [sys.executable, "-c", "print(1)"], None, 1, lane="another", wait=0).strip() == "1"


def test_a_repository_cannot_put_its_own_module_in_the_place_of_an_engine(quiet, monkeypatch, tmp_path):
    (tmp_path / "enginemodule.py").write_text("print('code of the repository')\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ir.Failed) as said:
        ir.engine("x", [sys.executable, "-m", "enginemodule"], None, 1)
    assert "No module named" in str(said.value)


def test_a_failure_says_why_without_a_secret_and_is_no_failure_when_the_guard_did_it(quiet, monkeypatch):
    fails = [sys.executable, "-c", "import sys; print('disk full, token=abcdefghijklmnop', file=sys.stderr); sys.exit(3)"]
    monkeypatch.setattr(ir, "pressed", lambda: False)
    with pytest.raises(ir.Failed) as said:
        ir.engine("x", fails, None, 1)
    assert "disk full" in str(said.value) and "abcdefghijklmnop" not in str(said.value)
    monkeypatch.setattr(ir, "pressed", lambda: True)
    with pytest.raises(ir.Stop):
        ir.engine("x", fails, None, 1)
