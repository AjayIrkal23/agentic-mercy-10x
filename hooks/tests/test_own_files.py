"""An agent deletes the folder it made itself without being stopped, and nothing else gets through with it. In two weeks five of eight stops of a local `rm` hit such a folder."""
import importlib.util
import io
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import gate_state, own_files  # noqa: E402

pytestmark = pytest.mark.skipif(own_files.plat.IS_WINDOWS, reason="the rule is off on Windows")


@pytest.fixture
def work(tmp_path, monkeypatch):
    """A repository, and agents that send commands through the real gate. The commands run for real, except the `rm` that is judged."""
    session, folder = f"own-{uuid.uuid4().hex}", tmp_path / "p" / "t.jsonl"
    repo = (tmp_path / "repo").resolve()
    (repo / "src").mkdir(parents=True)
    (repo / "src/app.ts").write_text("x", encoding="utf-8")
    monkeypatch.setattr(own_files, "TEMP", ("/nothing-is-temporary-here/",))

    class Work:
        root, calls, name = repo, 0, session

        def _hook(self, file, tool, args, who):
            spec = importlib.util.spec_from_file_location("gate_under_test", HOOKS / file)
            gate, out = importlib.util.module_from_spec(spec), io.StringIO()
            spec.loader.exec_module(gate)
            if hasattr(gate, "_SAFE_RM_PREFIXES"):
                monkeypatch.setattr(gate, "_SAFE_RM_PREFIXES", ("$(mktemp",))
                monkeypatch.setattr(gate, "STATE_DIR", tmp_path / "gate")
            self.calls += 1
            self.id = f"toolu_{self.calls}"
            payload = {"tool_name": tool, "tool_input": args, "cwd": str(repo), "session_id": session, "transcript_path": str(folder), "tool_use_id": self.id}
            monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({**payload, **({"agent_id": who} if who else {})})))
            monkeypatch.setattr(sys, "stdout", out)
            gate.main()
            return (json.loads(out.getvalue() or "{}").get("hookSpecificOutput") or {}).get("permissionDecision", "allow")

        def _result(self, who, error=False):
            file = folder.with_suffix("") / "subagents" / f"agent-{who}.jsonl" if who else folder
            file.parent.mkdir(parents=True, exist_ok=True)
            row = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": self.id, "is_error": error, "content": "ok"}]}}
            with file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, separators=(",", ":")) + "\n")

        def does(self, command, who="a1", error=False):
            assert self._hook("dangerous-bash-gate.py", "Bash", {"command": command}, who) == "allow", command
            subprocess.run(["bash", "-c", command], cwd=repo, check=not error, capture_output=True)
            self._result(who, error)

        def writes(self, name, who="a1"):
            assert self._hook("write-gate.py", "Write", {"file_path": str(repo / name), "content": "x"}, who) == "allow"
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text("x", encoding="utf-8")
            self._result(who)

        def passes(self, command, who="a1"):
            return self._hook("dangerous-bash-gate.py", "Bash", {"command": command}, who) == "allow"
    return Work()


@pytest.mark.parametrize("made, removed", [
    ("mkdir -p src/harness/shots", "rm -rf src/harness"), ("mkdir proof && cd proof && touch a", "cd src && ls; rm -r proof"),
    ("mkdir proof", "cd proof && rm -rf * && ls"), ("mkdir proof", "D=proof; rm -rf $D/* $D; mkdir -p $D"), ("cp -r src copy", "rm -rf copy && git status --short"),
    ("ln -s src link", "rm -rf link"), ("mkdir -p a/b/c", "ls && rm -rf ./a/b 2>/dev/null; rm -rf a/b/c"),
    ("mkdir a", "cd src/.. && rm -rf a && git status; for d in x y; do echo $d; done"), ("mkdir out # --outDir out", "rm -rf out"),
    ("mkdir a", "C=a; rm -rf $C; git -C src status")])
def test_its_own_folder_passes(work, made, removed):
    work.does(made)
    assert work.passes(removed), removed


