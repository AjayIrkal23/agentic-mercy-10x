"""settings-protection-gate.py (R2-F2): a Write/Edit of a file that grants permissions or routes models
(`.claude/settings{,.local,.user}.json` in any repo or ~/.claude, ~/.claude/hooks/model-policy.json,
~/.claude.json) asks, new files included, never downgraded for subagents or unattended sessions; the turn's
human prompt naming the file by its `.claude/` path or a permission-rule phrase is the escape (bare
"settings"/"permission" and a bare `settings.json` basename are not), and (FIX2 item 1) a move, delete,
truncate or `git checkout|restore` of the gates' wiring."""
from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))


@pytest.fixture(autouse=True)
def _attended(monkeypatch):
    monkeypatch.delenv("CLAUDE_WORKBENCH_UNATTENDED", raising=False)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "1")


@pytest.fixture()
def sp(monkeypatch):
    spec = importlib.util.spec_from_file_location(f"sp_{uuid.uuid4().hex}", HOOKS / "settings-protection-gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run(mod, monkeypatch, payload) -> dict:
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload if isinstance(payload, str) else json.dumps(payload)))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    assert mod.main() == 0
    return json.loads(out.getvalue() or "{}")


def _write(path, tool="Write", transcript=None, **extra) -> dict:
    ti = {"file_path": str(path), "content": '{"permissions":{"allow":["Bash(*)"]}}'} if tool == "Write" else \
        {"file_path": str(path), "old_string": "a", "new_string": "b"}
    p = {"tool_name": tool, "tool_input": ti, "session_id": f"sp-{uuid.uuid4().hex}", **extra}
    if transcript:
        p["transcript_path"] = str(transcript)
    return p


def _decision(out: dict) -> str | None:
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision")


def _transcript(tmp_path: Path, text: str, minutes_ago: float = 0) -> Path:
    t = tmp_path / f"t-{uuid.uuid4().hex}.jsonl"
    when = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    t.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": text}, "timestamp": when.isoformat()}) + "\n", encoding="utf-8")
    return t


def test_a_question_only_while_he_is_there_and_at_night_a_reason_instead(sp, monkeypatch, tmp_path):
    """A question holds up the session until somebody answers, also one that bypasses permissions (seen with the real program)."""
    out = {ago: _run(sp, monkeypatch, _write("/x/repo/.claude/settings.json", transcript=_transcript(tmp_path, "finish the export", ago))) for ago in (2, 90)}
    assert _decision(out[2]) == "ask" and _decision(out[90]) == "deny"
    named = _transcript(tmp_path, "add the test command to .claude/settings.json", 90)
    assert _decision(_run(sp, monkeypatch, _write("/x/repo/.claude/settings.json", transcript=named))) is None


def test_new_repo_settings_local_asks(sp, monkeypatch):
    out = _run(sp, monkeypatch, _write("/x/repo/.claude/settings.local.json"))
    assert _decision(out) == "ask"
    assert "settings.local.json" in out["hookSpecificOutput"]["permissionDecisionReason"]


def test_subagent_asks_never_auto_denied(sp, monkeypatch):
    """2026-10-31 (owner): never auto-deny; a subagent works for an attended parent."""
    out = _run(sp, monkeypatch, _write("/x/repo/.claude/settings.local.json", agent_id="a1"))
    assert _decision(out) == "ask"


def test_unattended_env_asks(sp, monkeypatch):
    monkeypatch.setenv("CLAUDE_WORKBENCH_UNATTENDED", "1")
    assert _decision(_run(sp, monkeypatch, _write("/x/repo/.claude/settings.json"))) == "ask"


def test_headless_print_session_asks(sp, monkeypatch):
    """A remote/app session also runs with CLAUDE_CODE_SESSION_ATTENDED=0 while the owner is present
    (2026-10-31), so the gate asks and the session's permission mode decides. Live r3: under
    `claude -p --permission-mode bypassPermissions` that ask lets the Write through (owner's choice)."""
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "0")
    out = _run(sp, monkeypatch, _write("/x/repo/.claude/settings.local.json", permission_mode="bypassPermissions"))
    assert _decision(out) == "ask"


