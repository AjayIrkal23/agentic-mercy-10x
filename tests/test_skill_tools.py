"""Scripts of skills that need a newer Node or FFmpeg than the machine has, run for real against stand-ins: an "old"
ffmpeg, ffprobe, node and npx on the PATH, and new ones that only mercy-run puts in front. What mercy-run takes from a folder of the
user that holds other programs too (the rest of it: `test_mercy_run.py`). And the brand token sync."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import test_mercy_run as mr
from test_mercy_run import world  # noqa: F401 (a fixture)

SKILLS = Path(__file__).resolve().parents[1] / "skills"
NODE = shutil.which("node")
posix = pytest.mark.skipif(os.name == "nt", reason="stand-ins are shell scripts")

FFPROBE = """case "$*" in
*stream=width,height*) echo 1280,720 ;;
*stream_side_data=rotation*) echo -90 ;;
*nb_read_packets*) echo 90 ;;
*format=duration*) echo 3.0 ;;
esac"""
FFMPEG = """case "$*" in
*print_format=json*) printf '{\\n"input_i": "-20", "input_tp": "-9", "input_lra": "1", "input_thresh": "-30", "target_offset": "0"\\n}\\n' >&2 ;;
*ebur128*) echo '    I:         -16.0 LUFS' >&2 ;;
*-filters*|*-buildconf*) ;;
*-version*) echo 'ffmpeg version 9.1' ;;
*) for last in "$@"; do :; done; case "$last" in -*) ;; *) : > "$last" ;; esac ;;  # the last word is the output
esac"""


def _programs(folder: Path, **bodies: str) -> Path:
    folder.mkdir(parents=True)
    for name, body in bodies.items():
        (folder / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        (folder / name).chmod(0o755)
    return folder


@pytest.fixture
def pc(tmp_path):
    """(env, home): a machine whose own tools are too old; mercy-run(True) installs the package's in front of them."""
    home = tmp_path / "home with space"
    old = _programs(tmp_path / "old", node='[ "$1" = -p ] && echo 18 || echo v18.0.0', npx="echo OLD-npx",
                    ffmpeg="echo 'ffmpeg version 4.4'", ffprobe="echo \"No match for section 'stream_side_data'\" >&2; exit 1")
    new = _programs(tmp_path / "new", node='[ "$1" = -p ] && echo 24 || echo v24.1.0', ffmpeg=FFMPEG, ffprobe=FFPROBE,
                    npx='echo "NEW-npx $*" >&2; cat "$HF_PIN"')
    env = {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "ELEVENLABS_API_KEY", "HF_VERSION")}
    env.update(HOME=str(home), PATH=f"{old}{os.pathsep}{env['PATH']}", HF_PIN=str(SKILLS / "ghost-editor/scripts/HF_VERSION"))
    home.mkdir()

    def mercy_run():
        _programs(home / ".claude" / "bin", **{"mercy-run": f'PATH="{new}:$PATH" exec "$@"'})

    return env, mercy_run


def _run(env: dict, *cmd) -> subprocess.CompletedProcess:
    return subprocess.run([str(c) for c in cmd], env=env, cwd=env["HOME"], capture_output=True, text=True, timeout=60,
                          encoding="utf-8")


@posix
def test_prep_turns_a_rotated_phone_recording_upright_with_the_packages_ffmpeg(pc, tmp_path):
    env, mercy_run = pc
    mercy_run()
    cp = _run(env, "bash", SKILLS / "ghost-editor/scripts/prep.sh", tmp_path / "phone.mov", tmp_path / "reel one")
    assert cp.returncode == 0, cp.stderr
    assert "source 720x1280 (rotation 90)" in cp.stdout and (tmp_path / "reel one/assets/talk.mp4").is_file()


@posix
def test_the_raw_cut_prep_reads_the_recording_with_the_packages_ffmpeg(pc, tmp_path):
    env, mercy_run = pc
    mercy_run()
    (tmp_path / "phone.mov").write_bytes(b"x")
    cp = _run(env, "bash", SKILLS / "ghost-editor/scripts/rawcut_prep.sh", tmp_path / "phone.mov", tmp_path / "reel")
    assert cp.returncode == 0, cp.stderr
    assert "source 720x1280 (rotation -90)" in cp.stdout and (tmp_path / "reel/build/proxy.mp4").is_file()


@posix
def test_both_ways_to_start_hyperframes_take_the_packages_node_when_there_is_one(pc):
    env, mercy_run = pc
    scripts = SKILLS / "ghost-editor" / "scripts"
    by_python = ("import subprocess, sys; sys.path.insert(0, sys.argv[1]); from hf_version import hf; "
                 "raise SystemExit(subprocess.run(hf('--version')).returncode)")
    commands = [("bash", scripts / "hf.sh", "--version"), (sys.executable, "-B", "-c", by_python, scripts)]
    for cmd in commands:
        assert "OLD-npx" in _run(env, *cmd).stdout  # nothing of the package installed: the machine's own
    mercy_run()
    for cmd in commands:
        cp = _run(env, *cmd)
        assert cp.returncode == 0 and "NEW-npx -y hyperframes@" in cp.stderr, cp.stdout + cp.stderr
    command = Path(env["HOME"]) / ".claude" / "bin" / "mercy-run"
    command.write_text('#!/bin/sh\necho "mercy-run: its note is missing" >&2; exit 127\n', encoding="utf-8")
    for cmd in commands:
        cp = _run(env, *cmd)
        assert cp.returncode == 0 and "OLD-npx" in cp.stdout, cp.stdout + cp.stderr  # both go on with the machine's own


