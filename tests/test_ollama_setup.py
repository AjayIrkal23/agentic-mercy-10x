"""The ollama server: one that answers is used, one that somebody switched off stays off, and a rehearsal starts none."""
import os

import pytest
from winfakes import Runs


@pytest.fixture
def server(machine, monkeypatch):
    """Our ollama program is installed and no server answers until something starts one. ``start(runs)`` says whether one
    answers at the end, ``spawned`` holds the programs started without a service."""
    import ollama_setup
    import places
    program = machine.tools / "ollama" / "1.0.0" / "bin" / "ollama"
    program.parent.mkdir(parents=True)
    program.write_text("x", encoding="utf-8")
    machine.real_probe = ollama_setup.probe
    spawned, up = [], []
    monkeypatch.setattr(places, "os_name", lambda: "linux")
    monkeypatch.setattr(places, "which", lambda name: str(program) if name == "ollama" else f"/usr/bin/{name}")
    monkeypatch.setattr(ollama_setup.plat, "spawn_detached", lambda cmd: spawned.append(cmd) or up.append(1))
    monkeypatch.setattr(ollama_setup, "probe", lambda *_a: set() if up else None)
    machine.unit = machine.home / ".config" / "systemd" / "user" / "ollama.service"
    machine.spawned, machine.up = spawned, up
    machine.start = lambda runs: ollama_setup.ensure_server(runs, wait_s=1, sleep=lambda _s: None)
    return machine


def test_a_new_machine_gets_a_service_of_the_user(server):
    runs = Runs(effect=lambda argv: server.up.append(1) if "--now" in argv else None)
    assert server.start(runs) and "agentic-mercy" in server.unit.read_text(encoding="utf-8") and server.spawned == []


def test_without_a_user_manager_the_program_is_started_directly(server):
    assert server.start(Runs(rc={"systemctl": 1})) and len(server.spawned) == 1 and not server.unit.exists()


@pytest.mark.parametrize("unit, enabled", [("[Unit]\nDescription=ollama (agentic-mercy)\n", "disabled"), ("[Unit]\nDescription=mine\n", "enabled")])
def test_a_service_somebody_switched_off_or_wrote_stays_as_it_is(server, unit, enabled):
    """The daily run used to start the program beside a service the user had switched off."""
    server.unit.parent.mkdir(parents=True)
    server.unit.write_text(unit, encoding="utf-8")
    runs = Runs(out={"systemctl": lambda argv, _kw: enabled if "is-enabled" in argv else ""})
    assert not server.start(runs) and server.spawned == []
    assert not [c for c in runs.calls if {"enable", "restart", "start"} & set(c)]
    assert "mine" not in unit or server.unit.read_text(encoding="utf-8") == unit


def test_a_new_version_reaches_a_server_that_runs(server):
    """The service named version 5's copy for ever: nobody looked at it while its server answered, and the old libraries were
    deleted under it."""
    server.up.append(1)
    server.unit.parent.mkdir(parents=True)
    server.unit.write_text('[Unit]\nDescription=ollama (user-space, agentic-mercy)\n[Service]\nExecStart=/old/ollama serve\n', encoding="utf-8")
    runs = Runs(out={"systemctl": lambda argv, _kw: "enabled" if "is-enabled" in argv else ""})
    assert server.start(runs) and ["systemctl", "--user", "restart", "ollama"] in runs.calls and server.spawned == []
    assert str(server.tools) in server.unit.read_text(encoding="utf-8")
    again = Runs()
    assert server.start(again) and again.calls == []


def test_a_server_of_somebody_else_that_answers_is_left_alone(server):
    server.up.append(1)
    runs = Runs()
    assert server.start(runs) and runs.calls == [] and not server.unit.exists()


@pytest.mark.parametrize("rc, spawns", [(0, 0), (37, 0), (119, 0), (5, 1)])
def test_launchd_starts_it_on_a_mac_unless_the_user_disabled_it(server, monkeypatch, rc, spawns):
    if os.name != "posix":
        pytest.skip("POSIX accounts")
    import macos
    import places
    monkeypatch.setattr(places, "os_name", lambda: "darwin")
    monkeypatch.setattr(macos, "_sandbox", lambda _home: False)
    server.start(Runs(rc={"launchctl": rc}))
    assert len(server.spawned) == spawns


def test_another_computers_server_gets_the_models_and_nothing_starts_here(server, monkeypatch):
    import json

    import ollama_setup
    import safe_fetch
    asked = []

    def answer(url, _timeout, data=None):
        asked.append((url, json.loads(data or b"null")))
        return b'{"models": [{"name": "all-minilm:latest"}]}' if data is None else b'{"status": "success"}'
    monkeypatch.setenv("OLLAMA_HOST", "10.0.0.5")
    monkeypatch.setattr(ollama_setup, "probe", server.real_probe)
    monkeypatch.setattr(safe_fetch, "fetch", answer)
    assert dict(ollama_setup.setup(["all-minilm", "coder:3b"])) == {"all-minilm": "PRESENT", "coder:3b": "INSTALLED"}
    assert asked == [("http://10.0.0.5:11434/api/tags", None), ("http://10.0.0.5:11434/api/pull", {"model": "coder:3b", "stream": False})]
    monkeypatch.setattr(safe_fetch, "fetch", lambda *_a: b"<html>a login page</html>")
    assert list(ollama_setup.setup(["all-minilm"]))[0][1].startswith("WARN") and server.spawned == []
