"""The rest of the machine: shell files, package settings, services and the Windows environment."""
import json
import os
import plistlib
import subprocess
import sys

import pytest
from winfakes import ENV, FakeRegistry, Runs


def read(path):
    return path.read_text(encoding="utf-8")


shell_files = pytest.mark.skipif(os.name != "posix", reason="Windows keeps the PATH in the registry")


@shell_files
def test_the_path_block_is_written_once_and_replaces_an_older_one(machine):
    import shellpath
    rc = machine.home / ".bashrc"
    rc.write_text(f'alias x=y\n\n{shellpath.BEGIN}\nexport PATH="$HOME/.claude/bin:$PATH"\n{shellpath.END}\nlast line', encoding="utf-8")
    shellpath.ensure(home=machine.home, shell="/bin/bash")
    first = read(rc)
    assert first.count(shellpath.BEGIN) == 1 and 'bin:$HOME/.local/bin:$PATH"' in first
    assert first.startswith("alias x=y") and first.endswith("last line")
    shellpath.ensure(home=machine.home, shell="/bin/bash")
    assert read(rc) == first
    shellpath.remove(rc, created=False)
    assert read(rc) == "alias x=y\nlast line"


@shell_files
@pytest.mark.parametrize("have, written", [([".bashrc"], [".bashrc", ".profile"]), ([".bashrc", ".bash_login"], [".bash_login", ".bashrc"]),
                                           ([".bashrc", ".profile"], [".bashrc", ".profile"])])
def test_a_login_finds_the_programs_too(machine, have, written):
    """bash over ssh reads only a login file; without one the health check called a finished install incomplete, for ever."""
    import shellpath
    for name in have:
        (machine.home / name).write_text("# mine\n", encoding="utf-8")
    shellpath.ensure(home=machine.home, shell="/bin/bash")
    assert sorted(f.name for f in machine.home.iterdir() if f.is_file() and shellpath.BEGIN in read(f)) == written


@shell_files
def test_a_new_mac_gets_a_login_file_and_loses_it_again(machine):
    import shellpath
    shellpath.ensure(home=machine.home, shell="/bin/zsh")
    f = machine.home / ".zprofile"
    assert shellpath.BEGIN in read(f) and shellpath.remove(f, created=True) and not f.exists()


def test_an_install_leaves_the_settings_of_npm_and_uv_alone_and_takes_our_old_lines_out(box):
    """An age limit for the whole account made `npm update` go back a version and rewrite the lockfile, and `uv sync --locked` fail."""
    import receipt
    import selfheal
    npm, uv, own = box.home / ".npmrc", box.home / ".config/uv/uv.toml", box.home / "own.toml"
    uv.parent.mkdir(parents=True)
    npm.write_text("registry=x\nmin-release-age=7\n; mine\n", encoding="utf-8")
    uv.write_text('exclude-newer = "7 days"\n', encoding="utf-8")
    own.write_text('exclude-newer = "30 days"\n', encoding="utf-8")  # the user's own value in place of ours
    for f, line in ((npm, "min-release-age=7"), (uv, 'exclude-newer = "7 days"'), (own, 'exclude-newer = "7 days"')):
        receipt.add("line", str(f), line=line)
    selfheal.run_pass(box.claude, lambda *_row: None, ci=True)
    assert "min-release-age=7" in read(npm) and uv.exists()  # a plan changes nothing
    import outside
    assert [name for name, _said in outside.old_lines()] == [".npmrc", "uv.toml"]
    assert read(npm) == "registry=x\n; mine\n" and not uv.exists() and read(own) == 'exclude-newer = "30 days"\n'
    assert outside.old_lines() == [] and not receipt.of("line")
    npm.write_text("min-release-age=7\n", encoding="utf-8")  # now it is the user's
    assert outside.old_lines() == [] and read(npm) == "min-release-age=7\n"