@posix
def test_the_doctor_reports_the_node_the_commands_will_really_use(pc, tmp_path):
    env, mercy_run = pc
    # a copy, because the doctor writes into its own folder; without a .env, or it would test a real key over the network
    skill = shutil.copytree(SKILLS / "ghost-editor", tmp_path / "ghost", ignore=shutil.ignore_patterns(".env", ".venv*"))
    assert "MISS  node >= 22" in _run(env, "bash", skill / "scripts/doctor.sh").stdout
    mercy_run()
    out = _run(env, "bash", skill / "scripts/doctor.sh").stdout
    assert "ok    node v24.1.0" in out and "ok    ffmpeg 9.1" in out and "ok    hyperframes " in out, out


@posix
@pytest.mark.parametrize("version, option", [("4.4.2-0ubuntu0.22.04.1", "-filter_complex_script"), ("6.1.1-3ubuntu5", "-filter_complex_script"),
                                             ("n6.1", "-filter_complex_script"), ("7.1", "-/filter_complex"), ("n9.1-7-gb19b76de55", "-/filter_complex"),
                                             ("10.0", "-/filter_complex"), ("N-118000-g0a1b2c3d4e", "-/filter_complex")])
def test_the_transitions_hand_over_the_graph_file_the_way_this_ffmpeg_reads_it(tmp_path, version, option):
    """`-/filter_complex` came with FFmpeg 7.0, and a user's own 6.1 stays theirs under mercy-run."""
    folder = _programs(tmp_path / "bin", ffmpeg=f"echo 'ffmpeg version {version} Copyright'")
    code = "import sys; sys.path.insert(0, sys.argv[1]); import transitions; print(transitions.script_flag())"
    cp = _run({**os.environ, "HOME": str(tmp_path), "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}"}, sys.executable, "-B", "-c", code, SKILLS / "ghost-editor" / "scripts")
    assert cp.stdout.strip() == option, cp.stderr


# --- mercy-run and a folder of the user that holds more than Node -----------------------------------------------
@pytest.fixture
def mixed(world, monkeypatch):  # noqa: F811
    """Too old a Node on the PATH behind an active virtualenv, and a newer one of the user in a folder like /usr/local/bin."""
    import node_js
    folder = world.home / "usr local" / "bin"
    world.have("node", mr.node("18.19.0"))
    for name, data in (("node", mr.node("22.22.2")), ("python3", b"#!/bin/sh\necho system\n"), ("ffmpeg", mr.ffmpeg("4.4.2")), ("ffprobe", mr.ffmpeg("4.4.2"))):
        world.have(name, data, folder)
    monkeypatch.setattr(node_js, "KEPT", [str(folder / "node")])
    venv = world.have("python3", b"#!/bin/sh\necho virtualenv\n", world.home / "venv" / "bin").parent
    monkeypatch.setenv("PATH", f"{venv}{os.pathsep}{os.environ['PATH']}")
    world.install()
    world.folder, world.links = folder, world.tools / "bin" / "for-skills"
    return world


@posix
def test_only_node_comes_from_a_folder_of_the_user_that_holds_a_python_and_an_old_ffmpeg_too(mixed):
    assert mixed.mercy("node").stdout == "v22.22.2\n" and mixed.mercy("python3").stdout == "virtualenv\n"
    assert [mixed.mercy(name).stdout.split()[2] for name in ("ffmpeg", "ffprobe")] == [mr.FFMPEG, mr.FFMPEG]
    assert mixed.mercy("sh", "-c", "cd / && node && python3", cwd=mixed.claude / "bin").stdout == "v22.22.2\nvirtualenv\n"


@posix
def test_a_node_of_the_user_that_is_gone_or_was_replaced_stops_nothing(mixed):
    mixed.have("node", mr.node("24.1.0"), mixed.folder)  # an upgrade in place needs no new pass
    assert mixed.mercy("node").stdout == "v24.1.0\n"
    shutil.rmtree(mixed.links)
    done = mixed.mercy("node")  # ours is broken: that is said, and no old one takes its place
    assert done.returncode == 127 and "install.py" in done.stderr and not done.stdout
    assert mixed.mercy("python3").stdout == "virtualenv\n"
    (mixed.folder / "node").unlink()
    done = mixed.mercy("node")
    assert (done.stdout, done.stderr) == ("v18.19.0\n", "")


