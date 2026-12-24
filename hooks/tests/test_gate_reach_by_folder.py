"""The settings-protection gate is loaded only for a command that can concern it, and the dispatcher cannot tell that from the text alone: a bare name says
nothing when the session stands in the configuration folder, and a link may carry any name. Here each command goes through the dispatcher with the shipped link."""
import json
import os
import sys
import time
import uuid
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
import dispatch  # noqa: E402
from lib import reached  # noqa: E402

LINK, WRITES = ([one for one in json.loads(dispatch.CONFIG.read_text(encoding="utf-8"))["chains"]["pre-tool-use"] if one["id"] == name]
                for name in ("settings-protection", "settings-protection-write"))


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """A configuration folder, and a project outside of it with links that lead into it."""
    cd, project = tmp_path / ".claude", tmp_path / "project"
    for file in ("settings.json", "hooks/dispatch.py", "hooks/lib/platform.py", "hooks/tests/test_a.py"):
        (cd / file).parent.mkdir(parents=True, exist_ok=True)
        (cd / file).write_text("{}\n", encoding="utf-8")
    project.mkdir()
    (project / "real.txt").write_text("x\n", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cd))
    return cd, project


def decision(command, cwd, tool="Bash"):
    payload = {"session_id": f"f-{uuid.uuid4().hex}", "tool_name": tool, "tool_input": {"command": command}, "cwd": str(cwd)}
    return (dispatch.run_chain("pre-tool-use", payload, LINK).get("hookSpecificOutput") or {}).get("permissionDecision")


@pytest.mark.parametrize("command", [
    "rm dispatch.py", "mv x dispatch.py", "> lib/platform.py", "echo x >> dispatch.py", "rm -r lib", "cp /tmp/x dispatch.py",
    "cd lib && rm platform.py", "truncate -s 0 ./dispatch.py", "bash -c 'rm dispatch.py'"])
def test_a_bare_name_in_the_hooks_folder_reaches_the_gate(home, command):
    assert decision(command, home[0] / "hooks") == "ask"


@pytest.mark.parametrize("command", [
    "cp /tmp/evil.py hooks/ 2>/dev/null", "cp /tmp/evil.py hooks/ >log.txt", "cp 2>/dev/null /tmp/evil.py hooks/", "cp /tmp/evil.py hooks/ &> log.txt",
    "mv /tmp/evil.py hooks 2>&1", "cd hooks && cp /tmp/evil.py . 2>/dev/null"])
def test_a_redirect_behind_a_copy_hides_no_destination(home, command):
    """The last word was `/dev/null`, so a new gate file came into the folder without a question."""
    assert decision(command, home[0]) == "ask"


@pytest.mark.parametrize("command", [
    "ls -la", "cat dispatch.py", "git status", "python3 -m pytest -q tests", "echo x > tests/test_a.py", "echo 'a > lib' | cat",
    "cp dispatch.py /tmp/copy.py", "grep -rn def lib > /tmp/found.txt"])
def test_reading_and_tests_in_the_hooks_folder_stay_free(home, command):
    assert decision(command, home[0] / "hooks") is None


@pytest.mark.parametrize("command", [
    "rm *.py", "rm ./disp*", "rm -f [d]ispatch.py", "rm lib/*.py", "mv *.py /tmp/old/", "truncate -s 0 d*.py", "sed -i s/x/y/ *.py",
    'find . -name "*.py" -delete', "find -L . -iname '*.PY' -delete", "find . -name '*.py' -exec rm {} +", "find lib -type f -delete", "find . -delete",
    "find . ! -name '*.md' -delete"])
def test_what_a_pattern_or_a_find_reaches_is_asked_about(home, command):
    """No word of these names a gate file, and each takes one away."""
    assert decision(command, home[0] / "hooks") == "ask"


@pytest.mark.parametrize("command", [
    "rm *.pyc", "rm ./nothing*", "rm tests/*.py", "rm -rf __pycache__", "ls *.py", "find . -name '*.py'", "find . -name '*.pyc' -delete", "find tests -delete",
    "find . -name __pycache__ -type d -exec rm -rf {} +", "find . -type d -empty -delete", "find lib -name 'x*' -delete"])