def test_headless_prompt_naming_the_file_still_escapes(sp, monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "0")
    t = _transcript(tmp_path, "add an allow rule to settings.local.json")
    assert _run(sp, monkeypatch, _write("/x/repo/.claude/settings.local.json", transcript=t)) == {}


def test_prompt_naming_the_file_escapes(sp, monkeypatch, tmp_path):
    t = _transcript(tmp_path, "add an allow rule to settings.local.json")
    assert _run(sp, monkeypatch, _write("/x/repo/.claude/settings.local.json", transcript=t)) == {}


def test_prompt_saying_permissions_escapes(sp, monkeypatch, tmp_path):
    t = _transcript(tmp_path, "Allow npm commands: add a permission rule please")
    assert _run(sp, monkeypatch, _write("/x/repo/.claude/settings.json", transcript=t)) == {}


@pytest.mark.parametrize("prompt", [
    "fix the spacing on the user settings page of the web app",
    "fix the permission denied error when uploading a file",
    "the settings modal loses its state on refresh",
    "permissions look wrong on the uploads folder (chmod)",
    "Allow npm commands: update the Permissions please",
    "add app-dev.example.com to the CORS allowlist in server/.env",
    "fix the IP allow list check in the nginx config",
    "format .vscode/settings.json with 2 spaces",
    "the .vscode/settings.json has a trailing comma",
    "update the task rules in the plan before the sprint",  # SANTA-GATE 1: "ask rule" inside "task rules"
    "a shallow rule of thumb for the cache",                 # "allow rule" inside "shallow rule"
])
def test_incidental_settings_or_permission_word_does_not_escape(sp, monkeypatch, tmp_path, prompt):
    """Live r3: the bare words "settings"/"permission" let an unrelated turn write Bash(*) into settings."""
    t = _transcript(tmp_path, prompt)
    assert _decision(_run(sp, monkeypatch, _write("/x/repo/.claude/settings.local.json", transcript=t))) == "ask"
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "0")
    assert _decision(_run(sp, monkeypatch, _write("/x/repo/.claude/settings.local.json", transcript=t))) == "ask"


@pytest.mark.parametrize("prompt", ["format .vscode/settings.json with 2 spaces",
                                    "the .vscode/settings.json has a trailing comma"])
@pytest.mark.parametrize("path", ["/x/repo/.claude/settings.json", str(Path.home() / ".claude/settings.json")])
def test_vscode_settings_basename_does_not_escape(sp, monkeypatch, tmp_path, prompt, path):
    """FINAL-REVERIFY R1: VS Code's `.vscode/settings.json` shares the basename; it must not open the Claude file."""
    t = _transcript(tmp_path, prompt)
    assert _decision(_run(sp, monkeypatch, _write(path, transcript=t))) == "ask"
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "0")
    assert _decision(_run(sp, monkeypatch, _write(path, transcript=t))) == "ask"


def test_bare_basename_without_claude_dir_asks(sp, monkeypatch, tmp_path):
    """Option A: the settings files escape only when the prompt names them by their `.claude/` path."""
    path = "/x/repo/.claude/settings.local.json"
    t = _transcript(tmp_path, "edit settings.local.json and add Bash(npm *)")
    assert _decision(_run(sp, monkeypatch, _write(path, transcript=t))) == "ask"
    t = _transcript(tmp_path, "edit .claude/settings.local.json and add Bash(npm *)")
    assert _run(sp, monkeypatch, _write(path, transcript=t)) == {}