@posix
def test_an_install_pass_inside_mercy_run_still_knows_whose_node_it_is_and_the_uninstaller_takes_only_the_links(mixed, monkeypatch):
    import uninstall
    note = mixed.claude / "state" / "mercy-run.paths"
    before = note.read_text(encoding="utf-8").splitlines()[:2]
    monkeypatch.setenv("PATH", mixed.mercy("sh", "-c", 'printf %s "$PATH"').stdout)
    mixed.install()
    assert note.read_text(encoding="utf-8").splitlines()[:2] == before == [f"= {mixed.links}", f"?node {mixed.folder}"] and mixed.says(str(mixed.links / "node")) == "v22.22.2"
    assert all(go() for _what, go in uninstall.programs()) and not mixed.links.exists() and mixed.says(str(mixed.folder / "node")) == "v22.22.2"


@posix
@pytest.mark.skipif(not NODE or not Path(NODE).with_name("npx").exists(), reason="node and npx are not installed")
def test_the_real_npx_still_finds_its_npm(world, monkeypatch):  # noqa: F811
    import node_js
    monkeypatch.setattr(node_js, "path", lambda: NODE)
    monkeypatch.setenv("PATH", f"{os.environ['PATH']}{os.pathsep}{Path(shutil.which('env', path='/usr/bin:/bin')).parent}")
    world.have("node", mr.node("18.19.0"))
    world.have("ffmpeg", mr.ffmpeg(mr.TAKEN))
    world.install()
    done = world.mercy("npx", "--version")
    assert done.returncode == 0 and done.stdout == subprocess.run([NODE, os.path.realpath(Path(NODE).with_name("npx")), "--version"], capture_output=True, text=True).stdout


@posix
def test_windows_gets_a_copy_of_node_and_npx_names_the_users_npm_for_git_bash_and_cmd(world, monkeypatch):  # noqa: F811
    """Links need special rights there. The shell script runs here as Git Bash runs it, on a `node.exe` that says what it was given."""
    import node_js
    import sources
    theirs = world.have("node.exe", b'#!/bin/sh\necho "$@"\n', world.home / "Program Files" / "nodejs")
    monkeypatch.setattr(sources.plat, "IS_WINDOWS", True)
    monkeypatch.setattr(sources.places, "tools_dir", lambda: world.tools)
    monkeypatch.setattr(node_js, "path", lambda: str(theirs))
    monkeypatch.setattr(sources.deps, "load_manifest", lambda: {"dependencies": [{"id": "node"}]})
    sources.note_for_skills()
    links, npx = world.tools / "bin" / "for-skills", theirs.parent / "node_modules" / "npm" / "bin" / "npx-cli.js"
    assert (links / "node.exe").read_bytes() == theirs.read_bytes() and not any(f.is_symlink() for f in links.iterdir())
    assert world.says("sh", str(links / "npx"), "-y", "a b") == f"{npx} -y a b"
    assert (links / "npx.cmd").read_bytes() == f'@"{theirs}" "{npx}" %*\r\n'.encode()
    assert sources.noted() == {"node": str(theirs.parent)}


# --- brand token sync -------------------------------------------------------------------------------------------
def _brand(tmp_path: Path, generator: str | None, *args: str) -> tuple[subprocess.CompletedProcess, Path]:
    skills = tmp_path / "skills"
    if not skills.is_dir():
        shutil.copytree(SKILLS / "brand", skills / "brand")
    if generator is not None:
        script = skills / "design-system" / "scripts" / "generate-tokens.cjs"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(generator, encoding="utf-8")
    project = tmp_path / "project"
    (project / "docs").mkdir(parents=True, exist_ok=True)
    shutil.copy(SKILLS / "brand/templates/brand-guidelines-starter.md", project / "docs/brand-guidelines.md")
    cp = subprocess.run([NODE, str(skills / "brand/scripts/sync-brand-to-tokens.cjs"), *args], cwd=project,
                        capture_output=True, text=True, timeout=30, encoding="utf-8")
    return cp, project


@pytest.mark.skipif(not NODE, reason="node is not installed")
@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_asking_the_brand_sync_for_help_changes_nothing(tmp_path, flag):
    cp, project = _brand(tmp_path, None, flag)
    assert cp.returncode == 0 and "Usage" in cp.stdout and not (project / "assets").exists()


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_brand_sync_does_not_call_itself_complete_without_the_css(tmp_path):
    cp, project = _brand(tmp_path, None)
    assert cp.returncode == 0 and (project / "assets/design-tokens.json").is_file()
    assert "design-tokens.css not written" in cp.stderr and "complete" not in cp.stdout


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_a_css_generator_that_fails_fails_the_brand_sync(tmp_path):
    cp, _ = _brand(tmp_path, "process.exit(3)")
    assert cp.returncode == 1 and "complete" not in cp.stdout
    cp, _ = _brand(tmp_path, "", "--force")
    assert cp.returncode == 0 and "Brand sync complete" in cp.stdout
