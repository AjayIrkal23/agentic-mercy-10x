"""bin/mercy-run and the installer's part of it: the skills get a Node and an FFmpeg that are new enough, for one command, and the user's own stay
theirs everywhere else."""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from test_deps import tar
from winfakes import sha

pytestmark = pytest.mark.skipif(os.name != "posix", reason="shell scripts stand in for Node and FFmpeg")
ROOT = Path(__file__).resolve().parents[1]
NODE, FFMPEG = "24.24.0", "9.1"
_FLOOR = re.search(r"(?m)^MIN_FFMPEG = \((\d+), (\d+)\)", (ROOT / "skills" / "ffmpeg-skill" / "scripts" / "_contract.py").read_text(encoding="utf-8"))
MAJOR, MINOR = int(_FLOOR[1]), int(_FLOOR[2])
TAKEN, REFUSED = f"{MAJOR}.{MINOR}", f"{MAJOR}.{MINOR - 1}" if MINOR else f"{MAJOR - 1}.9"


def node(version: str) -> bytes:
    return f"#!/bin/sh\necho v{version}\n".encode()


def ffmpeg(version: str) -> bytes:
    return f"#!/bin/sh\necho ffmpeg version {version} Copyright\n".encode()


@pytest.fixture
def world(machine, monkeypatch):
    """The real manifest cut to Node and FFmpeg, locked downloads for both, and a PATH that holds only what a test puts there."""
    import deps
    import node_js
    import places
    import sources
    own, base = machine.home / "system bin", machine.home / "base"
    own.mkdir()
    base.mkdir()
    for name in ("sh", "cat", "dirname"):
        (base / name).symlink_to(shutil.which(name, path="/usr/bin:/bin"))
    monkeypatch.setenv("PATH", os.pathsep.join([str(machine.bin), str(own), str(base)]))
    npm = "node/lib/node_modules/npm/bin/"
    blobs = {"node.tar.gz": tar({"node/bin/node": node(NODE), "node/bin/npx": b"#!/bin/sh\nexec node\n", npm + "npm-cli.js": b"npm", npm + "npx-cli.js": b"npx"}),
             "ffmpeg.tar.gz": tar({"build/bin/ffmpeg": ffmpeg(FFMPEG), "build/bin/ffprobe": ffmpeg(FFMPEG)})}
    key = places.platform_key()
    machine.lock = {tool: {"version": version, "url": "https://example.invalid/{file}", "files": {key: f"{tool}.tar.gz"},
                           "sha256": {key: sha(blobs[f"{tool}.tar.gz"])}} for tool, version in (("node", NODE), ("ffmpeg", FFMPEG))}
    monkeypatch.setattr(deps, "load_lock", lambda: machine.lock)
    manifest = deps.load_manifest()
    manifest["dependencies"] = [d for d in manifest["dependencies"] if d["id"] in ("node", "ffmpeg")]
    monkeypatch.setattr(deps, "load_manifest", lambda: json.loads(json.dumps(manifest)))
    monkeypatch.setattr(node_js, "KEPT", [k for k in node_js.KEPT if k.startswith("~")])  # not what this computer has
    monkeypatch.setattr(sources.time, "sleep", lambda _s: None)
    machine.downloads, machine.offline = [], False

    def download(url, dest, **_kw):
        if machine.offline:
            raise OSError("no network")
        machine.downloads.append(url.rpartition("/")[2])
        Path(dest).write_bytes(blobs[url.rpartition("/")[2]])

    def have(name: str, data: bytes, folder: Path = own) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
        (folder / name).chmod(0o755)
        return folder / name
    command = machine.claude / "bin" / "mercy-run"
    command.parent.mkdir()
    shutil.copy2(ROOT / "bin" / "mercy-run", command)  # with its rights: skills start it by path
    machine.install = lambda: dict(deps.ensure(download=download))
    machine.mercy = lambda *args, **kw: subprocess.run([str(command), *args], capture_output=True, text=True, timeout=60, **kw)
    machine.says = lambda *args: subprocess.run(args, capture_output=True, text=True, timeout=60).stdout.strip()
    machine.have, machine.base, machine.manifest = have, base, manifest
    return machine


def test_an_older_node_and_ffmpeg_stay_the_users_and_one_command_gets_ours(world):
    for name, data in (("node", node("18.19.0")), ("ffmpeg", ffmpeg("4.4.2")), ("ffprobe", ffmpeg("4.4.2"))):
        world.have(name, data)
    assert world.install() == {"node": f"INSTALLED {NODE}", "ffmpeg": f"KEPT (yours: 4.4.2; ours {FFMPEG} installed beside it for the skills)"}
    assert not list(world.bin.iterdir())  # neither of ours became a command
    assert world.says("node") == "v18.19.0" and world.says("ffmpeg").split()[2] == "4.4.2"
    assert world.mercy("node").stdout == f"v{NODE}\n" and world.mercy("npx").stdout == f"v{NODE}\n"
    assert [world.mercy(name).stdout.split()[2] for name in ("ffmpeg", "ffprobe")] == [FFMPEG, FFMPEG]
    assert world.install() == {"node": f"PRESENT {NODE}", "ffmpeg": f"KEPT (yours: 4.4.2; ours {FFMPEG} beside it for the skills)"}
    assert len(world.downloads) == 2