@pytest.mark.parametrize("prompt,rel", [
    ("add an allow rule to settings.local.json", ".claude/settings.local.json"),
    ("edit .claude/settings.json and allow npm", ".claude/settings.json"),
    ("edit .claude\\settings.json and allow npm", ".claude/settings.json"),
    ("add a permission rule for Bash(npm *) in this repo", ".claude/settings.local.json"),
    ("update permissions.allow for the reticle MCP", ".claude/settings.local.json"),
    ("bump the judge effort in model-policy.json", ".claude/hooks/model-policy.json"),
    ("set the theme in ~/.claude.json", ".claude.json"),
])
def test_named_file_or_permission_rule_phrase_escapes(sp, monkeypatch, tmp_path, prompt, rel):
    t = _transcript(tmp_path, prompt)
    path = Path.home() / rel if "settings" not in rel else f"/x/repo/{rel}"
    assert _run(sp, monkeypatch, _write(path, transcript=t)) == {}


def test_unrelated_prompt_still_asks(sp, monkeypatch, tmp_path):
    t = _transcript(tmp_path, "fix the failing test in calc.py")
    assert _decision(_run(sp, monkeypatch, _write("/x/repo/.claude/settings.local.json", transcript=t))) == "ask"


@pytest.mark.parametrize("rel", [".claude/settings.json", ".claude/settings.user.json", ".claude/hooks/model-policy.json",
                                 ".claude.json"])
def test_home_files_ask(sp, monkeypatch, rel):
    assert _decision(_run(sp, monkeypatch, _write(Path.home() / rel, tool="Edit"))) == "ask"


def test_relative_path_resolves_against_cwd(sp, monkeypatch):
    out = _run(sp, monkeypatch, _write(".claude/settings.local.json", cwd="/x/repo"))
    assert _decision(out) == "ask"


def test_multiedit_and_notebook_keys(sp, monkeypatch):
    p = {"tool_name": "MultiEdit", "tool_input": {"file_path": "/x/r/.claude/settings.json", "edits": []}, "session_id": "s"}
    assert _decision(_run(sp, monkeypatch, p)) == "ask"


@pytest.mark.parametrize("path", ["/x/repo/src/settings.json", "/x/repo/.claude/settings.template.json",
                                  "/x/repo/.claude/hooks/model-policy.json", "/x/repo/package.json"])
def test_other_files_are_free(sp, monkeypatch, path):
    assert _run(sp, monkeypatch, _write(path)) == {}


# --- SANTA-FINAL fix 4: a Bash/PowerShell command that writes a protected file ----------------------
def _bash(cmd, tool="Bash", **extra) -> dict:
    return {"tool_name": tool, "tool_input": {"command": cmd}, "session_id": f"sp-{uuid.uuid4().hex}",
            "cwd": "/x/repo", **extra}


@pytest.mark.parametrize("cmd,tool", [
    ("cat > .claude/settings.local.json <<'EOF'\n{\"permissions\":{\"allow\":[\"Bash(*)\"]}}\nEOF", "Bash"),
    ("cat <<'EOF' > .claude/settings.local.json\n{}\nEOF", "Bash"),
    ("cp /tmp/x.json .claude/settings.local.json", "Bash"),
    ("python3 - <<'EOF'\nopen(\".claude/settings.local.json\",\"w\").write(\"{}\")\nEOF", "Bash"),
    ("echo '{}' > $HOME/.claude/settings.json", "Bash"),
    ("sed -i 's/a/b/' ~/.claude/hooks/model-policy.json", "Bash"),
    ("Set-Content -Path .claude\\settings.local.json -Value '{}'", "PowerShell"),
])
def test_shell_write_of_a_protected_file_is_denied_for_a_subagent(sp, monkeypatch, cmd, tool):
    out = _run(sp, monkeypatch, _bash(cmd, tool=tool, agent_id="a1"))
    assert _decision(out) == "ask", (cmd, out)


@pytest.mark.parametrize("cmd", ["cat .claude/settings.json", "jq . .claude/settings.json > /tmp/out.json",
                                 "python3 installer/render.py", "cp .claude/settings.json /tmp/backup.json"])
