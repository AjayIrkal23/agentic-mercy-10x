"""bin/claude: the plan's main model goes along when nobody chose one, and commands that are no session get nothing added."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

import pytest
from launcherfakes import WRAPPER, launch, linux_only, pc, real, tier  # noqa: F401 (pc is a fixture)

pytestmark = linux_only


def test_the_plans_model_is_passed_when_nobody_chose_one(pc):
    home, env = pc
    assert "--model" not in real(launch(env).stdout)  # no plan known yet
    tier(home)
    assert "--model opus --resume abc" in real(launch(env, "--resume", "abc").stdout)
    assert real(launch(env, XDG_RUNTIME_DIR=str(home / "nobus")).stdout) == "REAL --model opus"
    (home / ".claude" / "state" / "plan-tier.json").write_text('{"schema": 1, "tier": "max20"}', encoding="utf-8")  # an old file
    assert "--model" not in real(launch(env).stdout)


def test_every_choice_of_the_user_wins(pc):
    home, env = pc
    tier(home)
    for argv in (["--model", "sonnet"], ["--model=sonnet"]):
        line = real(launch(env, *argv).stdout)
        assert line.endswith(" ".join(argv)) and "opus" not in line
    assert "--model" not in real(launch(env, ANTHROPIC_MODEL="claude-x").stdout)
    tier(home, settings='{\n  "fallbackModel": ["sonnet"],\n  "model": "sonnet"\n}\n')  # saved with /model
    assert "--model" not in real(launch(env).stdout)
    tier(home, settings='{\n  "fallbackModel": ["sonnet", "haiku"]\n}\n')  # a fallback is no choice
    assert "--model opus" in real(launch(env).stdout)


@pytest.mark.parametrize("name", ["settings.json", "settings.local.json"])
def test_a_projects_own_model_wins(pc, name):
    """--model stands above every settings file, so it must not be added there."""
    home, env = pc
    tier(home)
    folder = home / "proj" / "sub"
    folder.mkdir(parents=True)
    (home / "proj" / ".claude").mkdir()
    subprocess.run(["git", "init", "-q", str(home / "proj")], check=True, capture_output=True, timeout=20)
    for text, passed in (('{\n  "model": "sonnet"\n}\n', False), ('{\n  "theme": "dark"\n}\n', True)):
        (home / "proj" / ".claude" / name).write_text(text, encoding="utf-8")
        assert ("--model opus" in real(launch(env, cwd=folder).stdout)) is passed


@pytest.mark.parametrize("argv", [["plugin", "test", "mods/mercy"], ["plugins", "list"], ["mcp", "list"], ["update"], ["logs", "abc"], ["stop", "x"],
                                  ["rm", "x"], ["attach", "x"], ["respawn", "x"], ["purge", "."], ["agents"], ["kill", "x"]])
def test_a_command_that_is_no_session_runs_untouched(pc, argv):
    """`--settings <file>` in front of it makes `claude plugin test` refuse, so the doctor called the mods broken."""
    home, env = pc
    tier(home)
    out = launch(env, *argv).stdout
    assert real(out) == "REAL " + " ".join(argv)
    assert "SYSTEMD-RUN" not in out and "MAX_CONCURRENT" not in out and "CLAUDE_WORKBENCH_SCOPE" not in out
    state = home / ".claude" / "state"
    assert not (state / "launch-caps").exists() and not list(state.glob("launch-settings-*"))


def test_a_run_from_a_script_or_inside_a_session_gets_no_model(pc):
    home, env = pc
    tier(home)
    assert real(launch(env, "-p", "x").stdout) == "REAL -p x" and real(launch(env, "--bare").stdout) == "REAL --bare"
    assert "--model" not in real(launch(env, CLAUDECODE="1").stdout)


@pytest.mark.parametrize("verb", ["remote-control", "rc"])
def test_remote_control_keeps_the_scope_and_gets_no_options_before_the_verb(pc, verb):
    """Claude Code refuses `--settings` and `--model` in front of it ("is not carried over to the sessions Remote Control starts"),
    and the session ended at once. It hosts sessions, so the scope and the limits stay."""
    home, env = pc
    tier(home)
    out = launch(env, verb, "--spawn", "same-dir", "--name", "x").stdout
    assert real(out) == f"REAL {verb} --spawn same-dir --name x"
    assert "SYSTEMD-RUN" in out and "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS=" in out
    assert not list((home / ".claude" / "state").glob("launch-settings-*"))


def _real_claude() -> str | None:
    """Claude Code itself on this PATH, never this launcher."""
    for folder in filter(None, os.environ.get("PATH", "").split(os.pathsep)):
        if found := shutil.which("claude", path=folder):
            with open(os.path.realpath(found), "rb") as fh:
                if b"agentic-mercy oomguard launcher" not in fh.read(512):
                    return found
    return None


@pytest.mark.skipif(_real_claude() is None, reason="no real claude binary on PATH")
def test_the_launcher_knows_every_command_of_claude():
    """A command it does not know gets `--model` in front and fails."""
    out = subprocess.run([_real_claude(), "--help"], capture_output=True, text=True, timeout=60).stdout
    commands = out.split("Commands:", 1)[1] if "Commands:" in out else ""
    words = {w for line in commands.splitlines() if re.match(r"^  [a-z]", line) for w in line.split()[0].split("|")} - {"help"}
    assert words, out[-500:]
    branch = re.search(r'case "\$\{1:-\}" in[^\n]*\n\s*([^)]+)\)', WRAPPER.read_text(encoding="utf-8"))
    known = set(branch[1].split("|")) if branch else set()
    assert words <= known, sorted(words - known)


def test_a_new_plan_in_a_newer_login_is_noticed(pc):
    home, env = pc
    tier(home)  # detected long ago
    (home / ".claude" / ".credentials.json").write_text(
        json.dumps({"claudeAiOauth": {"subscriptionType": "pro", "rateLimitTier": "default_claude_pro"}}), encoding="utf-8")
    state = home / ".claude" / "state"
    line = real(launch(env, CLAUDE_HOOK_STATE_DIR=str(state)).stdout)  # the variable keeps the detector from rendering settings
    assert "--model sonnet" in line and "opus" not in line
    assert json.loads((state / "plan-tier.json").read_text(encoding="utf-8"))["tier"] == "pro"


def test_the_doctor_can_ask_what_would_be_started(pc):
    home, env = pc
    tier(home)
    out = launch(env, "--version", CLAUDE_LAUNCHER_PRINT_ARGV="1").stdout.splitlines()
    assert out[1:] == ["--model", "opus", "--version"] and out[0].endswith("/fakebin/claude")
    assert not (home / ".claude" / "state" / "launch-caps").exists()