@pytest.mark.parametrize("theirs, ours", [(REFUSED, True), (TAKEN, False)])
def test_ours_comes_only_for_an_ffmpeg_that_the_skills_refuse(world, theirs, ours):
    world.have("node", node("22.22.2"))
    world.have("ffmpeg", ffmpeg(theirs))
    world.install()
    assert world.mercy("ffmpeg").stdout.split()[2] == (FFMPEG if ours else theirs)
    assert world.downloads == (["ffmpeg.tar.gz"] if ours else [])


def test_the_skills_never_get_an_ffmpeg_below_what_their_skill_takes(machine):
    import deps
    dep = next(d for d in deps.load_manifest()["dependencies"] if d["id"] == "ffmpeg")
    assert deps.numbers(dep["skill_min"]) >= (MAJOR, MINOR) and deps.numbers(deps.load_lock()["ffmpeg"]["version"]) >= (MAJOR, MINOR)


def test_a_new_enough_node_that_an_older_one_hides_goes_first_for_the_skills(world):
    world.have("node", node("18.19.0"))
    world.have("node", node("22.22.2"), world.home / ".nvm" / "versions" / "node" / "v22.22.2" / "bin")
    world.have("ffmpeg", ffmpeg("8.0"))
    world.install()
    assert world.mercy("node").stdout == "v22.22.2\n" and world.says("node") == "v18.19.0"
    assert world.mercy("ffmpeg").stdout.split()[2] == "8.0" and not world.downloads


def test_without_any_ffmpeg_ours_is_the_command_and_stays_for_the_skills_when_an_old_one_comes(world):
    world.have("node", node("22.22.2"))
    assert world.install()["ffmpeg"] == f"INSTALLED {FFMPEG}" and world.says("ffmpeg").split()[2] == FFMPEG
    assert world.mercy("ffmpeg").stdout.split()[2] == FFMPEG
    world.have("ffmpeg", ffmpeg("4.4.2"))  # apt install ffmpeg
    assert world.install()["ffmpeg"] == f"KEPT (yours: 4.4.2; ours {FFMPEG} beside it for the skills)"
    assert world.says("ffmpeg").split()[2] == "4.4.2" and world.mercy("ffmpeg").stdout.split()[2] == FFMPEG and len(world.downloads) == 1


def test_arguments_input_and_exit_code_pass_through_unchanged(world):
    world.have("node", node("22.22.2"))
    world.have("ffmpeg", ffmpeg(TAKEN))
    world.install()
    done = world.mercy("sh", "-c", 'cat; printf "%s|" "$@"; exit 7', "sh", "a b", "", "*", "$HOME", input="in ")
    assert (done.stdout, done.returncode) == ("in a b||*|$HOME|", 7)
    assert world.mercy("sh", "-c", 'printf %s "$PATH"').stdout == os.environ["PATH"]  # nothing to add, so nothing moves
    note = world.claude / "state" / "mercy-run.paths"
    note.write_text(note.read_text(encoding="utf-8") + "\n", encoding="utf-8")  # an editor's blank line is no folder
    assert world.mercy("sh", "-c", 'printf %s "$PATH"').stdout == os.environ["PATH"]


def test_what_is_missing_is_named_and_ends_with_127(world):
    done = world.mercy("node")
    assert done.returncode == 127 and "mercy-run.paths is missing" in done.stderr and "install.py" in done.stderr
    world.have("node", node("18.19.0"))
    world.have("ffmpeg", ffmpeg("4.4.2"))
    world.install()
    shutil.rmtree(world.tools / "ffmpeg")
    for name in ("ffmpeg", "ffprobe"):  # asked for by name, the user's old one does not take its place
        done = world.mercy(name)
        assert done.returncode == 127 and "no ffmpeg in" in done.stderr and not done.stdout
    assert world.mercy().returncode == 2  # called without a command
    world.install()
    assert world.mercy("no-such-command").returncode == 127 and world.mercy("node").returncode == 0


def test_one_program_of_ours_that_is_missing_stops_only_the_commands_that_ask_for_it(world):
    """A system FFmpeg of 4.4 and a download that failed stopped `npx` and `python3` too, which ran before."""
    world.have("node", node("18.19.0"))
    world.have("ffmpeg", ffmpeg("4.4.2"))
    world.offline = True
    world.install()
    assert world.mercy("node").stderr.startswith("mercy-run: no node in")
    world.offline = False
    world.install()
    shutil.rmtree(world.tools / "ffmpeg")
    done = world.mercy("node")
    assert (done.stdout, done.returncode) == (f"v{NODE}\n", 0) and "no ffmpeg in" in done.stderr and "install.py" in done.stderr
    done = world.mercy("sh", "-c", "exit 3")
    assert done.returncode == 3 and "no ffmpeg in" in done.stderr


