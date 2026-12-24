"""The dispatcher: what one answer comes out of many links, and what happens when a link or the dispatcher itself breaks."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
import dispatch  # noqa: E402

CHAINS = json.loads(dispatch.CONFIG.read_text(encoding="utf-8"))["chains"]


@pytest.fixture
def link(tmp_path):
    def make(name, body, **fields):
        (tmp_path / f"{name}.py").write_text("import json, sys\n\ndef main():\n    p = json.load(sys.stdin)\n    " + body.replace("\n", "\n    ") + "\n", encoding="utf-8")
        return {"id": name, "cmd": ["{PY}", str(tmp_path / f"{name}.py")], **fields}
    return make


def decide(kind, reason="because"):
    return f'print(json.dumps({{"hookSpecificOutput": {{"permissionDecision": "{kind}", "permissionDecisionReason": "{reason}"}}}}))'


def run(*links, event="pre-tool-use", tool="Bash", command="ls"):
    return dispatch.run_chain(event, {"session_id": "d", "tool_name": tool, "tool_input": {"command": command}}, list(links))


def test_a_later_deny_wins_over_an_ask_and_ends_the_chain(link):
    out = run(link("a", decide("ask")), link("b", decide("deny", "no")), link("c", "raise SystemExit('must not run')", fail="closed"))
    assert out["hookSpecificOutput"]["permissionDecisionReason"] == "no"
    assert run(link("d", decide("ask")), link("e", "return 0"))["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_one_question_names_what_every_gate_asks_about(link):
    """`git push origin main && ssh h 'docker compose up -d'`: his one click counts for both."""
    out = run(link("a", decide("ask", "This push lands on main.")), link("b", decide("ask", "")), link("c", decide("ask", "This would restart the shop.")))["hookSpecificOutput"]
    assert out["permissionDecision"] == "ask" and out["permissionDecisionReason"].split("\n") == ["This push lands on main.", "This would restart the shop."]


@pytest.mark.parametrize("crash", ["raise ValueError('x')", "return 1", "sys.exit(3)", "print('{broken')"])
def test_a_crash_denies_only_where_the_link_guards_what_cannot_be_undone(link, crash):
    assert run(link("open", crash)) == {}
    out = run(link("closed", crash, fail="closed"))["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and "closed" in out["permissionDecisionReason"]


def test_a_changed_input_is_what_the_next_link_sees(link):
    out = run(link("m", 'print(json.dumps({"hookSpecificOutput": {"updatedInput": {"command": "changed"}}}))'),
              link("n", 'print(json.dumps({"additionalContext": "saw " + p["tool_input"]["command"]}))'))
    assert out["hookSpecificOutput"] == {"hookEventName": "PreToolUse", "updatedInput": {"command": "changed"}, "additionalContext": "saw changed"}


def test_links_run_for_their_tool_and_command_only(link):
    hit = link("t", decide("deny"), tools="Bash|PowerShell", command_re=r"\bgit\b")
    assert run(hit) == {} and run(hit, tool="Write", command="git x") == {} and run(hit, tool="BashOutput", command="git x") == {}
    assert run(hit, command="git push") and run(hit, tool="PowerShell", command="git push")


def test_context_is_joined_and_stays_under_what_claude_code_shows(link):
    out = run(link("x", 'print("one\\n" * 1500)'), link("y", 'print("two\\n" * 1500)'))["hookSpecificOutput"]["additionalContext"]
    assert out.startswith("one") and "two" in out and len(out) < 8000


def test_stop_events_answer_at_the_top_level(link):
    out = run(link("s", 'print(json.dumps({"decision": "block", "reason": "open"}))'), event="stop")
    assert out == {"decision": "block", "reason": "open"}
    assert run(link("n", 'print(json.dumps({"systemMessage": "note"}))'), event="stop") == {"systemMessage": "note"}


def test_unreadable_input_is_an_error_that_the_settings_entry_can_turn_into_a_block():
    p = subprocess.run([sys.executable, str(HOOKS / "dispatch.py"), "pre-tool-use"], input="not json", capture_output=True, text=True, timeout=30)
    assert p.returncode == 1 and p.stdout == ""


# --- the shipped list ---------------------------------------------------------------------------------------------- #
LINKS = [(event, one) for event, chain in CHAINS.items() for one in chain]


@pytest.mark.parametrize("event, one", LINKS, ids=[f"{e}:{one['id']}" for e, one in LINKS])
def test_every_link_is_a_script_with_known_fields(event, one):
    assert event in dispatch.EVENTS and set(one) <= {"id", "cmd", "tools", "command_re", "near_config", "opens", "async", "fail", "_note"}
    assert dispatch._script(one)[0].is_file() and one["cmd"][0] == "{PY}" and one.get("fail") in (None, "closed")
    re.compile(one.get("tools", "") + one.get("command_re", ""))
    if one.get("tools"):
        assert bool(re.fullmatch(one["tools"], "Bash")) == bool(re.fullmatch(one["tools"], "PowerShell"))


def test_ids_are_unique_and_what_has_no_undo_fails_closed():
    ids = [(e, one["id"]) for e, one in LINKS]
    assert len(ids) == len(set(ids))
    assert {one["id"] for _, one in LINKS if one.get("fail") == "closed"} == {"dangerous-bash-gate", "production-gate"}


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
@pytest.mark.parametrize("command", ["git reset --hard HEAD~5", "git push --force origin main", r"Remove-Item -Recurse -Force D:\x", "rd /s /q x"])
def test_the_whole_chain_denies_what_destroys(tool, command):
    out = dispatch.run_chain("pre-tool-use", {"session_id": f"w{tool}{command}", "tool_name": tool, "tool_input": {"command": command}, "cwd": "/"}, CHAINS["pre-tool-use"])
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("command", ["ls -la", "npm test", "git status", "rg foo src/a.ts", "ssh h 'docker ps'"])
def test_ordinary_commands_pass_without_a_word(command):
    chain = [one for one in CHAINS["pre-tool-use"] if one["id"] != "memory-note-shell"]
    assert dispatch.run_chain("pre-tool-use", {"session_id": "o", "tool_name": "Bash", "tool_input": {"command": command}, "cwd": "/"}, chain) == {}
