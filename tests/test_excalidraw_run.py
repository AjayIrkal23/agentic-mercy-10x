"""The one launcher of the whiteboard: whose service it uses, which lock it removes, what it refuses, and that nothing in a project can
point it elsewhere. No real service and not the real port."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

import pytest
from excalidrawfakes import OTHER, Systemd, pc  # noqa: F401 (a fixture)

POSIX = pytest.mark.skipif(os.name != "posix", reason="the launcher replaces itself with node there")


def test_every_way_in_carries_the_guard_and_a_projects_env_file_points_nothing_elsewhere(pc, monkeypatch):
    for name in ("EXCALIDRAW_SHARE_UPLOAD_URL", "EXCALIDRAW_SHARE_BASE_URL", "LOG_FILE_PATH", "EXCALIDRAW_EXPORT_DIR"):
        monkeypatch.delenv(name, raising=False)
    env = pc.board.env()
    guard = env["NODE_OPTIONS"].removeprefix("--import=file://")
    assert guard.endswith("/installer/local-only.mjs") and " " not in guard
    # a .env never replaces a variable that is set: an empty one means the program's own default
    assert {env[n] for n in ("EXCALIDRAW_SHARE_UPLOAD_URL", "EXCALIDRAW_SHARE_BASE_URL", "LOG_FILE_PATH")} == {""}
    assert env["EXCALIDRAW_EXPORT_DIR"] == os.getcwd() and env["EXPRESS_SERVER_URL"] == "http://127.0.0.1:3939"
    assert (env["HOST"], env["PORT"]) == ("127.0.0.1", "3939") and env["EXCALIDRAW_DATA_DIR"] == str(pc.board.data_dir())


@pytest.mark.parametrize("command, goes", [
    ("", True), ("/usr/bin/other --port 1", True),
    ("/n/node /x/node_modules/mcp-excalidraw-server/dist/server.js", False),
    (r"D:\n\node.exe D:\x\node_modules\mcp-excalidraw-server\dist\server.js", False),
    (None, False),  # the system does not say
])
def test_only_a_lock_that_no_board_holds_goes(pc, monkeypatch, command, goes):
    lock = pc.board.data_dir() / "canvas-state.lock"
    lock.mkdir(parents=True)
    (lock / "owner-a.json").write_text(json.dumps({"pid": 4242, "token": "a"}), encoding="utf-8")
    monkeypatch.setattr(pc.port, "process_command",lambda *_a: command)
    pc.port.clear_stale_lock(pc.board.data_dir())
    assert lock.exists() is not goes


def test_the_lock_of_a_board_that_answers_stays_and_an_old_broken_one_goes(pc, monkeypatch):
    lock = pc.board.data_dir() / "canvas-state.lock"
    lock.mkdir(parents=True)
    owner = lock / "owner-a.json"
    owner.write_text('{"pid": 4242, "token": "a"}', encoding="utf-8")
    monkeypatch.setattr(pc.port, "process_command",lambda *_a: "node server.js")  # started with a relative path
    pc.answers[0] = {"pid": 4242}
    pc.port.clear_stale_lock(pc.board.data_dir())
    assert owner.exists()
    pc.answers[0] = None
    owner.write_text("", encoding="utf-8")  # a board may be writing it right now
    pc.port.clear_stale_lock(pc.board.data_dir())
    assert owner.exists()
    os.utime(owner, (1, 1))  # from before the power cut
    pc.port.clear_stale_lock(pc.board.data_dir())
    assert not lock.exists()


@POSIX
def test_the_board_runs_on_the_node_the_install_pass_noted(pc, monkeypatch, tmp_path):
    """A service has a short PATH: a Node of the user that the installer found is not on it."""
    (tmp_path / "node").write_text("", encoding="utf-8")
    note = pc.claude / "state" / "mercy-run.paths"
    note.write_text(f"node {tmp_path}\n", encoding="utf-8")
    ran = []
    monkeypatch.setattr(pc.board.os, "execve", lambda path, args, _env: ran.append(args))
    pc.board.node(["x.js"], {})
    note.unlink()  # nothing noted: as the other npm programs are started
    pc.board.node(["x.js"], {})
    assert ran == [[str(tmp_path / "node"), "x.js"], ["/pkg/node", "x.js"]]


@POSIX
def test_serve_clears_the_old_lock_and_starts_the_server_in_the_folder_of_the_program(pc, monkeypatch):
    lock = pc.board.data_dir() / "canvas-state.lock"
    lock.mkdir(parents=True)
    (lock / "owner-a.json").write_text('{"pid": 4242, "token": "a"}', encoding="utf-8")
    monkeypatch.setattr(pc.port, "process_command",lambda *_a: "/usr/bin/other")
    ran = []
    monkeypatch.setattr(pc.board, "node", lambda args, env: ran.append((args, os.getcwd(), lock.exists())) or 0)
    assert pc.board.main(["--serve"]) == 0
    program = pc.board.program()
    assert ran == [([str(program / "server.js")], str(program), False)]


def test_wait_wants_the_board_of_its_own_service_not_another_one(pc, monkeypatch):
    pc.answers[0] = {"pid": os.getpid()}
    assert pc.board.wait(os.getpid(), seconds=1) == 0
    pc.answers[0] = {"pid": 7}
    assert pc.board.wait(os.getpid(), seconds=0.4) == 1
    monkeypatch.setenv("MAINPID", "8")
    monkeypatch.setattr(pc.board, "wait", lambda pid: pid)
    assert pc.board.main(["--wait"]) == 8


@POSIX
@pytest.mark.parametrize("enabled, command, calls, no_autostart", [
    ("enabled", ["add", "x.json"], ["is-enabled", "start"], True),
    ("enabled", [], ["is-enabled", "start"], True),  # the MCP server
    ("enabled", ["status"], ["is-enabled"], True),
    ("disabled", ["add", "x.json"], ["is-enabled"], True),  # nothing starts what somebody switched off
    ("", ["add", "x.json"], ["is-enabled"], False),  # no user manager: the program starts its own board
])
def test_the_service_starts_the_board_where_there_is_one(pc, monkeypatch, enabled, command, calls, no_autostart):
    pc.unit()
    ran = []
    monkeypatch.setattr(pc.board, "node", lambda args, env: ran.append((args, env)) or 0)
    ctl = Systemd(enabled=enabled)
    assert pc.board.client(command, run=ctl) == 0
    assert ctl.verbs() == calls
    args, env = ran[0]
    assert args[0].endswith("bin.js") and args[1:] == command and ("EXCALIDRAW_NO_AUTOSTART" in env) is no_autostart
    assert "local-only.mjs" in env["NODE_OPTIONS"]


@POSIX
def test_a_board_that_already_answers_is_not_started_again_and_a_masked_service_is_off(pc, monkeypatch):
    monkeypatch.setattr(pc.board, "node", lambda *_a: 0)
    pc.unit()
    pc.answers[0] = {"pid": 7}
    ctl = Systemd(enabled="enabled")
    pc.board.client(["describe"], run=ctl)
    assert ctl.verbs() == ["is-enabled"]
    pc.board.unit_file().unlink()
    pc.board.unit_file().symlink_to("/dev/null")  # `systemctl --user mask`
    assert pc.board.service(Systemd(enabled="masked")) == "off"


@POSIX
def test_stop_goes_through_the_service_and_waits_for_its_end(pc, monkeypatch, capsys):
    pc.unit()
    monkeypatch.setattr(pc.board, "node", lambda *_a: pytest.fail("the program's own stop would race the service"))
    ctl = Systemd(enabled="enabled", state="active")
    assert pc.board.client(["stop"], run=ctl) == 0
    assert ctl.verbs() == ["is-enabled", "is-active", "stop"] and json.loads(capsys.readouterr().out)["stopped"] is True


@POSIX
def test_stop_without_a_service_returns_when_the_process_is_gone(pc, monkeypatch):
    board_process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5)"])
    threading.Thread(target=board_process.wait, daemon=True).start()
    pc.answers[0] = {"pid": board_process.pid}
    monkeypatch.setattr(pc.board.subprocess, "run", lambda *_a, **_k: subprocess.CompletedProcess([], 0))  # the program's stop
    assert pc.board.client(["stop"], run=Systemd()) == 0 and board_process.poll() is not None


@pytest.mark.parametrize("command", [["describe"], ["status"], ["stop"], []])
def test_the_board_of_another_user_of_this_computer_is_never_used_read_or_ended(pc, monkeypatch, capsys, command):
    pc.answers[0] = False
    monkeypatch.setattr(pc.board, "node", lambda *_a: pytest.fail("it would draw on their board"))
    monkeypatch.setattr(pc.board, "stop", lambda *_a: pytest.fail("it would end the process that their board names"))
    monkeypatch.setattr(pc.board.port_of, "listener_is_mine", lambda *_a: False)
    assert pc.board.client(command, run=Systemd()) == 1 and "another user" in capsys.readouterr().err


@POSIX
def test_a_board_of_ours_that_hangs_can_still_be_stopped(pc, monkeypatch):
    pc.answers[0] = False
    monkeypatch.setattr(pc.board.port_of, "listener_is_mine", lambda *_a: True)
    monkeypatch.setattr(pc.board, "stop", lambda *_a: 0)
    assert pc.board.client(["stop"], run=Systemd()) == 0 and pc.board.client(["describe"], run=Systemd()) == 1


@POSIX
def test_a_board_that_answers_every_website_is_refused_and_can_be_ended(pc, monkeypatch, capsys):
    """Somebody started the program without the guard, through npx for example."""
    pc.answers[0], pc.codes[OTHER] = {"pid": 7}, 200
    ran = []
    monkeypatch.setattr(pc.board, "node", lambda args, _env: ran.append(args) or 0)
    assert pc.board.client(["describe"], run=Systemd()) == 1 and not ran
    assert "every website can read and change it" in capsys.readouterr().err
    monkeypatch.setattr(pc.board, "stop", lambda *_a: 0)
    assert pc.board.client(["stop"], run=Systemd()) == 0
    pc.codes[OTHER] = 403
    assert pc.board.client(["describe"], run=Systemd()) == 0 and len(ran) == 1


@POSIX
def test_pictures_go_into_a_temp_folder_that_nobody_else_reads(pc, monkeypatch, tmp_path):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    first = pc.board.env()["TMPDIR"]
    assert first == pc.board.env()["TMPDIR"] and os.path.dirname(first) == str(tmp_path) and os.stat(first).st_mode & 0o777 == 0o700
    os.chmod(first, 0o755)  # as somebody else would leave it who made it before us
    other = pc.board.env()["TMPDIR"]
    assert other != first and os.stat(other).st_mode & 0o777 == 0o700
    os.rmdir(first)
    os.symlink(tmp_path, first)
    assert pc.board.env()["TMPDIR"] != first


@pytest.mark.parametrize("system, code", [("linux", 1), ("darwin", 0)])
@pytest.mark.parametrize("held_by", ["another program", "a board of ours", "the lock of another board", "nothing, but no program"])
def test_what_a_new_try_cannot_change_ends_the_service_and_on_macos_with_0(pc, monkeypatch, capsys, system, code, held_by):
    """launchd starts it again for ever after every other end; systemd gives up after five."""
    pc.system = system
    pc.answers[0] = {"another program": False, "a board of ours": {"pid": 7}}.get(held_by)
    if held_by == "the lock of another board":
        lock = pc.board.data_dir() / "canvas-state.lock"
        lock.mkdir(parents=True)
        (lock / "owner-a.json").write_text('{"pid": 4242, "token": "a"}', encoding="utf-8")
        monkeypatch.setattr(pc.port, "process_command", lambda *_a: "node /x/node_modules/mcp-excalidraw-server/dist/server.js")
    if held_by == "nothing, but no program":
        pc.board.program().joinpath("server.js").unlink()
    monkeypatch.setattr(pc.board, "node", lambda *_a: pytest.fail("the server would end with an error, again and again"))
    assert pc.board.main(["--serve"]) == code
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_a_board_that_is_switched_off_is_not_served(pc, monkeypatch, capsys):
    """Its service stays until the next pass of the installer, and starts with the computer until then."""
    monkeypatch.setattr(pc.board, "node", lambda *_a: pytest.fail("it is switched off"))
    pc.switch("off")
    assert pc.board.main(["--serve"]) == 0 and "switched off" in capsys.readouterr().err


def test_waiting_for_a_service_that_has_ended_ends_at_once(pc):
    done = subprocess.Popen([sys.executable, "-c", ""])
    done.wait()
    began = time.monotonic()
    assert pc.board.wait(done.pid, seconds=20) == 0 and time.monotonic() - began < 5