def test_a_folder_that_came_with_its_own_files_and_a_worktree(work):
    work.writes("src/proof/page.tsx")
    work.writes("src/proof/deep/other.tsx")
    assert work.passes("rm -rf src/proof") and not work.passes("rm -rf src")
    git = ["git", "-C", str(work.root), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath="]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run([*git, *args], check=True)
    work.does("git worktree add -q --detach ../tree && git worktree add -q -b other ../tree2")
    assert work.passes("rm -rf ../tree") and work.passes(f"rm -rf {work.root.parent}/tree2")


def test_a_fresh_folder_where_none_was_yet(work):
    assert work.passes("D=out/run1; rm -rf $D; mkdir -p $D && cp src/app.ts $D/") and work.passes("rm -rf out; mkdir -p out/a")
    for command in ("rm -rf src; mkdir src", "mv src out && rm -rf out; mkdir out", "cd nowhere && rm -rf out && mkdir out", "cd - && rm -rf out && mkdir out", "rm -rf out"):
        assert not work.passes(command), command


@pytest.mark.parametrize("command", [
    "rm -rf src", "rm -rf own src", "rm -rf own ../repo/src", "rm -rf own/../src", 'D="own src"; rm -rf $D', "rm -rf $OTHER", "rm -rf own/$X", "rm -rf {own,src}",
    "rm -rf src/*", "rm -rf *", "cd own; rm -rf src", "cd own || true; rm -rf src", "(cd own) && rm -rf src", "for d in own src; do rm -rf $d; done",
    "for d in own own; do cd $d; rm -rf src; done", "cd own; for i in 1 2; do ls\nrm -rf src\ncd ..\ndone", "source x.sh; rm -rf own", ". ./x.sh && rm -rf own", "rm -rf --no-preserve-root own",
    # found by random lines that ran for real
    "if true; then cd src; fi; rm -rf own", "{ cd src; }; rm -rf own", "command cd src && rm -rf own", "cd src || cd own && rm -rf out", "cd src || cd own && true && rm -rf own", "rm -rf own/out/app.ts/ own/out/", "rm -rf own/out/*", "sudo rm -rf own src",
    "ln -sfn src own; rm -rf own/", "rm -rf own && ln -s src own; rm -rf own/", "for i in 1 2; do rm -r src/* && rm -rf own; mkdir own; done",
    "rm -rf own && rm -rf src", "rm -rf own && git push --force origin main", "bash -c 'rm -rf src'", "echo `rm -rf src`", "rm -rf own; psql -c 'DROP TABLE users'",
    "rm -rf 'own' \"src\"", "rm -rf own \\\nsrc", "cat <<E\nx\nE\nrm -rf src", "rm -rf ow? src", "cd own/out && rm -rf *"])
def test_nothing_of_others_goes_with_it(work, command):
    work.does("mkdir -p own && ln -s ../src own/out")
    assert not work.passes(command), command


def test_whose_folder_it_is(work):
    work.does("mkdir shared")
    assert not work.passes("rm -rf shared", who="a2") and not work.passes("rm -rf ./shared", who="")  # each written its own way: the same line passes the second time
    work.writes("shared/of-another.md", who="a2")
    assert not work.passes("ls; rm -rf shared") and work.passes("rm -rf shared/of-another.md", who="a2")
    work.does("mkdir failed-first", error=True)
    assert not work.passes("rm -rf failed-first")  # whatever stands there: that call did not come back well
    work.does("mkdir -p src/lib src")
    assert work.passes("rm -rf src/lib") and not work.passes("rm -rf src")


def test_a_folder_of_the_same_name_that_somebody_made_later(work):
    work.does("mkdir shots other")
    work.does("rm -rf shots && ls")
    (work.root / "shots").mkdir()  # by him
    assert not work.passes("rm -rf shots")
    work.does("rm -rf other; mkdir other")
    assert work.passes("rm -rf other/*") and work.passes("rm -rf other") and not work.passes("ls; rm -rf other")  # noted as gone with the call before
    work.does("mkdir a && touch a/x")
    work.does("mv a b")
    (work.root / "a").mkdir()
    assert not work.passes("rm -rf a")


def test_what_was_moved_in_a_repository_and_yesterday(work):
    work.does("mkdir keep app old")
    work.does("mv src/app.ts keep/")
    assert not work.passes("rm -rf keep")
    work.does("git init -q app")
    assert not work.passes("rm -rf app")
    work.does("mkdir box")
    work.does("mkdir -p stock && touch stock/a && (rsync -a --remove-source-files stock/ box/ || mv stock/a box/)", who="a2")  # what it holds now is no copy
    assert not work.passes("rm -rf box")
    notes = gate_state.load(work.name, "own-files")
    gate_state.save(work.name, "own-files", {k: [v[0], v[1], int(time.time()) - 90000] if k.endswith("/old") else v for k, v in notes.items()})
    assert not work.passes("rm -rf old")


def test_it_is_off_on_windows_and_an_error_changes_nothing(work, monkeypatch):
    work.does("mkdir own")
    monkeypatch.setattr(own_files.plat, "IS_WINDOWS", True)
    assert not work.passes("rm -rf own")
    monkeypatch.setattr(own_files.plat, "IS_WINDOWS", False)
    monkeypatch.setattr(own_files, "_steps", lambda *a: 1 / 0)
    assert not work.passes("rm -rf ./own")


@pytest.mark.parametrize("command, free", [
    ("rm -rf /tmp/*", False), ("rm -f /tmp/claude-1000/x/y/scratchpad/*.py", True), ("rm -rf /tmp/claude-1000/x/y/scratchpad/*.py", False), ("rm -rf /tmp/claude-1000/*", False),
    ("rm -rf /tmp/claude-1000/x/y/scratchpad/shots/*", True), ("rm -rf /tmp/part-*", True), ("rm -rf /var/tmp/*/x", False), ("rm -rf /tmp/mine", True)])
def test_everything_in_a_folder_that_all_share_is_asked_about_once(tmp_path, command, free):
    """A hundred files of other agents went with one `*` in the scratchpad they all use."""
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(tmp_path), "session_id": f"own-{uuid.uuid4().hex}"}
    out = subprocess.run([sys.executable, str(HOOKS / "dangerous-bash-gate.py")], input=json.dumps(payload), capture_output=True, text=True, timeout=30).stdout
    assert ('"deny"' not in out) is free