def test_an_upgrade_that_takes_away_the_folder_of_the_users_node_stops_nothing(world):
    """nvm, fnm and mise keep one folder a version: after an upgrade the noted one is gone until the next daily pass."""
    theirs = world.have("node", node("22.22.2"), world.home / ".nvm" / "versions" / "node" / "v22.22.2" / "bin").parent
    world.have("ffmpeg", ffmpeg(TAKEN))
    world.install()
    shutil.rmtree(theirs)
    world.have("node", node("24.1.0"))  # the new version, on the PATH
    for command in (("node",), ("sh", "-c", "node")):
        done = world.mercy(*command)
        assert (done.stdout, done.returncode, done.stderr) == ("v24.1.0\n", 0, "")


def test_ours_beside_survives_the_clean_up_and_goes_with_the_uninstaller(world):
    import deps
    import uninstall
    world.have("node", node("18.19.0"))
    world.have("ffmpeg", ffmpeg("4.4.2"))
    world.install()
    later = time.time() + 100
    for version in ("7.0", "8.0", "8.1"):  # folders younger than ours, so that age alone would take ours
        (world.tools / "ffmpeg" / version).mkdir()
        os.utime(world.tools / "ffmpeg" / version, (later, later))
    assert deps.tidy(deps.load_manifest()) and world.mercy("ffmpeg").stdout.split()[2] == FFMPEG
    steps = uninstall.programs()
    assert not [what for what, _go in steps if "stays" in what]
    assert all(go() for _what, go in steps) and not (world.tools / "ffmpeg").exists()


def test_a_download_that_fails_is_named_and_a_raised_version_keeps_the_old_one(world):
    world.have("node", node("22.22.2"))
    world.have("ffmpeg", ffmpeg("4.4.2"))
    world.offline = True
    assert world.install()["ffmpeg"] == "WARN(OSError: no network)"
    done = world.mercy("ffmpeg")
    assert done.returncode == 127 and "no ffmpeg in" in done.stderr
    world.offline = False
    world.install()
    world.offline = True
    world.lock["ffmpeg"]["version"] = "9.2"  # an update of the package, on a train
    assert world.install()["ffmpeg"].startswith("WARN(") and world.mercy("ffmpeg").stdout.split()[2] == FFMPEG


def test_a_system_without_a_build_says_so_and_node_commands_still_run(world):
    import places
    world.lock["ffmpeg"].update(files={}, missing={places.platform_key(): "brew install ffmpeg"})  # a Mac
    world.have("node", node("18.19.0"))
    world.have("ffmpeg", ffmpeg("4.4.2"))
    assert world.install()["ffmpeg"] == f"MISSING(the skills need {TAKEN} or newer, yours: 4.4.2; brew install ffmpeg)"
    assert world.mercy("node").stdout == f"v{NODE}\n" and world.mercy("ffmpeg").stdout.split()[2] == "4.4.2"


def test_the_doctor_says_what_the_skills_get(world):
    import doctor_machine as dm
    world.have("node", node("18.19.0"))
    world.have("ffmpeg", ffmpeg("4.4.2"))
    world.install()
    assert dm.programs(world.manifest) == ("PASS", f"2 checked; yours: ffmpeg 4.4.2; ours {FFMPEG} beside it for the skills")
    status, said = dm.skill_programs()
    assert status == "PASS" and f"ffmpeg/{FFMPEG}" in said and f"node/{NODE}/bin" in said
    shutil.rmtree(world.tools / "ffmpeg")
    assert dm.programs(world.manifest) == ("WARN", f"ffmpeg {FFMPEG} for the skills beside yours (4.4.2): missing")
    assert dm.skill_programs()[0] == "WARN"


def test_the_doctor_has_both_rows_and_neither_can_take_an_update_back(world, monkeypatch):
    """An update is taken back when a row says FAIL that did not before."""
    import doctor
    monkeypatch.setattr(doctor, "_hook_links", lambda: ("PASS", ""))
    monkeypatch.setattr(doctor.dm, "models", lambda _m: ("SKIP", ""))
    monkeypatch.setattr(doctor.doctor_oomguard, "rows", lambda _root: [])
    rows = {name: status for name, status, _detail in doctor.run(quick=True)}
    assert (rows["skill-programs"], rows["design-check"]) == ("WARN", "WARN")


def test_git_bash_on_windows_reads_windows_folders(world):
    disk = world.home / "disk d"
    for name, data, folder in (("node", node(NODE), "for skills"), ("node", node("22.22.2"), "nodejs"), ("ffmpeg", ffmpeg(FFMPEG), "ff")):
        world.have(name, data, disk / folder)
    world.have("cygpath", f"#!/bin/sh\n[ \"$1\" = -u ] && echo \"{disk}/${{2#D:?}}\"\n".encode(), world.base)
    (world.claude / "state" / "mercy-run.paths").write_text("= D:\\for skills\n?node D:\\nodejs\nffmpeg D:\\ff\n", encoding="utf-8")
    done = world.mercy("node")
    assert done.stdout == f"v{NODE}\n" and world.mercy("ffmpeg").stdout.split()[2] == FFMPEG, done.stderr
