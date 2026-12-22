"""oomguard_setup.py: what the memory guard writes and starts, with a fake systemd. Moving running sessions is in test_oomguard_integration.py."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from oomfakes import LIVE, FakeRun, ensure, guard, which  # noqa: F401 (guard is a fixture)

import oomguard_setup as og
from lib import platform as plat

pytestmark = pytest.mark.skipif(plat.IS_WINDOWS, reason="systemd user units: Linux only")
OLD_UNIT = "# agentic-mercy oomguard old\n"


def snapshot(home):
    return {p: p.read_bytes() for p in sorted(home.rglob("*")) if p.is_file()}


def test_a_fresh_home_gets_everything(guard):
    rows, run = ensure(guard)
    for want in ("drop-in 10-oom.conf: CREATED", "unit claude-memwatch.service: CREATED", "unit claude-restore.service: CREATED",
                 "systemctl daemon-reload: OK", "claude-memwatch: ENABLED", "claude-restore: ENABLED"):
        assert want in rows, (want, rows)
    unit = (guard.units / "claude-memwatch.service").read_text(encoding="utf-8")
    assert f"ExecStart={plat.python_exe()} {guard.root / 'hooks'}/tools/memwatch.py" in unit and "{" not in unit
    assert "\nSlice=session.slice\n" in unit and "Nice=" not in unit and "CPUWeight=" not in unit  # on time while all of app.slice is busy, and no shares switched on there
    restore = (guard.units / "claude-restore.service").read_text(encoding="utf-8")
    assert "\nKillMode=process\n" in restore  # the tmux server it starts must outlive the one-time service
    assert ["systemctl", "--user", "enable", "--now", "claude-memwatch"] in run.calls


def test_a_second_run_changes_nothing(guard):
    ensure(guard)
    before = snapshot(guard.home)
    rows, run = ensure(guard, run=FakeRun(**LIVE))
    assert all(r.split(": ", 1)[1].startswith(("PRESENT", "OK")) for r in rows), rows
    assert snapshot(guard.home) == before and not run.mutating()


def test_files_of_the_user_are_kept(guard):
    drop, unit = guard.units.parent / "user.conf.d" / "10-oom.conf", guard.units / "claude-memwatch.service"
    for p, body in ((drop, "[Manager]\nDefaultOOMPolicy=kill\n"), (unit, "[Service]\nExecStart=/bin/true\n")):
        p.parent.mkdir(parents=True)
        p.write_text(body, encoding="utf-8")
    rows, _ = ensure(guard)
    assert "drop-in 10-oom.conf: KEPT (user file differs; wanted DefaultOOMPolicy=continue)" in rows
    assert "unit claude-memwatch.service: KEPT (user unit)" in rows
    assert drop.read_text(encoding="utf-8").endswith("kill\n") and "true" in unit.read_text(encoding="utf-8")


def test_a_changed_unit_restarts_the_running_service_after_the_reload(guard):
    guard.units.mkdir(parents=True)
    (guard.units / "claude-memwatch.service").write_text(OLD_UNIT, encoding="utf-8")
    rows, run = ensure(guard, dry=True, run=FakeRun(**LIVE))
    assert {"unit claude-memwatch.service: WOULD-UPDATE", "claude-memwatch: WOULD-RESTART"} <= set(rows) and not run.mutating()
    rows, run = ensure(guard, run=FakeRun(**LIVE))
    assert {"unit claude-memwatch.service: UPDATED", "claude-memwatch: RESTARTED"} <= set(rows)
    calls = [c[2:] for c in run.calls]
    assert calls.index(["try-restart", "claude-memwatch"]) > calls.index(["daemon-reload"])
    rows, run = ensure(guard, run=FakeRun(**LIVE))
    assert "claude-memwatch: OK" in rows and not run.mutating()


def test_a_unit_that_appears_under_a_running_service_restarts_it(guard):
    rows, _ = ensure(guard, run=FakeRun(**LIVE))
    assert {"unit claude-memwatch.service: CREATED", "claude-memwatch: RESTARTED"} <= set(rows)


def test_restoring_sessions_can_be_switched_off(guard):
    (guard.home / ".claude" / "oomguard.local.json").write_text(json.dumps({"restore_enabled": False}), encoding="utf-8")
    rows, run = ensure(guard, run=FakeRun(**{"is-enabled:claude-restore": "enabled"}))
    assert "claude-restore: DISABLED" in rows and ["systemctl", "--user", "disable", "--now", "claude-restore"] in run.calls
    (guard.root / "scripts" / "restore_sessions.py").unlink()
    assert "claude-restore: SKIP(restore_sessions.py absent)" in ensure(guard)[0]


def test_a_dry_run_changes_nothing(guard):
    before = snapshot(guard.home)
    (guard.linger.parent / "nobody").mkdir()
    rows, run = ensure(guard, dry=True, linger_dir=guard.linger.parent / "nobody")
    assert all(r.split(": ", 1)[1].startswith("WOULD-") for r in rows), rows
    assert snapshot(guard.home) == before and not run.mutating()


def test_without_a_user_manager_and_on_windows_there_is_one_row(guard, monkeypatch):
    before = snapshot(guard.home)
    assert ensure(guard, bus=None)[0] == [og.NO_MANAGER]
    monkeypatch.setattr(og.plat, "IS_WINDOWS", True)
    assert ensure(guard)[0] == [og.NO_MANAGER] and snapshot(guard.home) == before


@pytest.mark.parametrize("how", ["foreign-home", "env"])
def test_a_sandbox_writes_files_but_starts_nothing(guard, monkeypatch, how):
    monkeypatch.setattr(og.plat, "systemd_user_bus", lambda: Path("/fake/bus"))
    if how == "env":
        monkeypatch.setenv("AGENTIC_MERCY_SANDBOX", "1")
        monkeypatch.setattr(og, "_foreign_home", lambda h: False)  # as if home were the real one
    else:
        monkeypatch.delenv("AGENTIC_MERCY_SANDBOX", raising=False)
    run = FakeRun(**LIVE)
    rows = og.ensure(False, home=guard.home, run=run, which=which, root=guard.root, proc_root=guard.proc)
    assert run.calls == [] and (guard.units / "claude-memwatch.service").is_file()
    assert {"claude-memwatch: SKIP(sandbox)", "linger: SKIP(sandbox)", "attach: SKIP(sandbox)"} <= set(rows)


def test_systemd_accepts_the_units(guard):
    if not shutil.which("systemd-analyze") or plat.systemd_user_bus() is None:
        pytest.skip("systemd-analyze or a user manager missing")
    ensure(guard)
    units = sorted(str(p) for p in guard.units.glob("*.service"))
    p = subprocess.run(["systemd-analyze", "--user", "verify", *units], capture_output=True, text=True, timeout=60)
    errors = [ln for ln in p.stderr.splitlines() if "claude-" in ln and "Documentation" not in ln]
    assert p.returncode == 0 or not errors, p.stderr


def test_lingering_is_switched_on_once_and_can_be_declined(guard, tmp_path):
    empty = tmp_path / "nobody"
    empty.mkdir()

    def linger(rc=0, dry=False, find=which):
        calls = []

        def run(cmd, timeout=None, **_):
            calls.append(list(cmd))
            return subprocess.CompletedProcess(cmd, rc, "", "")
        return og._linger(run, dry, find, guard.home, empty, user="u1"), calls
    assert linger() == ("linger: ENABLED", [["loginctl", "enable-linger", "u1"]])
    assert linger(dry=True) == ("linger: WOULD-ENABLE", [])
    assert linger(rc=1)[0] == "linger: WARN(rc=1; run: sudo loginctl enable-linger u1)"
    assert linger(find=lambda n: None)[0] == "linger: SKIP(no loginctl)"
    (empty / "u1").write_text("", encoding="utf-8")
    assert linger() == ("linger: OK", [])
    (guard.home / ".claude" / "oomguard.local.json").write_text('{"linger": false}', encoding="utf-8")
    assert linger() == ("linger: SKIP(oomguard.local.json)", [])


@pytest.mark.parametrize("last, rc", [(og.NO_MANAGER, 3), ("claude-memwatch: OK", 0)])
def test_the_exit_code_tells_nothing_to_do_from_done(monkeypatch, capsys, last, rc):
    monkeypatch.setattr(og, "ensure", lambda dry=False, **_k: ["x: PRESENT", last])
    assert og.main(["--apply"]) == rc and last in capsys.readouterr().out