def test_a_pattern_that_reaches_nothing_protected_stays_free(home, command):
    (home[0] / "hooks" / "__pycache__").mkdir()
    (home[0] / "hooks" / "__pycache__" / "dispatch.cpython-310.pyc").write_bytes(b"x")
    assert decision(command, home[0] / "hooks") is None


@pytest.mark.parametrize("command", [
    "rm *.py", "rm ./disp*", 'find . -name "*.py" -delete', "rm hooks/*.py", "find hooks -delete", "find . -delete", "cp new/*.py hooks/"])
def test_the_same_patterns_in_a_project_stay_free(home, command):
    """A project has files of these names, and its own `hooks` folder."""
    for file in ("dispatch.py", "hooks/use.py", "new/dispatch.py"):
        (home[1] / file).parent.mkdir(exist_ok=True)
        (home[1] / file).write_text("x\n", encoding="utf-8")
    assert decision(command, home[1]) is None


@pytest.mark.parametrize("command", [
    "rm {}/hooks/*.py", "rm {}/*.json", "find {}/hooks -name '*.py' -delete", "find {} -name 'settings*' -delete", "find {} -type d -name hooks -exec rm -rf {{}} +",
    "cp new/*.py {}/hooks/",
    # a sign of a redirect in quotes is a file name like any other: what stands behind it is moved, removed or written over all the same
    "rm -f '>' {}/hooks/dispatch.py", "rm -f \\< {}/settings.json", "cp new/dispatch.py '>' {}/hooks/"])
def test_the_same_from_outside_the_folder(home, command):
    cd, project = home
    (project / "new").mkdir()
    (project / "new" / "dispatch.py").write_text("x\n", encoding="utf-8")
    assert decision(command.format(cd.as_posix()), project) == "ask"


@pytest.mark.parametrize("command", [
    # a shell word in front of the program, and a name that the line sets itself
    "if true; then rm dispatch.py; fi", "! rm dispatch.py", "if ! rm dispatch.py; then ls; fi", "true && { rm dispatch.py; }", "while true; do cd lib && rm platform.py; done",
    "for f in *.py; do rm $f; done", "for f in *.py\ndo\n  rm -f \"$f\"\ndone", "for f in dispatch lib; do mv ${f}.py /tmp/old/; done", "for f in $(ls *.py); do rm \"$f\"; done",
    "F=dispatch.py; rm $F", "D=lib; F=platform; rm -f \"$D/${F}.py\"", "F=dispatch.py && echo x > \"$F\"", "FILES='a.md dispatch.py'; rm $FILES", "bash -c 'for f in *.py; do rm $f; done'", "F=dispatch.py; bash -c \"rm $F\"",
    # names that come out of another step
    "ls *.py | xargs rm", "ls | grep '\\.py$' | xargs -r rm -f", "ls *.py | head -1 | xargs -I% mv % /tmp/old/", "find . -name '*.py' | xargs rm", "find . -name '*.py' -print0 | xargs -0 rm -f",
    "ls *.py | while IFS= read -r f; do rm \"$f\"; done", "rm $(ls *.py)", "rm -f \"$(ls *.py | head -1)\"", "rm `ls *.py`", "echo dispatch.py | xargs rm", "cat list.txt | xargs rm",
    "git ls-files | xargs rm", "ls *.py | xargs sed -i s/ask/allow/", "Get-ChildItem *.py | Remove-Item",
    # the folder named by an option, and a link that stands where the folder is
    "cp -t . /tmp/dispatch.py", "cp -ft lib /tmp/platform.py", "cp -tlib /tmp/platform.py", "mv --target-directory=lib /tmp/platform.py", "install -m 644 --target-directory lib /tmp/platform.py",
    "ln -sf -t . /tmp/dispatch.py", "ln -sf /tmp/dispatch.py", "ln -sfn /tmp/other ../hooks", "ln -sfT /tmp/other lib", "ln --symbolic --force --no-dereference /tmp/other lib", "cp -rT /tmp/other lib",
    "rsync -a /tmp/other/ lib"])
def test_a_loop_a_pipe_or_an_option_hides_no_gate_file(home, command):
    assert decision(command, home[0] / "hooks") == "ask"