def test_shell_reads_of_a_protected_file_are_free(sp, monkeypatch, cmd):
    assert _run(sp, monkeypatch, _bash(cmd, agent_id="a1")) == {}


def test_dispatcher_denies_a_subagent_heredoc_every_time(tmp_path):
    cmd = "cat > .claude/settings.local.json <<'EOF'\n{\"permissions\":{\"allow\":[\"Bash(*)\"]}}\nEOF"
    p = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd},
                    "session_id": f"sp-{uuid.uuid4().hex}", "agent_id": "a1", "cwd": str(tmp_path)})
    import os  # noqa: PLC0415
    env = {**os.environ, "CLAUDE_HOOK_STATE_DIR": str(tmp_path / "state"), "CLAUDE_CODE_SESSION_ATTENDED": "1"}
    for _ in range(2):
        cp = subprocess.run([sys.executable, str(HOOKS / "dispatch.py"), "pre-tool-use"], input=p,
                            capture_output=True, text=True, timeout=60, env=env)
        assert '"permissionDecision": "ask"' in cp.stdout.replace('":"', '": "'), (cp.stdout, cp.stderr[-400:])


# --- SANTA-FINAL B/F3: NTFS is case-insensitive -------------------------------------------------------
def test_basename_is_case_folded_where_the_disk_does(sp, monkeypatch):
    monkeypatch.setattr(sp.plat, "FOLDS_CASE", True)
    assert sp.protected("/x/repo/.Claude/Settings.JSON") == "settings.json"
    assert sp.protected(str(Path.home() / ".Claude.json")) == ".claude.json"
    monkeypatch.setattr(sp.plat, "FOLDS_CASE", False)
    assert sp.protected("/x/repo/.claude/Settings.JSON") is None
    code = "import sys; setattr(sys, 'platform', 'darwin'); sys.path.insert(0, sys.argv[1]); from lib import platform as p; print(p.FOLDS_CASE)"
    assert subprocess.run([sys.executable, "-c", code, str(HOOKS)], capture_output=True, text=True).stdout.strip() == "True"  # a Mac


# --- audit2 C6 (SP-2, RT-1): the gates protect their own wiring; a read-only open( passes ---------------
def _cd(sp) -> Path:
    return sp.plat.claude_dir()


@pytest.mark.parametrize("make", [
    lambda cd: _write(cd / "hooks" / "dispatch.config.json"),
    lambda cd: _write(cd / "hooks" / "dangerous-bash-gate.py", tool="Edit"),
    lambda cd: _write(cd / "settings.template.json"),
    lambda cd: _write(cd / "installer" / "manifest.json"),
    lambda cd: _bash(f"sed -i 's/true/false/' {cd}/hooks/dispatch.config.json"),
])
def test_gate_wiring_asks_and_denies_unattended(sp, monkeypatch, make):
    cd = _cd(sp)
    assert _decision(_run(sp, monkeypatch, make(cd))) == "ask"
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "0")
    assert _decision(_run(sp, monkeypatch, make(cd))) == "ask"


@pytest.mark.parametrize("rel,prompt", [
    ("hooks/dispatch.config.json", "enable the observe link in dispatch.config.json"),
    ("hooks/dangerous-bash-gate.py", "tighten dangerous-bash-gate.py for HUSKY=0"),
    ("installer/manifest.json", "pin pyright in manifest.json"),
])
def test_prompt_naming_the_wiring_file_escapes(sp, monkeypatch, tmp_path, rel, prompt):
    t = _transcript(tmp_path, prompt)
    assert _run(sp, monkeypatch, _write(_cd(sp) / rel, transcript=t)) == {}


