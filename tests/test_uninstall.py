"""uninstall.py: everything of ours goes, on a machine of version 5 too, and the user's files come out as they were."""
import json
import os
from pathlib import Path

import pytest
from winfakes import Runs

pytestmark = pytest.mark.skipif(os.name != "posix", reason="links, modes, shell files and systemd")


def read(path):
    return path.read_text(encoding="utf-8")


def test_ours_goes_and_what_the_user_had_or_changed_stays(machine, monkeypatch):
    import mcps
    import package
    import places
    import plugins
    import receipt
    import settings_merge
    import shellpath
    import uninstall
    monkeypatch.setattr(uninstall, "_ROOT", machine.claude)
    monkeypatch.setattr(plugins, "listed", lambda: {})
    asked = []
    monkeypatch.setattr(mcps, "_claude", lambda *a, stdin="": asked.append(a) or 0)
    mine, theirs = {"command": "ours"}, {"command": "changed"}
    mcps.config_file().write_text(json.dumps({"mcpServers": {"a": mine, "b": theirs, "own": theirs}}), encoding="utf-8")
    receipt.add("mcp", "a", hash=mcps._hash(mine))
    receipt.add("mcp", "b", hash=mcps._hash(mine))
    # a program of ours over one of theirs
    (machine.bin / "rg").write_text("their rg", encoding="utf-8")
    program = machine.tools / "ripgrep" / "15" / "rg"
    program.parent.mkdir(parents=True)
    program.write_text("ours", encoding="utf-8")
    receipt.add("tool", "ripgrep", paths=[str(places.point("rg", program))])
    (machine.bin / "claude").write_text("Claude Code", encoding="utf-8")
    receipt.add("tool", "claude", paths=[str(machine.bin / "claude")])
    shellpath.ensure(home=machine.home, shell="/bin/bash")
    receipt.add("line", str(machine.home / ".npmrc"), line="min-release-age=7")
    (machine.home / ".npmrc").write_text("registry=x\nmin-release-age=7\n", encoding="utf-8")
    # package files: one untouched, one edited, and one of theirs that ours replaced
    files = {"CLAUDE.md": "ours", "hooks/dispatch.py": "ours", "rules/a.md": "ours"}
    for name, text in files.items():
        (machine.claude / name).parent.mkdir(parents=True, exist_ok=True)
        (machine.claude / name).write_text(text, encoding="utf-8")
    receipt.add("files", "package", sha256={n: package._sha(machine.claude / n) for n in files})
    (machine.claude / "rules/a.md").write_text("edited", encoding="utf-8")
    kept = machine.claude / "backups" / "replaced-1"
    kept.mkdir(parents=True)
    (kept / "CLAUDE.md").write_text("their words", encoding="utf-8")
    receipt.add("backup", "replaced-1", path=str(kept))
    (machine.claude / "projects").mkdir()
    ours = {"hooks": {"Stop": [{"hooks": [{"command": "x", "args": [settings_merge.DISPATCH]}]}]}, "permissions": {"allow": ["Read(ours)"]}}
    (machine.claude / "state" / "settings.rendered.json").write_text(json.dumps(ours), encoding="utf-8")
    ours["permissions"]["allow"].append("Read(theirs)")
    (machine.claude / "settings.json").write_text(json.dumps({**ours, "theme": "dark"}), encoding="utf-8")
    monkeypatch.setattr(uninstall.render, "base_file", lambda _p: machine.claude / "state" / "settings.rendered.json")

    before = sorted(str(p) for p in machine.home.rglob("*"))
    assert uninstall.main([]) == 0
    assert sorted(str(p) for p in machine.home.rglob("*")) == sorted({*before, str(machine.claude / "state" / "install.lock")}) and not asked

    assert uninstall.main(["--apply"]) == 0
    assert asked == [("remove", "--scope", "user", "a")]
    assert read(machine.bin / "rg") == "their rg" and read(machine.bin / "claude") == "Claude Code" and not machine.tools.exists()
    assert not (machine.home / ".profile").exists() and read(machine.home / ".npmrc") == "registry=x\n"
    assert read(machine.claude / "CLAUDE.md") == "their words" and read(machine.claude / "rules/a.md") == "edited"
    assert not (machine.claude / "hooks").exists() and (machine.claude / "projects").is_dir()
    assert json.loads(read(machine.claude / "settings.json")) == {"permissions": {"allow": ["Read(theirs)"]}, "theme": "dark"}


