"""The whiteboard on a computer: it is set up once and starts with it, somebody's own board and somebody's "off" stay, and the drawings are
never touched."""
import json
import os
from types import SimpleNamespace

import pytest
from ccfakes import cc  # noqa: F401 (a fixture)
from excalidrawfakes import OTHER, ROOT, Systemd, pc  # noqa: F401 (a fixture)
from winfakes import FakeRegistry, Runs


def setup(pc, run, **kw):
    return dict(pc.setup.ensure(run=run, **kw))


def test_a_new_linux_computer_gets_command_service_and_menu_and_a_second_run_changes_nothing(pc):
    ctl = Systemd()
    rows = setup(pc, ctl)
    assert rows == {"excalidraw-canvas": "CREATED", "whiteboard": "ENABLED", "whiteboard-menu": "CREATED"}
    launcher = str(pc.claude / "installer" / "excalidraw_run.py")
    unit = pc.board.unit_file().read_text(encoding="utf-8")
    assert f'ExecStart="/usr/bin/python3" "{launcher}" --serve' in unit and f'ExecStartPost="/usr/bin/python3" "{launcher}" --wait' in unit
    assert "Type=simple" in unit and "Restart=on-failure" in unit and "MemoryMax=" in unit
    assert ["systemctl", "--user", "enable", "--now", "excalidraw-canvas"] in ctl.calls
    assert launcher in pc.command.read_text(encoding="utf-8") and (os.name != "posix" or os.access(pc.command, os.X_OK))
    assert "--open" in pc.menu.read_text(encoding="utf-8")
    again = Systemd("enabled", "active")
    pc.answers[0] = {"pid": 7}
    assert set(setup(pc, again).values()) == {"PRESENT"} and again.changes() == []


def test_a_service_the_user_disabled_or_removed_stays_that_way_and_one_they_stopped_stays_stopped(pc, monkeypatch):
    import detect
    setup(pc, Systemd())
    stopped = Systemd("enabled", "inactive")
    assert setup(pc, stopped)["whiteboard"] == "PRESENT" and stopped.changes() == []
    monkeypatch.setattr(detect, "python", lambda: "/opt/python3")  # an update that rewrites the unit
    off = Systemd("disabled")
    assert setup(pc, off)["whiteboard"].startswith("SKIP(you disabled") and off.changes() == ["daemon-reload"]
    pc.board.unit_file().unlink()
    gone = Systemd()
    assert setup(pc, gone)["whiteboard"].startswith("SKIP(you removed") and gone.changes() == [] and not pc.board.unit_file().exists()


def test_a_service_that_gave_up_is_started_again(pc):
    setup(pc, Systemd())
    ctl = Systemd("enabled", "failed")
    assert setup(pc, ctl)["whiteboard"] == "RESTARTED" and ctl.changes() == ["reset-failed", "restart"]


def test_a_new_version_of_the_program_restarts_the_board_that_runs(pc, monkeypatch):
    import deps
    import places
    setup(pc, Systemd())
    newer = pc.tools / "npm" / "newer"
    (newer / "node_modules" / "mcp-excalidraw-server" / "dist").mkdir(parents=True)
    (newer / "node_modules" / "mcp-excalidraw-server" / "dist" / "server.js").write_text("", encoding="utf-8")
    places.finish(newer)
    monkeypatch.setattr(deps, "npm_folder", lambda: newer)
    pc.answers[0] = {"pid": 7}
    ctl = Systemd("enabled", "active")
    assert setup(pc, ctl)["whiteboard"] == "RESTARTED" and ctl.changes() == ["daemon-reload", "reset-failed", "restart"]


@pytest.mark.skipif(os.name != "posix", reason="the hand-made files of Linux")
@pytest.mark.parametrize("theirs", [".config/systemd/user/excalidraw-canvas.service", ".local/bin/excalidraw-canvas"])
def test_a_board_of_the_users_own_stays_and_nothing_is_set_up_beside_it(pc, theirs):
    own = pc.home / theirs
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_bytes(b"#!/bin/sh\n# my own board\n")
    ctl = Systemd()
    rows = setup(pc, ctl)
    assert list(rows) == ["whiteboard"] and rows["whiteboard"].startswith("KEPT") and str(own) in rows["whiteboard"]
    assert own.read_bytes() == b"#!/bin/sh\n# my own board\n" and ctl.calls == [] and not pc.menu.exists()
    assert [p for p in (pc.command, pc.board.unit_file()) if p.exists()] == [own]
    assert pc.setup.blocked() == "own" and pc.setup.remove(ctl) == []