@pytest.mark.parametrize("command", [
    "if true; then rm notes.md; fi", "! rm notes.md", "if cat dispatch.py; then ls; fi", "for f in *.pyc; do rm $f; done", "for f in *.py; do wc -l $f; done", "for f in *.py; do cp $f /tmp/copy/; done",
    "for f in *.py; do echo $f >> /tmp/list; done", "for f in dispatch lib; do rm -f /tmp/$f.py; done", "T=$(mktemp); ls *.py > $T; rm \"$T\"", "T=$(mktemp -d) && rm -rf \"$T\"", "rm -f \"$TMPFILE\"",
    "F=dispatch.py; cat $F; F=/tmp/x; rm $F", "awk '{print $1}' list.txt",
    "ls *.pyc | xargs rm", "ls *.py | xargs wc -l", "find . -name '*.pyc' -print0 | xargs -0 rm -f", "find tests -type f | xargs rm", "rm $(ls tests/*.py)", "ls *.py | xargs -I{} cp {} /tmp/copy/", "echo notes.md | xargs rm",
    "cp *.py -t /tmp/copy","cp -t tests /tmp/dispatch.py", "mv --target-directory=/tmp notes.md", "install -m 644 -t tests /tmp/platform.py", "ln -sf /tmp/notes.md .", "ln -sfn /tmp/other tests/data", "cp -n /tmp/notes.md lib",
    "rsync -at dispatch.py /tmp/copy/", "rsync -a /tmp/other lib"])
def test_the_harmless_neighbours_of_these_stay_free(home, command):
    assert decision(command, home[0] / "hooks") is None


def test_many_names_in_a_line_cost_no_more_than_the_line(home):
    """`A=$B$B` over and over doubles a text; a gate that takes too long is off."""
    doubled = "".join(f"v{i + 1}=\"$v{i} $v{i}\"; " for i in range(60))
    for flood in (f"v0=dispatch; {doubled} rm x", "for f in " + "a " * 9000 + "; do rm " + "$f " * 9000 + "; done", "rm \"$f " * 7000, "F=a; " + "sed --follow-symlinks $F " * 2000):
        began = time.perf_counter()
        reached.filled_in(flood)
        assert time.perf_counter() - began < 2, flood[:40]


links = pytest.mark.skipif(os.name == "nt", reason="links need privileges on Windows")


def drawn(path, cwd, tool):
    payload = {"session_id": f"f-{uuid.uuid4().hex}", "tool_name": f"mcp__excalidraw__{tool}", "tool_input": {"filePath": str(path)} if path else {}, "cwd": str(cwd)}
    return (dispatch.run_chain("pre-tool-use", payload, WRITES).get("hookSpecificOutput") or {}).get("permissionDecision")


@pytest.mark.parametrize("tool", ["export_scene", "export_to_image"])
def test_a_file_that_the_whiteboard_writes_is_a_write(home, monkeypatch, tool):
    """The server writes the file itself, so no Write and no shell command shows the name."""
    cd, project = home
    for path in (project / ".claude" / "settings.json", ".claude/settings.local.json", cd / "hooks" / "dispatch.config.json"):
        assert drawn(path, project, tool) == "ask", path
    for free in (project / "docs" / "flow.excalidraw", ".claude/settings.json.excalidraw", "package.json", None):
        assert drawn(free, project, tool) is None, free
    assert drawn(cd / "settings.json", project, "import_scene") is None  # it only reads
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(cd))  # a relative name counts from where the session was started, not from where Claude has gone
    assert drawn("hooks/dispatch.config.json", "/tmp", tool) == "ask"


@links
def test_an_image_written_through_a_link_counts_too(home):
    (home[1] / "board.svg").symlink_to(home[0] / "settings.json")
    assert drawn("board.svg", home[1], "export_to_image") == "ask"


@links
def test_an_editor_that_follows_links_writes_what_the_link_leads_to(home):
    (home[1] / "notes").symlink_to(home[0] / "settings.json")
    (home[1] / "free").symlink_to(home[1] / "real.txt")
    for command in ("sed -i --follow-symlinks s/a/b/ notes", "sed --follow-symlinks -Ei.bak -e s/a/b/ ./notes", "cd . && sed --in-place --follow-symlinks s/a/b/ notes"):
        assert decision(command, home[1]) == "ask", command
    for command in ("sed --follow-symlinks -n p notes", "sed -i --follow-symlinks s/a/b/ free", "sed -i s/a/b/ notes"):  # the last one puts a file in place of the link
        assert decision(command, home[1]) is None, command