@pytest.mark.parametrize("writes", [True, False])
def test_no_file_goes_while_the_settings_still_start_the_hooks(machine, monkeypatch, writes):
    """Without the hook files, Claude Code would block every prompt of every session. The first copy can hold our hooks too, when an
    older version of ours was there before."""
    import package
    import receipt
    import settings_file
    import settings_merge
    import uninstall
    hook, live = machine.claude / "hooks/dispatch.py", machine.claude / "settings.json"
    hook.parent.mkdir()
    hook.write_text("ours", encoding="utf-8")
    receipt.add("files", "package", sha256={"hooks/dispatch.py": package._sha(hook)})
    ours = {"hooks": {"Stop": [{"hooks": [{"command": "x", "args": [settings_merge.DISPATCH]}]}]}}
    for f in (live, machine.claude / settings_file.FIRST_COPY, machine.claude / "state/settings.rendered.json"):
        f.write_text(json.dumps(ours), encoding="utf-8")
    monkeypatch.setattr(uninstall.render, "base_file", lambda _p: machine.claude / "state/settings.rendered.json")
    if not writes:
        monkeypatch.setattr(uninstall.plat, "atomic_write", lambda *_a: False)
    done = [go() for _what, go in [*uninstall.settings(machine.claude), *uninstall.files(machine.claude)]]
    assert done == [writes, writes] and hook.exists() is not writes and settings_merge.is_ours(json.loads(read(live))) is not writes


def test_what_version_5_left_in_place_goes_too(machine, monkeypatch):
    """Its PATH line and its services are the same today, so nothing changes on an update; only the list of what is ours is new."""
    import oomguard_setup
    import receipt
    import shellpath
    import uninstall
    monkeypatch.setattr(uninstall.plat, "run", Runs())
    rc = machine.home / ".profile"
    rc.write_text(shellpath.with_block("mine\n", shellpath.line(machine.home, machine.claude)), encoding="utf-8")
    assert dict(shellpath.ensure(home=machine.home, shell="/bin/bash")) == {".profile": "PRESENT"}
    # a rehearsal writes the files and starts nothing; twice, and without the list in between, as on a machine of version 5
    guard = {"home": machine.home, "root": machine.root, "which": lambda name: name}
    monkeypatch.setattr(oomguard_setup.plat, "systemd_user_bus", lambda: Path("/no/bus"))
    oomguard_setup.ensure(**guard)
    for name in receipt.of("unit"):
        receipt.drop("unit", name)
    assert "unit claude-memwatch.service: PRESENT" in oomguard_setup.ensure(**guard)
    for _what, go in [*uninstall.services(), *uninstall.lines()]:
        assert go()
    assert read(rc) == "mine\n" and not list((machine.home / ".config" / "systemd").rglob("*.service"))
    assert uninstall.lines() == []  # a block that is gone already is no failure


@pytest.mark.parametrize("leads_to", ["../share/uv/tools/ruff/bin/ruff", "{home}/.cargo/bin/ruff", None])
def test_a_command_that_ours_replaced_comes_back(machine, leads_to):
    """`uv tool install`, cargo and others put links into ~/.local/bin."""
    import places
    import receipt
    import uninstall
    command, program = machine.bin / "ruff", machine.tools / "ruff" / "1" / "ruff"
    program.parent.mkdir(parents=True)
    program.write_text("ours", encoding="utf-8")
    if leads_to:
        command.symlink_to(leads_to.format(home=machine.home))
        theirs = machine.home / os.path.normpath(machine.bin / os.readlink(command))
        theirs.parent.mkdir(parents=True)
        theirs.write_text("theirs", encoding="utf-8")
    else:
        command.write_text("theirs", encoding="utf-8")
    receipt.add("tool", "ruff", paths=[str(places.point("ruff", program))])
    assert read(command) == "ours" and places.point("ruff", program) == command
    for _what, go in uninstall.programs():
        assert go()
    assert read(command) == "theirs" and not machine.tools.exists()
    if leads_to:
        assert os.readlink(command) == leads_to.format(home=machine.home)
        # and one whose program is gone meanwhile is no command that leads nowhere
        program.parent.mkdir(parents=True)
        program.write_text("ours", encoding="utf-8")
        places.point("ruff", program)
        theirs.unlink()
        assert all(go() for _what, go in uninstall.programs()) and not command.is_symlink()


def test_a_users_file_keeps_its_link_its_rights_and_its_bytes(machine):
    """Files from a dotfiles repository are links, and an old .bashrc can hold a byte that is not UTF-8."""
    import receipt
    import shellpath
    import uninstall
    real, rc = machine.home / "dotfiles", machine.home / ".bashrc"
    real.mkdir()
    (real / "bashrc").write_bytes(b"# caf\xe9\n")
    (real / "bashrc").chmod(0o600)
    rc.symlink_to(real / "bashrc")
    shellpath.ensure(home=machine.home, shell="/bin/bash")
    assert rc.is_symlink() and (real / "bashrc").read_bytes().startswith(b"# caf\xe9\n") and shellpath.BEGIN.encode() in rc.read_bytes()
    assert (real / "bashrc").stat().st_mode & 0o777 == 0o600
    # a file that only holds our line is ours and goes with us
    (machine.home / ".npmrc").write_text("min-release-age=7\n", encoding="utf-8")
    receipt.add("line", str(machine.home / ".npmrc"), line="min-release-age=7")
    for _what, go in uninstall.lines():
        assert go()
    assert rc.read_bytes() == b"# caf\xe9\n" and not (machine.home / ".npmrc").exists()
    assert not [p for p in real.iterdir() if p.name != "bashrc"]
