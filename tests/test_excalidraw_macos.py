"""The whiteboard on a Mac: a LaunchAgent, tried with a stand-in for launchctl on every POSIX system. launchd knows no limit: whatever ends with
an error starts again for ever."""
import os
import plistlib
import subprocess

import pytest
from excalidrawfakes import Launchd, Systemd, pc  # noqa: F401 (a fixture)
from winfakes import Runs

MACOS = pytest.mark.skipif(os.name != "posix", reason="launchd and POSIX accounts")


def setup(pc, run, **kw):
    return dict(pc.setup.ensure(run=run, **kw))


@MACOS
def test_macos_gets_a_login_item_and_what_the_user_disabled_or_removed_stays(pc):
    pc.system = "darwin"
    runs = Runs()
    assert setup(pc, runs)["whiteboard"] == "ENABLED"
    data = plistlib.loads(pc.board.agent_file().read_bytes())
    assert data["ProgramArguments"][-1] == "--serve" and data["RunAtLoad"] and data["KeepAlive"] == {"SuccessfulExit": False}
    assert data["StandardErrorPath"].startswith(str(pc.home))  # what the launcher says before it gives up is nowhere else
    assert any("bootstrap" in c for c in runs.calls)
    assert setup(pc, Runs(rc={"launchctl": 119}))["whiteboard"].startswith("SKIP(the login item is disabled")
    pc.board.agent_file().unlink()
    assert setup(pc, Runs())["whiteboard"].startswith("SKIP(you removed") and not pc.board.agent_file().exists()


@MACOS
@pytest.mark.parametrize("again", [5, 37])
def test_an_agent_that_is_loaded_already_is_no_warning_whatever_launchctl_says_to_a_second_time(pc, again):
    pc.system, launchd = "darwin", Launchd(again=again)
    assert setup(pc, launchd)["whiteboard"] == "ENABLED"
    assert setup(pc, launchd)["whiteboard"] == "PRESENT"
    broken = Runs(rc={"launchctl": 5})  # neither taken nor loaded
    assert setup(pc, broken)["whiteboard"].startswith("WARN(launchd did not take")


@MACOS
def test_a_login_item_of_the_users_own_stays_as_it_is(pc):
    pc.system, own = "darwin", pc.board.agent_file()
    assert setup(pc, Launchd())["whiteboard"] == "ENABLED"
    mine = "\n".join(line for line in own.read_text(encoding="utf-8").splitlines() if "agentic-mercy excalidraw" not in line)
    own.write_text(mine, encoding="utf-8")
    launchd = Launchd()
    assert setup(pc, launchd)["whiteboard"].startswith("KEPT (yours") and own.read_text(encoding="utf-8") == mine and launchd.calls == []


@pytest.mark.skipif(os.name != "posix", reason="runs the command of the login item")
@pytest.mark.parametrize("gone, says", [(None, "--serve"), ("launcher", ""), ("python", "")])
def test_a_login_item_whose_files_are_gone_ends_with_0(pc, monkeypatch, gone, says):
    """An update that went back by itself leaves it behind; launchd would start the missing script for ever."""
    import detect
    files = {"python": pc.home / "my python", "launcher": pc.claude / "installer" / "excalidraw_run.py"}
    files["launcher"].parent.mkdir(exist_ok=True)
    files["launcher"].write_text("", encoding="utf-8")
    files["python"].write_text('#!/bin/sh\necho "$2"\nexit 3\n', encoding="utf-8")
    files["python"].chmod(0o755)
    monkeypatch.setattr(detect, "python", lambda: str(files["python"]))
    pc.system = "darwin"
    setup(pc, Launchd())
    if gone:
        files[gone].unlink()
    done = subprocess.run(plistlib.loads(pc.board.agent_file().read_bytes())["ProgramArguments"], capture_output=True, text=True, timeout=20)
    assert (done.returncode, done.stdout.strip()) == (0 if gone else 3, says)
