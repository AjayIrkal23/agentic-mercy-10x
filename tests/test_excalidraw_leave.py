"""The whiteboard goes again: by its switch, with the package, and before an older version that does not know it. What the user made their own
and the drawings stay."""
import json
import os

import pytest
from excalidrawfakes import Launchd, Systemd, pc  # noqa: F401 (a fixture)
from winfakes import FakeRegistry, Runs

POSIX = pytest.mark.skipif(os.name != "posix", reason="links, modes, systemd and launchd")


def setup(pc, run, **kw):
    return dict(pc.setup.ensure(run=run, **kw))


def test_the_switch_takes_ours_away_keeps_the_drawings_and_can_be_taken_back(pc):
    setup(pc, Systemd())
    drawing = pc.board.data_dir() / "canvas-state-v1.json"
    drawing.parent.mkdir(parents=True)
    drawing.write_text("mine", encoding="utf-8")
    pc.switch("off")
    assert pc.board.switched_off() and pc.setup.blocked() == "off"
    ctl = Systemd("enabled", "active")
    assert setup(pc, ctl)["whiteboard"].startswith("REMOVED")
    assert ["systemctl", "--user", "disable", "--now", "excalidraw-canvas.service"] in ctl.calls
    assert not any(p.exists() for p in (pc.command, pc.menu, pc.board.unit_file())) and drawing.read_text(encoding="utf-8") == "mine"
    again = Systemd()
    assert setup(pc, again)["whiteboard"].startswith("SKIP(switched off") and again.calls == []
    pc.switch("on")
    assert setup(pc, Systemd())["whiteboard"] == "ENABLED"  # not taken for one the user removed


@POSIX
def test_the_switch_takes_the_login_item_of_a_mac_away_too(pc):
    pc.system, launchd = "darwin", Launchd()
    assert setup(pc, launchd)["whiteboard"] == "ENABLED" and launchd.loaded
    pc.switch("off")
    assert setup(pc, launchd)["whiteboard"].startswith("REMOVED")
    assert not launchd.loaded and not pc.board.agent_file().exists() and not pc.command.exists()
    pc.switch("on")
    assert setup(pc, launchd)["whiteboard"] == "ENABLED" and launchd.loaded


def test_a_rehearsal_of_the_switch_leaves_the_login_item_of_the_real_account(pc, monkeypatch):
    """A rehearsal has a home of its own, but there is only one registry."""
    import excalidraw_service as autostart
    import winpath
    pc.system, key = "windows", (winpath.RUN_KEY, autostart.RUN_NAME)
    reg = FakeRegistry({key: ("the board of the real account", "REG_SZ")})
    monkeypatch.setattr(pc.port, "health", lambda *_a: pytest.fail("nor does it ask the real board"))
    pc.switch("off")
    monkeypatch.setattr(pc.board, "sandboxed", lambda: True)
    for f in pc.setup.command_files():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("agentic-mercy excalidraw", encoding="utf-8")
    assert setup(pc, Runs(), registry=reg)["whiteboard"].startswith("REMOVED") and key in reg.values


@POSIX
def test_the_uninstaller_takes_service_command_and_menu_and_names_the_drawings(pc, monkeypatch):
    import uninstall
    setup(pc, Systemd())
    pc.board.data_dir().mkdir(parents=True)
    ctl = Systemd("enabled", "active")
    monkeypatch.setattr(uninstall.plat, "run", ctl)
    steps = uninstall.services()
    assert f"stays: your drawings in {pc.board.data_dir()}" in [what for what, _go in steps]
    assert all(go() for _what, go in steps)
    assert not any(p.exists() for p in (pc.command, pc.menu, pc.board.unit_file())) and pc.board.data_dir().is_dir()
    assert "disable" in ctl.verbs()