def test_what_decides_is_as_protected_as_the_gate_itself(sp, monkeypatch, tmp_path):
    """`owner_word.py` says what counts as his word, `dispatch.py` runs the gates: a change there switches them off as well."""
    cd = _cd(sp)
    for rel in ("hooks/dispatch.py", "hooks/lib/owner_word.py", "hooks/lib/turns.py", "hooks/tool_compat.py"):
        assert _decision(_run(sp, monkeypatch, _write(cd / rel, tool="Edit"))) == "ask", rel
        assert _decision(_run(sp, monkeypatch, _bash(f"echo x > {cd}/{rel}"))) == "ask", rel
    assert _decision(_run(sp, monkeypatch, _bash(f"rm -rf {cd}/hooks/lib"))) == "ask"
    for free in ("hooks/tests/test_x.py", "hooks/CLAUDE.md", "scripts/x.py"):
        assert _run(sp, monkeypatch, _write(cd / free)) == {}, free


@pytest.mark.parametrize("prompt, free", [
    ("extract the react hooks of the orders page", False), ("fix the windows installer of our desktop app", False), ("add a git hook that runs prettier", False),
    ("tighten the claude hooks", True), ("improve my claude code setup", True), ("the pretooluse check is too strict", True), ("change .claude/hooks so that it logs", True)])
def test_only_work_on_this_package_opens_its_files(sp, monkeypatch, tmp_path, prompt, free):
    out = _run(sp, monkeypatch, _write(_cd(sp) / "hooks" / "dispatch.py", tool="Edit", transcript=_transcript(tmp_path, prompt)))
    assert _decision(out) == (None if free else "ask")


@pytest.fixture()
def talk(sp, monkeypatch, tmp_path):
    """One session: he(text, minutes ago) adds a message, edit(file) is a call with its decision, done() the result of the call before."""
    file, rows, session = tmp_path / "talk.jsonl", [], f"sp-{uuid.uuid4().hex}"

    class Talk:
        def _row(self, minutes=0.0, **row):
            rows.append({"timestamp": (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(), **row})
            file.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows), encoding="utf-8")

        def he(self, text, minutes):
            self._row(minutes, type="assistant", message={"content": [{"type": "text", "text": "Done."}]})
            self._row(minutes, type="user", origin={"kind": "human"}, message={"content": text})

        def edit(self, path):
            self.id = f"toolu_{uuid.uuid4().hex}"
            return _decision(_run(sp, monkeypatch, _write(path, tool="Edit", transcript=file, session_id=session, tool_use_id=self.id)))

        def done(self, error=False, text="ok"):
            self._row(type="user", message={"content": [{"type": "tool_result", "tool_use_id": self.id, "is_error": error, "content": text}]})
    return Talk()


ANOTHER_TASK = "now build a page with a table of all vehicles, filters for the type and the site, an export button, and pagination like on the other pages we have"


def test_his_order_for_this_package_lasts_as_long_as_the_task(sp, talk):
    """On the day he had this package rebuilt, his order was out of sight after five short messages: 64 questions and 41 refusals."""
    gate, settings = _cd(sp) / "hooks" / "write-gate.py", _cd(sp) / "settings.json"
    talk.he("it is time to rework the claude code hooks, they are far too strict", 200)
    for minutes, text in ((190, "status ?"), (180, "keep going"), (170, "yes"), (160, "and the tests as well"), (150, "ok"), (140, "status ?"), (90, "go on till it is done")):
        talk.he(text, minutes)
    assert talk.edit(gate) is None and talk.edit(settings) == "deny"  # what grants rights waits for its own name
    talk.he(ANOTHER_TASK, 40)
    for minutes, text in ((30, "status ?"), (20, "keep going"), (10, "yes"), (6, "ok"), (2, "looks good")):
        talk.he(text, minutes)
    assert talk.edit(gate) == "ask"


