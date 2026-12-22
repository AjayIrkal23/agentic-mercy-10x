"""oomguard_unit.py: does the memory guard's service run, and does it run today's code?"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from oomfakes import LIVE, FakeRun, daemon, ensure, guard  # noqa: F401 (guard is a fixture)

import oomguard_unit as unit
from lib import platform as plat

pytestmark = pytest.mark.skipif(plat.IS_WINDOWS, reason="systemd user units: Linux only")
RESTART = ["systemctl", "--user", "restart", "claude-memwatch"]


@pytest.mark.parametrize("started_ago, code_ago, tier, says", [
    (3600, 60, "ok", "memwatch-code: RESTARTED(code newer than daemon)"),
    (3600, 60, "crit", "memwatch-code: SKIP(crit: restart later)"),  # a restart now would leave the machine without its guard
    (30, 3600, "ok", "memwatch-code: OK(current)")])
def test_a_service_older_than_its_code_restarts_itself(guard, monkeypatch, started_ago, code_ago, tier, says):
    ensure(guard)
    monkeypatch.setattr(unit, "_tier", lambda: tier)
    rows, run = ensure(guard, run=daemon(guard, started_ago, code_ago))
    assert says in rows and (RESTART in run.calls) is ("RESTARTED" in says)


def test_a_dry_run_and_a_service_that_does_not_run_say_nothing_about_code(guard):
    ensure(guard)
    for rows, run in (ensure(guard, dry=True, run=daemon(guard, 3600)), ensure(guard, run=FakeRun(**LIVE))):
        assert not [r for r in rows if r.startswith("memwatch-code")] and RESTART not in run.calls


def test_a_change_in_a_library_it_imports_counts_too(guard):
    run = daemon(guard, started_ago=30, code_ago=3600)
    assert unit.code_newer_than_daemon(run, guard.root, proc_root=guard.proc) is False
    for name in ("platform.py", "memwatch_ladder.py"):
        lib = guard.root / "hooks" / "lib" / name
        lib.parent.mkdir(parents=True, exist_ok=True)
        lib.write_text("# touched\n", encoding="utf-8")
        assert unit.code_newer_than_daemon(run, guard.root, proc_root=guard.proc) is True, name
        lib.unlink()


def test_every_file_it_loads_is_on_the_list():
    """The list is by hand; a module missing here keeps running its old code after an update."""
    root = Path(__file__).resolve().parents[1]
    listed = {f for name in unit.CODE for f in root.glob(name)}
    asks = ("import runpy, sys; g = runpy.run_path(sys.argv[1]); files = [getattr(m, '__file__', '') for m in list(sys.modules.values())]; "
            "print(*[f for f in [*files, g['ledger'].__file__] if f], sep='\\n')")
    out = subprocess.run([sys.executable, "-B", "-c", asks, str(root / "hooks" / "tools" / "memwatch.py")], capture_output=True, text=True, timeout=30).stdout
    loaded = {Path(f) for f in out.splitlines() if Path(f).is_relative_to(root) and Path(f).name != "__init__.py"}
    assert len(loaded) > 10 and loaded <= listed
    assert all(any(root.glob(name)) for name in unit.CODE)


def answer(rc, out=""):
    return lambda cmd, timeout=None: subprocess.CompletedProcess(cmd, rc, out, "")


@pytest.mark.parametrize("run, found, bus, expect", [
    (answer(0, "active\n"), True, "/run/bus", "active"), (answer(3, "inactive\n"), True, "/run/bus", "inactive"),
    (answer(3, "failed\n"), True, "/run/bus", "inactive"), (answer(124), True, "/run/bus", "unknown"),
    (answer(127), True, "/run/bus", "unknown"), (answer(0, "active\n"), False, "/run/bus", "unknown"),
    (answer(0, "active\n"), True, None, "unknown")])
def test_no_answer_is_not_the_same_as_not_running(run, found, bus, expect):
    assert unit.unit_state(run=run, which=lambda n: "/bin/" + n if found else None, bus=bus and Path(bus)) == expect


def test_starting_it_and_its_file(tmp_path, monkeypatch):
    seen = []
    assert unit.start_unit(run=lambda cmd, timeout=None: seen.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", "")) == 0
    assert seen == [["systemctl", "--user", "start", "claude-memwatch"]]
    assert unit.unit_file(tmp_path) == tmp_path / ".config" / "systemd" / "user" / "claude-memwatch.service"
    monkeypatch.setattr(unit.plat, "IS_WINDOWS", True)
    assert unit.unit_state(run=answer(0, "active\n"), which=lambda n: "x", bus=Path("/b")) == "unknown"