@POSIX
@pytest.mark.parametrize("system", ["linux", "darwin"])
def test_a_service_the_user_made_their_own_outlives_the_switch_and_the_package(pc, monkeypatch, system):
    """They took our line out, as its text tells them to do."""
    import uninstall
    pc.system, manager = system, Systemd() if system == "linux" else Launchd()
    setup(pc, manager)
    own = pc.board.unit_file() if system == "linux" else pc.board.agent_file()
    own.write_text("\n".join(line for line in own.read_text(encoding="utf-8").splitlines() if "agentic-mercy excalidraw" not in line), encoding="utf-8")
    mine, manager = own.read_text(encoding="utf-8"), Systemd("enabled", "active") if system == "linux" else Launchd(loaded=True)
    pc.answers[0] = {"pid": 4242}
    monkeypatch.setattr(pc.port, "process_command", lambda *_a: f"node {pc.tools}/x/mcp-excalidraw-server/dist/server.js")
    monkeypatch.setattr(pc.setup.os, "kill", lambda *_a: pytest.fail("their service runs that board"))
    monkeypatch.setattr(uninstall.plat, "run", manager)
    steps = uninstall.services()
    assert [what for what, _go in steps if str(own) in what] == [f"stays: the whiteboard's service {own}, you made it yours"]
    assert all(go() for _what, go in steps) and all(go() for _what, go in pc.setup.remove(manager))
    assert own.read_text(encoding="utf-8") == mine and not {"disable", "bootout", "stop"} & {c if system == "darwin" else c[2] for c in manager.calls}


@pytest.mark.parametrize("ours", [True, False])
def test_removing_stops_a_running_board_only_when_it_is_the_packages(pc, monkeypatch, ours):
    setup(pc, Systemd(manager=False))  # no service: the program started the board itself
    pc.answers[0] = {"pid": 4242}
    where = pc.tools if ours else pc.home / "apps"
    monkeypatch.setattr(pc.port, "process_command", lambda *_a: f"node {where}/x/mcp-excalidraw-server/dist/server.js")
    killed = []
    monkeypatch.setattr(pc.setup.os, "kill", lambda pid, _sig: killed.append(pid))
    assert all(go() for _what, go in pc.setup.remove(Runs()))
    assert killed == ([4242] if ours else [])


@pytest.mark.parametrize("knows_the_board", [True, False])
def test_the_way_back_to_a_version_from_before_the_board_takes_it_away_first(pc, monkeypatch, knows_the_board):
    import mcps
    import receipt
    import self_update
    ctl = Systemd()
    setup(pc, ctl)
    entry = {"type": "stdio", "command": "python3", "args": ["installer/excalidraw_run.py"]}
    mcps.config_file().write_text(json.dumps({"mcpServers": {"excalidraw": entry}}), encoding="utf-8")
    receipt.add("mcp", "excalidraw", hash=mcps._hash(entry))
    steps = []
    monkeypatch.setattr(mcps, "_claude", lambda *a: steps.append(a) or 0)
    monkeypatch.setattr(self_update.plat, "run", ctl)
    monkeypatch.setattr(self_update.package, "edits", lambda _root: [])
    monkeypatch.setattr(self_update.package, "head", lambda _root: "new")
    monkeypatch.setattr(self_update.package, "git", lambda _root, *a: Runs(rc={"git": 0 if knows_the_board else 128})(["git", *a]))
    monkeypatch.setattr(self_update.landing, "land", lambda _root, commit, _old: steps.append(commit) or "")
    monkeypatch.setattr(self_update, "_install", lambda _root: steps.append("installer"))
    assert self_update._go_back(pc.claude, "old") is True
    files = [p.exists() for p in (pc.command, pc.menu, pc.board.unit_file())]
    if knows_the_board:
        assert steps == ["old", "installer"] and all(files) and "disable" not in ctl.verbs()
    else:
        assert steps == [("remove", "--scope", "user", "excalidraw"), "old", "installer"] and not any(files) and "disable" in ctl.verbs()
        assert receipt.get("mcp", "excalidraw") is None and setup(pc, Systemd())["whiteboard"] == "ENABLED"  # and forward again