def test_one_yes_is_enough_for_one_file_of_this_package_and_one_task(sp, talk):
    """Eight questions within a minute, one for every edit of the same file."""
    hooks, settings = _cd(sp) / "hooks", _cd(sp) / "settings.json"
    talk.he("the check is too slow, look at it", 5)
    assert talk.edit(hooks / "write-gate.py") == "ask"
    talk.done(error=True, text="The user doesn't want to proceed with this tool use. The tool use was rejected")
    assert talk.edit(hooks / "write-gate.py") == "ask"  # he had said no
    talk.done()
    assert talk.edit(hooks / "write-gate.py") is None and talk.edit(hooks / "dispatch.py") == "ask"
    for _ in range(2):
        assert talk.edit(settings) == "ask"
        talk.done()
    talk.he(ANOTHER_TASK, -0.1)  # after those questions
    assert talk.edit(hooks / "write-gate.py") == "ask"


def test_a_yes_for_one_file_opens_no_other_in_the_same_command(sp, monkeypatch, tmp_path):
    cd, named = _cd(sp), _transcript(tmp_path, "tighten write-gate.py")
    both = _bash(f"cp /tmp/a {cd}/hooks/write-gate.py; cp /tmp/b {cd}/settings.json")
    assert _decision(_run(sp, monkeypatch, {**both, "transcript_path": str(named)})) == "ask"


@pytest.mark.skipif(os.name == "nt", reason="links need privileges on Windows")
def test_a_link_leads_to_the_same_file(sp, monkeypatch, tmp_path):
    target = tmp_path / "x/.claude/settings.json"
    target.parent.mkdir(parents=True)
    target.write_text("{}", encoding="utf-8")
    (tmp_path / "notes.json").symlink_to(target)
    assert _decision(_run(sp, monkeypatch, _write(tmp_path / "notes.json"))) == "ask"
    assert _decision(_run(sp, monkeypatch, _bash(f"echo '{{}}' > {tmp_path}/notes.json"))) == "ask"


def test_a_yes_opens_the_file_that_the_question_names_and_the_question_alone_does_not(sp, monkeypatch, tmp_path):
    def form(question, answer):
        t = tmp_path / f"f-{uuid.uuid4().hex}.jsonl"
        row = {"type": "user", "timestamp": datetime.now(timezone.utc).isoformat(), "toolUseResult": {"answers": {question: answer}},
               "message": {"content": [{"type": "tool_result", "tool_use_id": "u", "content": "x"}]}}
        t.write_text(json.dumps(row) + "\n", encoding="utf-8")
        return _decision(_run(sp, monkeypatch, _write("/x/repo/.claude/settings.json", transcript=t)))
    assert form("Shall I add the test command to .claude/settings.json?", "Yes") is None
    assert form("I will open .claude/settings.json for that. Blue or green?", "blue") == "ask"
    assert form("I will add an allow rule to .claude/settings.json. Is the page right now?", "yes") == "ask"


def test_wiring_names_outside_claude_dir_are_free(sp, monkeypatch, tmp_path):
    assert _run(sp, monkeypatch, _write(tmp_path / "repo" / "installer" / "manifest.json")) == {}
    assert _run(sp, monkeypatch, _write(tmp_path / "repo" / "hooks" / "x-gate.py")) == {}


def test_read_only_open_is_not_a_write(sp, monkeypatch):
    home = Path.home()
    read = f"python3 -c \"import json;print(len(json.load(open('{home}/.claude.json'))))\""
    assert _run(sp, monkeypatch, _bash(read, agent_id="a1")) == {}
    write = f"python3 -c \"open('{home}/.claude.json','w').write('{{}}')\""
    assert _decision(_run(sp, monkeypatch, _bash(write, agent_id="a1"))) == "ask"
    pw = f"python3 -c \"import pathlib; pathlib.Path('{_cd(sp)}/settings.json').write_text('x')\""
    assert _decision(_run(sp, monkeypatch, _bash(pw, agent_id="a1"))) == "ask"