def test_a_port_that_somebody_else_holds_is_a_row_and_no_service(pc):
    pc.answers[0] = False
    ctl = Systemd()
    rows = setup(pc, ctl)
    assert rows["whiteboard"].startswith("WARN(port 3939") and not pc.board.unit_file().exists() and "enable" not in ctl.verbs()
    assert pc.command.is_file()  # the next run goes on from here


def test_without_a_user_manager_the_command_is_there_and_no_service(pc):
    rows = setup(pc, Systemd(manager=False))
    assert rows["whiteboard"].startswith("SKIP(no systemd user manager") and pc.command.is_file() and not pc.board.unit_file().exists()


def test_a_plan_writes_and_starts_nothing(pc):
    ctl = Systemd()
    pc.setup.board.program().joinpath("server.js").unlink()  # nothing is installed yet
    rows = setup(pc, ctl, dry_run=True)
    assert rows["whiteboard"] == "WOULD-ENABLE" and rows["excalidraw-canvas"] == "WOULD-CREATE"
    assert ctl.changes() == [] and not pc.command.exists() and not pc.board.unit_file().exists()
    assert setup(pc, ctl)["whiteboard"] == "SKIP(its program is not installed)"


def test_a_service_whose_launcher_is_gone_is_not_started(pc, monkeypatch):
    """The path stands there bare: a condition takes no quotes, and a percent sign is written twice."""
    from lib import platform as plat
    monkeypatch.setattr(plat, "claude_dir", lambda: pc.home / "50% $HOME")
    setup(pc, Systemd())
    unit = pc.board.unit_file().read_text(encoding="utf-8")
    assert f"\nConditionPathExists={pc.home / '50%% $HOME' / 'installer' / 'excalidraw_run.py'}\n" in unit[:unit.index("[Service]")]


def test_windows_gets_a_login_item_that_starts_the_board_once(pc, monkeypatch):
    from lib import platform as plat
    import excalidraw_service as autostart
    import winpath
    pc.system = "windows"
    monkeypatch.delenv("AGENTIC_MERCY_SANDBOX")
    started = []
    monkeypatch.setattr(plat, "spawn_detached", lambda cmd, **_k: started.append(cmd))
    reg = FakeRegistry()
    assert setup(pc, Runs(), registry=reg)["whiteboard"] == "ENABLED"
    value = reg.values[(winpath.RUN_KEY, autostart.RUN_NAME)][0]
    assert value.startswith("conhost.exe --headless ") and value.endswith('" --serve') and len(started) == 1
    batch = pc.command.with_name("excalidraw-canvas.cmd")
    assert batch.read_bytes().endswith(b"%*\r\n") and b"\r" not in pc.command.read_bytes()
    assert setup(pc, Runs(), registry=reg)["whiteboard"] == "PRESENT" and len(started) == 1
    reg.delete(autostart.RUN_NAME, winpath.RUN_KEY)
    assert setup(pc, Runs(), registry=reg)["whiteboard"].startswith("SKIP(you removed") and not reg.values
    pc.switch("off")
    assert setup(pc, Runs(), registry=reg)["whiteboard"].startswith("REMOVED") and not batch.exists()