def test_graphifys_stamp_is_gone_before_a_program_is_updated(box, monkeypatch):
    """A new graphify overwrites a skill folder with an older stamp of its own, on the first command after the upgrade."""
    import deps
    import selfheal
    stamp, seen = box.claude / "skills" / "graphify" / ".graphify_version", []
    stamp.parent.mkdir(parents=True)
    stamp.write_text("0.9.70", encoding="utf-8")
    monkeypatch.setattr(deps, "ensure", lambda **_kw: seen.append((stamp.exists(), os.environ.get("GRAPHIFY_NO_AUTO_REFRESH"))) or [])
    selfheal.run_pass(box.claude, lambda *_row: None, ci=True)
    assert seen == [(False, "1")]


def test_old_copies_wait_for_open_sessions(machine, monkeypatch):
    import deps
    import outside
    import receipt
    m, old = deps.load_manifest(), machine.home / ".local" / "share" / "claude-graphify-venv"
    old.mkdir(parents=True)
    monkeypatch.setattr(outside, "_uv_tools", lambda: None)
    monkeypatch.setattr(outside, "_running", lambda needle: True)
    assert outside.leftovers(m) == [] and old.is_dir()  # not a machine of version 5
    receipt.add("came-from", "v5")
    assert dict(outside.leftovers(m)) == {old.name: "WAITING(still in use)"} and old.is_dir()
    monkeypatch.setattr(outside, "_running", lambda needle: False)
    assert dict(outside.leftovers(m)) == {old.name: "REMOVED"} and not old.exists()
    old.mkdir()
    assert outside.leftovers(m) == []  # done once; what comes later is the user's


def test_two_programs_that_note_something_at_once_lose_nothing(machine):
    """A hook of an open session notes its service while the installer runs. What is lost here, the uninstaller would leave behind."""
    import receipt
    code = f"import sys; sys.path.insert(0, {str(machine.root / 'installer')!r}); import receipt\nfor i in range(40): receipt.add('line', sys.argv[1] + str(i))"
    runs = [subprocess.Popen([sys.executable, "-c", code, name]) for name in "ab"]
    assert [r.wait() for r in runs] == [0, 0] and len(receipt.of("line")) == 80


def test_a_machine_of_version_5_is_known_even_when_the_receipt_has_begun(box):
    """Copying the package's files writes the first rows, before anybody asks. Without the answer nothing of version 5 would be cleared."""
    import receipt
    import selfheal
    receipt.add("backup", "replaced-1", path="x")
    box.v5()
    selfheal._came_from(box.claude)
    assert receipt.from_v5()


def test_a_machine_of_version_6_does_not_come_from_version_5(box):
    import receipt
    import selfheal
    box.install()
    selfheal._came_from(box.claude)
    assert not receipt.from_v5()


def test_workflows_that_version_5_generated_go_and_the_users_own_stays(machine, monkeypatch):
    """git ignored them, so the update leaves them there, and Claude Code would go on offering them."""
    import deps
    import outside
    import receipt
    monkeypatch.setattr(outside, "_uv_tools", lambda: None)
    folder = machine.claude / "workflows"
    folder.mkdir()
    for name, text in {"invoke.js": "// GENERATED from invoke.js.tpl by scripts/build_workflows.py (tier pro).", "research.js": "// my own", "index.json": "[]"}.items():
        (folder / name).write_text(text, encoding="utf-8")
    receipt.add("came-from", "v5")
    outside.leftovers(deps.load_manifest())
    assert [f.name for f in folder.iterdir()] == ["research.js"]