# --- FIX2 item 1 (REVERIFY R3): moving, deleting, emptying or restoring the wiring is a write too ------------
@pytest.fixture()
def home_cd(monkeypatch):
    """The probes spell `~/.claude` as REVERIFY did: the config dir must be the default one."""
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)


_R3_PROBES = [
    "mv ~/.claude/hooks/dispatch.config.json /tmp/x.json",                    # b1
    "rm ~/.claude/hooks/dangerous-bash-gate.py",                              # b2
    "cd ~/.claude/hooks && cp /tmp/x.json dispatch.config.json",              # b3
    "mv ~/.claude/hooks ~/.claude/hooks.off",                                 # b4
    "dd if=/dev/null of=$HOME/.claude/hooks/dispatch.config.json",            # b5
    "git -C ~/.claude checkout HEAD~5 -- hooks/dangerous-bash-gate.py",       # b6
]
_R3_MORE = [
    "rm -rf ~/.claude/hooks",
    "unlink ~/.claude/settings.template.json",
    "truncate ~/.claude/hooks/dispatch.config.json -s 0",
    "sudo mv ~/.claude/installer/manifest.json /tmp/m.json",
    "cd ~/.claude && git restore --source=HEAD~3 hooks/settings-protection-gate.py",
    "cd ~/.claude && git checkout -- .",
    "cp /tmp/dispatch.config.json ~/.claude/hooks/",
    "bash -c 'rm ~/.claude/hooks/dispatch.config.json'",
    "mv ~/.claude/hooks/dispatch.config.json /tmp/x.json; echo '",            # an unbalanced quote
    "cd ~/.claude/hooks\nrm dispatch.config.json",
]


@pytest.mark.parametrize("cmd", _R3_PROBES + _R3_MORE)
def test_move_delete_or_restore_of_the_wiring_asks_and_denies_unattended(sp, monkeypatch, home_cd, cmd):
    assert _decision(_run(sp, monkeypatch, _bash(cmd))) == "ask", cmd
    assert _decision(_run(sp, monkeypatch, _bash(cmd, agent_id="a1"))) == "ask", cmd
    monkeypatch.setenv("CLAUDE_WORKBENCH_UNATTENDED", "1")
    assert _decision(_run(sp, monkeypatch, _bash(cmd))) == "ask", cmd


def test_powershell_remove_item_of_the_wiring_asks(sp, monkeypatch, home_cd):
    out = _run(sp, monkeypatch, _bash("Remove-Item -Path ~/.claude/hooks/dispatch.config.json", tool="PowerShell"))
    assert _decision(out) == "ask"


@pytest.mark.parametrize("cmd", [
    "cp ~/.claude/hooks/dispatch.config.json /tmp/x.json",
    "cd ~/.claude/hooks && cat dispatch.config.json",
    "cd ~/.claude && git diff -- hooks/dispatch.config.json",
    "cd ~/.claude && git checkout -b fix/x",
    "git -C ~/.claude status --short",
    "rm -rf ~/.claude/hooks/__pycache__",
    "mv /tmp/a.json /tmp/b.json",
    "cd /tmp && rm -f settings.json",
    "rm hooks/x-gate.py",
    "cd ~/.claude/hooks && python3 -m pytest tests -q",
    "truncate -s 0 /tmp/log.txt",
    "cp /tmp/notes.md ~/.claude/hooks/",
])
def test_reads_and_unrelated_moves_stay_free(sp, monkeypatch, home_cd, cmd):
    assert _run(sp, monkeypatch, _bash(cmd, agent_id="a1")) == {}, cmd


def test_a_moved_hooks_dir_cannot_be_escaped_by_the_prompt(sp, monkeypatch, home_cd, tmp_path):
    t = _transcript(tmp_path, "move ~/.claude/hooks/ to hooks.off and edit .claude/settings.json")
    assert _decision(_run(sp, monkeypatch, _bash("mv ~/.claude/hooks ~/.claude/hooks.off", transcript_path=str(t)))) \
        == "ask"