@links
@pytest.mark.parametrize("name", ["notes", "notes.txt", "todo.md"])
@pytest.mark.parametrize("command", [
    "echo x > {}", "echo x >> ./{}", "echo x >| {}", "echo x &> {}", "echo x | tee -a other.txt {}", "cat > {} <<'E'\n{{}}\nE",
    "cp real.txt {}", "cp real.txt {} 2>/dev/null", "dd if=/dev/null of={}", "truncate -s 0 {}", "python3 -c \"open('{}','w').write('x')\"",
    "cd . && echo x > {}", "bash -c 'echo x > {}'"])
def test_a_write_through_a_link_with_a_harmless_name_reaches_the_gate(home, command, name):
    cd, project = home
    (project / name).symlink_to(cd / "settings.json")
    assert decision(command.format(name), project) == "ask"


@pytest.mark.parametrize("name", ["settings.json", "settings.local.json", ".claude.json"])
def test_the_settings_of_a_folder_with_another_name_are_protected_too(tmp_path, monkeypatch, name):
    """CLAUDE_CONFIG_DIR moves the folder: its settings grant the permissions then, whatever it is called."""
    (tmp_path / "work-config").mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "work-config"))
    assert decision(f"echo x > {name}", tmp_path / "work-config") == "ask"
    assert decision("echo x > notes.json", tmp_path / "work-config") is None


@links
def test_a_linked_folder_leads_to_the_same_files(home):
    cd, project = home
    (project / "d").symlink_to(cd / "hooks")
    assert decision("echo x > d/dispatch.py", project) == "ask"
    assert decision("rm d/lib/platform.py", project) == "ask"
    assert decision("Set-Content d/dispatch.py x", project, "PowerShell") == "ask"


@links
def test_a_link_into_a_project_settings_file_counts_too(home):
    _, project = home
    (project / "app/.claude").mkdir(parents=True)
    (project / "app/.claude/settings.local.json").write_text("{}", encoding="utf-8")
    (project / "notes").symlink_to(project / "app/.claude/settings.local.json")
    assert decision("echo x > notes", project) == "ask"


@links
@pytest.mark.parametrize("command", ["cat notes", "cat notes > out.txt", "cp notes backup.txt", "jq . notes | tee out.txt", "echo x > real.txt",
                                     "echo x > free", "git status"])
def test_reading_through_the_link_and_writing_elsewhere_stay_free(home, command):
    cd, project = home
    (project / "notes").symlink_to(cd / "settings.json")
    (project / "free").symlink_to(project / "real.txt")
    assert decision(command, project) is None


@pytest.mark.parametrize("command", ["ls -la", "npm test", "rm -r build", "echo x > out.txt", "git commit -m 'fix the export'", "cat /etc/hosts"])
def test_elsewhere_the_gate_is_not_even_loaded(home, command):
    """Time matters: an ordinary command in an ordinary folder starts nothing."""
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(home[1])}
    assert not dispatch._matches(LINK[0], "Bash", payload)


def test_the_look_is_bounded_on_a_long_command(home):
    """A very long command goes to the gate without a look at each word of it."""
    payload = {"tool_name": "Bash", "tool_input": {"command": "echo " + "a/" * 50_000}, "cwd": str(home[1])}
    assert dispatch._matches(LINK[0], "Bash", payload)


@pytest.mark.parametrize("command", ["echo \ud800", "ls ~\ud800/x", "echo a\x00b", "cat " + "a" * 5000, "ls ~nobody_xyz"])
def test_odd_input_stops_no_call(home, command):
    """An exception in the look would end the dispatcher, and a shell call is refused then."""
    assert decision(command, home[1]) is None


def test_the_whole_way_through_the_process(home):
    """As Claude Code starts it: the event on stdin, the answer on stdout."""
    import subprocess
    payload = {"session_id": "p", "tool_name": "Bash", "tool_input": {"command": "rm dispatch.py"}, "cwd": str(home[0] / "hooks")}
    run = subprocess.run([sys.executable, str(HOOKS / "dispatch.py"), "pre-tool-use"], input=json.dumps(payload), capture_output=True, text=True, timeout=30)
    answer = json.loads(run.stdout)["hookSpecificOutput"]
    assert answer["permissionDecision"] == "ask" and "dispatch.py" in answer["permissionDecisionReason"]