@pytest.mark.skipif(os.name != "posix", reason="links")
@pytest.mark.parametrize("version, stays", [("1.0.26", False), ("1.1.0", True)])
def test_a_command_of_version_5_goes_with_its_package(machine, monkeypatch, version, stays):
    """The package mmx-cli brings the command mmx, which was left as a link that leads nowhere."""
    import deps
    import outside
    import receipt
    package, program, link = machine.home / "npm/lib/mmx-cli", machine.home / "npm/bin/mmx", machine.bin / "mmx"
    for f, text in ((package / "package.json", json.dumps({"version": version, "bin": {"mmx": "dist/mmx.mjs"}})), (program, "x")):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    link.symlink_to(program)
    monkeypatch.setattr(outside, "_uv_tools", lambda: None)
    monkeypatch.setattr(outside.places, "which", lambda name: name)
    monkeypatch.setattr(outside.deps, "ensure_one", lambda _d: "PRESENT")
    monkeypatch.setattr(outside.plat, "run", Runs(out={"npm": str(package.parent)}, effect=lambda argv: program.unlink() if "uninstall" in argv else None))
    receipt.add("came-from", "v5")
    outside.leftovers(deps.load_manifest())
    assert link.is_symlink() is stays


def test_rules_and_skills_that_version_5_left_go_without_its_history_too(machine, monkeypatch):
    """After a ZIP or a shallow clone git knows nothing of version 5, and Claude Code would go on loading its rules."""
    import deps
    import outside
    import package
    import receipt
    files = {"rules/old.md": "old", "rules/edited.md": "old", "skills/gone/SKILL.md": "old"}
    for name, text in {**files, "skills/gone/made/by-itself.txt": "x"}.items():
        (machine.claude / name).parent.mkdir(parents=True, exist_ok=True)
        (machine.claude / name).write_text(text, encoding="utf-8")
    listed = machine.home / "files.json"
    listed.write_text(json.dumps({"files": {n: "0123 " + package._blob(machine.claude / n)[:12] for n in files}}), encoding="utf-8")
    monkeypatch.setattr(outside, "FILES_V5", listed)
    monkeypatch.setattr(outside, "_uv_tools", lambda: None)
    (machine.claude / "rules/edited.md").write_text("mine", encoding="utf-8")
    m = deps.load_manifest()
    assert outside.leftovers(m) == [] and (machine.claude / "rules/old.md").exists()  # not a machine of version 5
    receipt.add("came-from", "v5")
    outside.leftovers(m)
    assert [f.name for f in (machine.claude / "rules").iterdir()] == ["edited.md"] and not (machine.claude / "skills/gone").exists()
    assert (machine.claude / "backups/version-5/gone/made/by-itself.txt").is_file()


@pytest.mark.parametrize("through_git", [True, False])
def test_a_file_of_version_5_that_this_version_ships_again_stays(machine, monkeypatch, through_git):
    """The list is written once, and skills come back: six did on the day it was made."""
    import deps
    import outside
    import package
    import receipt
    name = "skills/back/SKILL.md"
    (machine.claude / name).parent.mkdir(parents=True)
    (machine.claude / name).write_text("the same text", encoding="utf-8")
    listed = machine.home / "files.json"
    listed.write_text(json.dumps({"files": {name: package._blob(machine.claude / name)[:12]}}), encoding="utf-8")
    monkeypatch.setattr(outside, "FILES_V5", listed)
    monkeypatch.setattr(outside, "_uv_tools", lambda: None)
    monkeypatch.setattr(package, "is_repo", lambda root: through_git)
    monkeypatch.setattr(package, "_blobs", lambda root: {name: "x"})
    receipt.add("came-from", "v5")
    if not through_git:
        receipt.add("files", "package", sha256={name: "x"})
    outside.leftovers(deps.load_manifest())
    assert (machine.claude / name).is_file()


def test_the_launch_agent_is_valid_and_a_rehearsal_starts_nothing(machine):
    if os.name != "posix":
        pytest.skip("POSIX accounts")
    import macos
    runs = Runs()
    assert macos.start_ollama(machine.tools / "ollama", runs, machine.home) is False and runs.calls == []
    data = plistlib.loads(macos.agent_file(machine.home).read_bytes())
    assert data["ProgramArguments"] == [str(machine.tools / "ollama"), "serve"] and data["KeepAlive"] is True