def test_the_server_is_registered_when_the_board_is_ours_and_gone_when_it_is_switched_off(cc, monkeypatch):
    import excalidraw_run as board
    import excalidraw_setup
    monkeypatch.delenv("AGENTIC_MERCY_WHITEBOARD", raising=False)
    monkeypatch.setattr(excalidraw_setup, "theirs", lambda: "")
    monkeypatch.setattr(board, "installed", lambda: False)
    assert "excalidraw" not in cc.mcp() and "excalidraw" not in cc.servers()  # no program: no server that cannot start
    monkeypatch.setattr(board, "installed", lambda: True)
    assert cc.mcp()["excalidraw"] == "ADDED"
    entry = cc.servers()["excalidraw"]
    assert entry["alwaysLoad"] is False and entry["args"] == [f"{cc.claude.as_posix()}/installer/excalidraw_run.py"]
    assert os.path.isabs(entry["command"]) and "npx" not in str(entry)
    monkeypatch.setenv("AGENTIC_MERCY_WHITEBOARD", "off")
    assert dict(cc.mcps.ensure(dry_run=True))["excalidraw"].startswith("WOULD-REMOVE")
    assert cc.mcp()["excalidraw"].startswith("REMOVED") and "excalidraw" not in cc.servers()
    monkeypatch.delenv("AGENTIC_MERCY_WHITEBOARD")
    assert cc.mcp()["excalidraw"] == "ADDED"
    rows = cc.servers()
    del rows["excalidraw"]
    cc.home.joinpath(".claude.json").write_text(json.dumps({"mcpServers": rows}), encoding="utf-8")
    assert cc.mcp()["excalidraw"] == "SKIP(you removed it)"


def test_the_health_row_says_runs_off_or_broken(pc, monkeypatch):
    import doctor_machine
    row = doctor_machine.whiteboard
    setup(pc, Systemd())
    ctl = Systemd("enabled", "active")
    monkeypatch.setattr(pc.board.plat, "run", ctl)
    pc.answers[0] = {"pid": 7}
    assert row()[0] == "PASS"
    pc.codes[OTHER] = 200
    assert row()[0] == "FAIL" and "another website" in row()[1]
    pc.answers[0] = False
    assert row()[0] == "WARN" and "held" in row()[1]
    pc.answers[0] = None
    assert row()[0] == "WARN"
    ctl.state = "failed"
    assert row()[0] == "FAIL" and "journalctl" in row()[1]
    ctl.enabled = "disabled"
    assert row()[0] == "WARN" and "disabled" in row()[1]
    pc.switch("off")
    assert row() == ("WARN", "switched off (AGENTIC_MERCY_WHITEBOARD)")


@pytest.mark.parametrize("said, shown", [(("PASS", "asked"), "PASS"), (("FAIL", "asked"), "WARN"), (None, "WARN")])
def test_the_doctor_asks_the_board_and_under_ci_leaves_it_alone(machine, monkeypatch, said, shown):
    """Never a FAIL, also when the check itself breaks: every updater, that of 6.0 too, takes a release back for one."""
    import doctor
    for name in ("doctor_hook", "doctor_host", "doctor_mods"):
        monkeypatch.setattr(doctor, name, None)  # every other check is a row of its own, whatever it says
    other = lambda: ("PASS", "")  # noqa: E731
    monkeypatch.setattr(doctor, "dc", SimpleNamespace(hook_crashes=other))
    monkeypatch.setattr(doctor, "dm", SimpleNamespace(skill_programs=other, path_row=other, servers=other, whiteboard=lambda: tuple(said)))
    monkeypatch.setattr(doctor, "_hook_links", lambda: ("PASS", ""))
    monkeypatch.setattr(doctor.doctor_oomguard, "rows", lambda _root: [])
    assert [status for name, status, _detail in doctor.run(quick=True) if name == "whiteboard"] == [shown]
    assert "whiteboard" not in [name for name, *_ in doctor.run(ci=True)]


def test_the_skill_leaves_the_folder_alone_that_the_programs_own_installer_fills():
    """`install-skill` of the program writes skills/excalidraw-skill, and the updater of 6.0 keeps no copy of what stands in its way."""
    assert (ROOT / "skills" / "whiteboard" / "SKILL.md").is_file() and not (ROOT / "skills" / "excalidraw-skill").exists()


def test_the_install_pass_sets_the_board_up_before_it_registers_the_servers(box):
    import selfheal
    rows = []
    selfheal.run_pass(box.claude, lambda *row: rows.append(row), ci=True)
    kinds = [kind for kind, _name, _status in rows]
    assert "whiteboard" in kinds and kinds.index("whiteboard") < kinds.index("server")
    assert not (box.bin / "excalidraw-canvas").exists()  # a plan writes nothing
