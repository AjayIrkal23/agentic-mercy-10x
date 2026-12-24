"""deps.py: which copy of a program stays, which one is replaced, and that nothing unverified is ever installed."""
import io
import os
import subprocess
import tarfile
from pathlib import Path

import pytest
from winfakes import Runs, sha

DEP = {"id": "tool", "source": "lock", "min": "1.5.0"}


def tar(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def script(version: str) -> bytes:
    return f"#!/bin/sh\necho tool {version}\n".encode()


@pytest.fixture
def world(machine, monkeypatch):
    """One locked tool at 2.0.0, a download that serves it, and the real program runner."""
    import deps
    import places
    if os.name == "nt":
        pytest.skip("shell scripts stand in for programs")
    monkeypatch.setenv("PATH", os.pathsep.join([str(machine.bin), "/usr/bin", "/bin"]))
    machine.blob = tar({"tool-2.0.0/bin/tool": script("2.0.0"), "tool-2.0.0/README": b"x"})
    machine.key = places.platform_key()
    machine.lock = {"tool": {"version": "2.0.0", "url": "https://example.invalid/{version}/{file}", "sha256": {machine.key: sha(machine.blob)},
                             "files": {machine.key: "tool-{version}.tar.gz"}}, "node": {"version": "24.0.0"}}
    monkeypatch.setattr(deps, "load_lock", lambda: machine.lock)
    machine.urls = []

    def download(url, dest, *, timeout, sha256, require_hash):
        machine.urls.append(url)
        assert require_hash
        Path(dest).write_bytes(machine.blob)
        if sha(machine.blob) != sha256:
            Path(dest).unlink()
            raise OSError("checksum mismatch")
    machine.ensure = lambda dep=DEP, **kw: deps.ensure_one(dep, download=download, **kw)
    machine.says = lambda: subprocess.run(["tool"], capture_output=True, text=True).stdout.strip()
    return machine


def test_a_missing_program_is_installed_once(world):
    assert world.ensure() == "INSTALLED 2.0.0"
    assert world.says() == "tool 2.0.0"
    assert world.ensure() == "PRESENT 2.0.0"
    assert world.urls == ["https://example.invalid/2.0.0/tool-2.0.0.tar.gz"]


def test_a_raised_version_reaches_a_machine_that_has_the_old_one(world):
    """The fault of version 5: a program that was there counted as done, so no raised version ever arrived."""
    import places
    old = places.tools_dir() / "tool" / "1.9.0"
    old.mkdir(parents=True)
    (old / "tool").write_bytes(script("1.9.0"))
    (old / "tool").chmod(0o755)
    places.point("tool", old / "tool")
    assert world.says() == "tool 1.9.0"
    assert world.ensure() == "UPDATED 1.9.0 -> 2.0.0"
    assert world.says() == "tool 2.0.0"
    assert (old / "tool").is_file()  # a running session keeps its program, and the way back is there


def test_a_release_that_goes_back_to_an_older_version_brings_ours_down(world):
    world.ensure()
    world.blob = tar({"tool": script("1.8.0")})
    world.lock["tool"].update(version="1.8.0", sha256={world.key: sha(world.blob)})
    assert world.ensure() == "UPDATED 2.0.0 -> 1.8.0"
    assert world.says() == "tool 1.8.0"


@pytest.mark.parametrize("have, status", [("1.7.0", "KEPT (yours: 1.7.0)"), ("3.1.0", "PRESENT 3.1.0"), ("1.2.0", "UPDATED 1.2.0 -> 2.0.0")])
def test_the_users_own_copy_stays_when_it_is_new_enough(world, tmp_path, monkeypatch, have, status):
    own = tmp_path / "own bin"
    own.mkdir()
    (own / "tool").write_bytes(script(have))
    (own / "tool").chmod(0o755)
    monkeypatch.setenv("PATH", os.pathsep.join([str(own), str(world.bin), "/usr/bin", "/bin"]))
    assert world.ensure() == status
    assert (own / "tool").read_bytes() == script(have)  # never overwritten, also when ours goes first now


def test_a_program_file_in_our_command_folder_is_moved_aside_not_lost(world):
    (world.bin / "tool").write_bytes(script("1.9.0"))  # as an installer script of version 5 left it
    (world.bin / "tool").chmod(0o755)
    assert world.ensure() == "UPDATED 1.9.0 -> 2.0.0"
    assert (world.tools / "replaced" / "tool").read_bytes() == script("1.9.0")


@pytest.mark.parametrize("damage", [b"", b"\x7fELF cut short", b"#!/none/bin/python\n", b"#!/bin/sh\necho \"ModuleNotFoundError: No module named 'x'\" >&2\nexit 1\n"])
def test_a_damaged_copy_of_ours_is_loaded_again(world, damage):
    """The version stands in the name of the folder, so a copy that was cut short, or lost a part to a clean-up tool, counted as fine for ever."""
    import places
    world.ensure()
    copy = places.tools_dir() / "tool" / "2.0.0" / "tool"
    copy.write_bytes(damage)
    assert world.ensure(dry_run=True) == "WOULD-INSTALL 2.0.0, the old copy could not start"
    assert world.ensure() == "INSTALLED 2.0.0, the old copy could not start"
    assert world.says() == "tool 2.0.0" and world.ensure() == "PRESENT 2.0.0"


@pytest.mark.parametrize("answer", [b"exit 3\n", b"echo 'Cannot allocate memory' >&2\nexit 1\n", b"kill -9 $$\n"])
def test_a_copy_that_fails_for_another_reason_is_left_alone(world, answer):
    """A new copy deletes this folder first, and open sessions run from it."""
    import places
    world.ensure()
    copy = places.tools_dir() / "tool" / "2.0.0" / "tool"
    copy.write_bytes(b"#!/bin/sh\n" + answer)
    assert world.ensure() == "PRESENT 2.0.0" and len(world.urls) == 1


def test_a_program_that_this_system_cannot_start_does_not_count_as_installed(world):
    """ast-grep's build for musl went out as INSTALLED to every Ubuntu, which has no loader for it."""
    world.blob = tar({"tool": b"#!/lib/ld-musl-x86_64.so.none\n"})
    world.lock["tool"]["sha256"] = {world.key: sha(world.blob)}
    assert world.ensure().startswith("WARN(installed, but it does not start: ")
    assert world.ensure(dry_run=True).startswith("WOULD-INSTALL")  # the health check says so too


@pytest.mark.parametrize("theirs, status, runs", [("1.6.0", "KEPT (yours: 1.6.0)", "1.6.0"), ("9.0", "PRESENT 9.0", "9.0"), ("1.4.9", "PRESENT 2.0.0", "2.0.0")])
def test_ours_steps_back_for_a_good_one_that_the_user_installs_later(world, tmp_path, monkeypatch, theirs, status, runs):
    """~/.local/bin comes first on the PATH, so their own ffmpeg with more in it was installed and never started."""
    (world.bin / "tool").write_bytes(script("1.0.0"))
    (world.bin / "tool").chmod(0o755)
    world.ensure()  # sets that one aside
    own = tmp_path / "own"
    own.mkdir()
    (own / "tool").write_bytes(script(theirs))
    (own / "tool").chmod(0o755)
    monkeypatch.setenv("PATH", os.pathsep.join([str(world.bin), str(own), "/usr/bin", "/bin"]))
    assert world.ensure(dry_run=True) == status and world.says() == "tool 2.0.0"
    assert world.ensure() == status and world.says() == f"tool {runs}" and world.ensure() == status


def test_our_own_folder_on_the_path_is_not_the_users_copy(world, monkeypatch):
    """bin/mercy-run puts the package's folder on the PATH: an installer started behind it took our program for theirs and removed the command."""
    world.ensure()
    monkeypatch.setenv("PATH", os.pathsep.join([str((world.bin / "tool").resolve().parent), str(world.bin), "/usr/bin", "/bin"]))
    assert world.ensure() == "PRESENT 2.0.0" and (world.bin / "tool").exists()


@pytest.mark.parametrize("shell", ["bash", "zsh"])
def test_a_program_that_only_a_terminal_sees_is_not_replaced(world, monkeypatch, shell):
    """A daily run that an editor or a service started has a short PATH. Ours in front would give all their projects another version."""
    import deps
    program = next((p for p in (Path("/bin", shell), Path("/usr/bin", shell)) if p.exists()), None)
    if program is None:
        pytest.skip(f"no {shell} here")
    own = world.home / "go" / "bin" / "tool"
    own.parent.mkdir(parents=True)
    own.write_bytes(script("1.7.0"))
    own.chmod(0o755)
    (world.home / (".zshrc" if shell == "zsh" else ".profile")).write_text('echo "hello from the shell"\nexport PATH="$PATH:$HOME/go/bin"\n', encoding="utf-8")
    monkeypatch.setenv("SHELL", str(program))
    monkeypatch.setattr(deps, "load_manifest", lambda: {"dependencies": [DEP]})
    assert [said for _id, said in deps.ensure()] == ["KEPT (yours: 1.7.0)"] and not (world.bin / "tool").exists()


def test_a_wrong_hash_installs_nothing(world):
    world.lock["tool"]["sha256"][world.key] = "0" * 64
    assert world.ensure().startswith("WARN(OSError: checksum mismatch")
    assert not (world.bin / "tool").exists()
    assert not list(world.tools.rglob(".complete"))


def test_an_interrupted_install_is_done_again(world):
    half = world.tools / "tool" / "2.0.0"
    half.mkdir(parents=True)
    (half / "tool").write_bytes(b"half")
    assert world.ensure() == "INSTALLED 2.0.0"
    assert world.says() == "tool 2.0.0"


def test_a_plan_changes_nothing(world):
    assert world.ensure(dry_run=True) == "WOULD-INSTALL 2.0.0"
    assert not world.tools.exists() and not list(world.bin.iterdir()) and not world.urls


def test_a_system_without_a_build_says_what_is_missing(world):
    del world.lock["tool"]["files"][world.key]
    world.lock["tool"]["missing"] = {world.key: "there is no build"}
    assert world.ensure() == "MISSING(there is no build)"
    assert world.ensure({**DEP, "not_for": {world.key: "retired there"}}) == "SKIP(retired there)"
    assert world.ensure({**DEP, "only_if": "no-such-language"}) == "SKIP(no no-such-language here)"


def test_python_tools_are_installed_from_hashes_only(machine):
    """uv checks hashes with `pip sync --require-hashes`; `tool install --constraints` accepts a wrong one."""
    import deps
    dep = next(d for d in deps.load_manifest()["dependencies"] if d["id"] == "ruff")

    def effect(argv):
        if argv[:2] == ["uv", "venv"]:
            Path(argv[-1], "bin").mkdir(parents=True)
            Path(argv[-1], "bin", "ruff").touch(mode=0o755)
    if os.name == "nt":
        pytest.skip("links")
    runs = Runs(effect=effect)
    assert deps.ensure_one(dep, run=runs) == f"INSTALLED {dep['version']}"
    sync = next(c for c in runs.calls if c[:3] == ["uv", "pip", "sync"])
    assert "--require-hashes" in sync and sync[-1].endswith("ruff.txt")
    assert Path(sync[sync.index("--python") + 1]).is_relative_to(machine.tools / "py" / "ruff")
    assert deps.ensure_one(dep, run=Runs()).startswith("PRESENT")  # not installed again on every run


@pytest.mark.parametrize("line", ["#!{python}\n", "#!/bin/sh\n'''exec' '{python}' \"$0\" \"$@\"\n' '''\n"])  # uv's two forms
def test_a_python_tool_that_cannot_start_any_more_is_installed_again(machine, line):
    """It names its Python by the full path: gone after the home folder was moved, or when somebody deleted uv's Python."""
    import deps
    if os.name == "nt":
        pytest.skip("links")
    dep = next(d for d in deps.load_manifest()["dependencies"] if d["id"] == "ruff")
    base = machine.home / "uv python"
    base.mkdir()

    def effect(argv):
        if argv[:2] == ["uv", "venv"]:
            folder = Path(argv[-1])
            (folder / "bin").mkdir(parents=True)
            (folder / "bin/python").write_text("", encoding="utf-8")
            (folder / "bin/ruff").write_text(line.format(python=folder / "bin/python"), encoding="utf-8")
            (folder / "bin/ruff").chmod(0o755)
            (folder / "pyvenv.cfg").write_text(f"home = {base}\nuv = 0.13\n", encoding="utf-8")
    deps.ensure_one(dep, run=Runs(effect=effect))
    assert deps.ensure_one(dep, run=Runs()).startswith("PRESENT")
    command = (machine.bin / "ruff").resolve()
    command.write_text(line.format(python="/home/before the move/bin/python"), encoding="utf-8")
    assert deps.ensure_one(dep, run=Runs(effect=effect)).endswith("the old copy could not start") and "before the move" not in command.read_text(encoding="utf-8")
    base.rmdir()
    assert deps.state(dep, deps.find(dep, Runs())) == "old"


def test_a_failed_python_install_is_a_row_and_is_not_marked_complete(machine):
    import deps
    dep = next(d for d in deps.load_manifest()["dependencies"] if d["id"] == "ruff")
    said = deps.ensure_one(dep, run=Runs(rc={"uv": 2}))
    assert said.startswith("WARN(OSError: uv venv rc=2")
    assert not list(machine.tools.rglob(".complete"))


def test_npm_tools_keep_a_command_the_user_has(world, tmp_path, monkeypatch):
    import deps
    dep = {"id": "npm-tools", "source": "npm", "commands": {"tsc": "typescript/bin/tsc", "pyright": "pyright/index.js"}}
    own = tmp_path / "own"
    own.mkdir()
    (own / "tsc").write_text("#!/bin/sh\necho 7\n", encoding="utf-8")
    (own / "tsc").chmod(0o755)
    monkeypatch.setenv("PATH", os.pathsep.join([str(world.bin), str(own), "/usr/bin", "/bin"]))

    def effect(argv):
        if "ci" in argv:
            assert "--ignore-scripts" in argv
            for entry in dep["commands"].values():
                f = deps.npm_folder() / "node_modules" / entry
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("", encoding="utf-8")
    assert deps.ensure_one(dep, run=Runs(effect=effect)).startswith("INSTALLED")
    assert (world.bin / "pyright").is_symlink() and not (world.bin / "tsc").exists()
    assert deps.ensure_one(dep, run=Runs()) == "PRESENT"


def test_prune_keeps_what_is_in_use_and_the_way_back(machine):
    import places
    parent = machine.tools / "tool"
    for i, v in enumerate(["1", "2", "3", "4"]):
        (parent / v).mkdir(parents=True)
        os.utime(parent / v, (i, i))
    assert sorted(places.prune(parent, keep={"1"})) == ["2"]
    assert sorted(d.name for d in parent.iterdir()) == ["1", "3", "4"]


def test_a_silent_download_server_is_asked_again_but_a_wrong_file_is_not(world, monkeypatch):
    import deps
    import sources
    monkeypatch.setattr(sources.time, "sleep", lambda _s: None)
    tries = []

    def flaky(url, dest, **_kw):
        tries.append(url)
        if len(tries) < 3:
            raise TimeoutError("timed out")
        Path(dest).write_bytes(world.blob)
    assert deps.ensure_one(DEP, download=flaky) == "INSTALLED 2.0.0" and len(tries) == 3

    def wrong(url, dest, **_kw):
        tries.append(url)
        raise OSError("checksum mismatch")
    world.lock["tool"]["version"] = "2.1.0"
    tries.clear()
    assert "checksum mismatch" in deps.ensure_one(DEP, download=wrong) and len(tries) == 1