def test_homebrew_is_used_but_never_installed(machine, monkeypatch):
    import macos
    import places
    m, runs = {"os_tools": [{"bin": "tmux", "brew": "tmux", "why": "restore"}, {"bin": "x", "why": "linux only"}]}, Runs()
    monkeypatch.setattr(places, "which", lambda n: None)
    assert "with Homebrew: brew install tmux" in dict(macos.brew_tools(m, dry_run=False, run=runs))["tmux"] and not runs.calls
    monkeypatch.setattr(places, "which", lambda n: "/b/brew" if n == "brew" else None)
    assert macos.brew_tools(m, dry_run=False, run=runs) == [("tmux", "INSTALLED")]


def test_an_install_on_a_mac_never_waits_for_a_compiler(machine, monkeypatch):
    """For an Intel Mac Homebrew has no ready tmux: it built one for half an hour, twice in a row, without a word."""
    import macos
    import places
    monkeypatch.setattr(places, "which", lambda n: "/b/brew" if n == "brew" else None)
    said, waits = [], []

    def run(argv, timeout, **_):
        assert said and "--force-bottle" in argv
        waits.append(timeout)
        return subprocess.CompletedProcess(argv, 1, "", "no bottle available")

    m = {"os_tools": [{"bin": "tmux", "brew": "tmux", "why": "session restore"}]}
    [(name, status)] = macos.brew_tools(m, dry_run=False, run=run, say=said.append)
    assert name == "tmux" and status.startswith("WARN") and "session restore is off" in status and waits[0] <= 600


def test_the_windows_path_is_ours_once_and_gone_after_uninstall(machine, monkeypatch):
    import windows
    theirs = r"D:\their\tools"
    reg = FakeRegistry({(ENV, "Path"): (theirs, 2)})
    monkeypatch.setattr(windows.winutil, "which", lambda n: r"D:\git\cmd\git.exe")
    environ = {"USERPROFILE": str(machine.home), "PATH": ""}
    windows.environment(reg, environ)
    windows.environment(reg, environ)
    value = reg.values[(ENV, "Path")][0]
    assert value.count(str(windows.places.bin_dir())) == 1 and theirs in value
    reg.values[(ENV, "CLAUDE_CODE_GIT_BASH_PATH")] = (r"D:\git\bin\bash.exe", 1)
    windows.remove_environment(reg, environ)
    assert str(windows.places.tools_dir()) not in reg.values[(ENV, "Path")][0] and theirs in reg.values[(ENV, "Path")][0]
    assert (ENV, "CLAUDE_CODE_GIT_BASH_PATH") in reg.values  # the user's own Git


def test_a_second_installer_changes_nothing(machine):
    import lock
    path = machine.claude / "state" / "install.lock"
    code = f"import sys; sys.path.insert(0, {str(machine.root / 'installer')!r}); import lock, pathlib\n" \
           f"with lock.hold(pathlib.Path({str(path)!r})) as mine: print(mine)"
    with lock.hold(path) as mine:
        assert mine
        env = {k: v for k, v in os.environ.items() if k != lock.HELD}
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env).stdout
        assert out.strip() == "False"
    with lock.hold(path) as again:
        assert again


def test_known_holes_become_one_sentence(machine):
    import osv

    def pkg(name, score):
        return {"package": {"name": name, "version": "1.0"}, "groups": [{"max_severity": score}]}
    report = {"results": [{"packages": [pkg("a", "9.8"), pkg("b", "5.0"), pkg("c", "7.5"), pkg("d", "")]}]}
    assert osv.line(report) == "2 dependencies here have known high or critical holes, first a 1.0, c 1.0 (osv-scanner)."
    assert osv.line({"results": [{"packages": [pkg("b", "6.9")]}]}) == "" and osv.line({}) == ""
