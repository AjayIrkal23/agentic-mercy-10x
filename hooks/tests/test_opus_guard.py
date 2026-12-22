"""opus-guard.py as Claude Code runs it: a payload on stdin, an answer on stdout, the log beside it. The rules themselves are in
test_model_cases.py."""
from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import model_intent, model_mode, model_state, spawn_ledger  # noqa: E402

GUARD = HOOKS / "opus-guard.py"


@pytest.fixture()
def guard(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("CLAUDE_HOOK_TELEMETRY_DIR", str(tmp_path / "log"))
    monkeypatch.delenv("CLAUDE_HOOK_DOCTOR", raising=False)
    spec = importlib.util.spec_from_file_location("opus_guard_under_test", GUARD)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def run(tool_input=None, **payload):
        base = {"hook_event_name": "PreToolUse", "tool_name": "Agent", "session_id": "s1", "cwd": str(tmp_path), "tool_use_id": "t1",
                "tool_input": tool_input or {}}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({**base, **payload})))
        assert module.main() == 0
        return json.loads(capsys.readouterr().out).get("hookSpecificOutput", {})

    return run


def rows(tmp_path):
    return [json.loads(x) for x in (tmp_path / "log" / "s1.model-routing.jsonl").read_text(encoding="utf-8").splitlines()]


CALL = {"subagent_type": "backend-implementor-specialist", "description": "Add CSV export", "prompt": "Build it", "name": "csv"}


def test_it_sets_model_effort_and_title_and_keeps_every_other_field(guard, tmp_path):
    out = guard(CALL)
    assert out["updatedInput"] == {**CALL, "model": "sonnet", "effort": "xhigh", "description": "[sonnet] Add CSV export"}
    assert out["permissionDecision"] == "allow" and "additionalContext" not in out  # nothing worth telling the lead
    assert rows(tmp_path)[0] | {"ts": 0} == {
        "ts": 0, "event": "asked", "tool_use_id": "t1", "agent": "backend-implementor-specialist", "asked": None, "model": "sonnet",
        "effort": "xhigh", "why": "role impl", "tier": "ultra", "usage_guard": False, "mode": None}


def test_a_model_name_in_the_title_is_no_choice(guard):
    """The lead copies "[sonnet] ..." from earlier titles; only the `model` field is its choice."""
    out = guard({**CALL, "description": "[sonnet] Fix the refund rounding"})
    assert (out["updatedInput"]["model"], out["updatedInput"]["description"]) == ("opus", "[opus] Fix the refund rounding")
    assert "refund" in out["additionalContext"]


def plan(tmp_path, tier):
    (tmp_path / "state").mkdir(exist_ok=True)
    (tmp_path / "state" / "plan-tier.json").write_text(json.dumps({"schema": 1, "tier": tier}), encoding="utf-8")


def test_the_lead_can_raise_a_worker_and_set_an_effort(guard, tmp_path):
    """On the largest plan it only raises the effort, elsewhere it sets it."""
    for tier, runs in (("ultra", ["xhigh", "xhigh", "max"]), ("max5", ["low", "xhigh", "max"])):
        plan(tmp_path, tier)
        out = [guard({**CALL, "model": "opus", "effort": level})["updatedInput"] for level in ("low", "xhigh", "max")]
        assert [(o["model"], o["effort"]) for o in out] == [("opus", e) for e in runs]


def test_in_a_pinned_project_the_effort_on_the_call_counts(guard, tmp_path):
    """One project of his: every agent on Opus, with extra effort."""
    plan(tmp_path, "max5")
    (tmp_path / ".git").mkdir()
    assert model_state.set_pin(str(tmp_path), "opus")
    asked = [{**CALL, "effort": "xhigh"}, {**CALL, "subagent_type": "Explore", "effort": "xhigh"}, {**CALL, "model": "sonnet", "effort": "xhigh"}, CALL]
    assert [(o["model"], o["effort"]) for o in (guard(c)["updatedInput"] for c in asked)] == [("opus", "xhigh")] * 3 + [("opus", "medium")]


def test_maximum_effort_reaches_every_agent_whatever_the_call_says(guard, tmp_path):
    calls = [CALL, {**CALL, "effort": "low"}, {**CALL, "subagent_type": "Explore"}, {**CALL, "description": "Fix the refund rounding"}]
    stranger = {**CALL, "subagent_type": "some-plugin:agent"}
    # he set the session to max; a lower level is only the default of the main session
    assert {guard(c, effort={"level": "max"})["updatedInput"]["effort"] for c in [*calls, stranger]} == {"max"}
    for tier, runs in (("max5", ["medium", "low", "medium", "high"]), ("ultra", ["xhigh"] * 4)):
        plan(tmp_path, tier)
        assert [guard(c, effort={"level": "low"})["updatedInput"]["effort"] for c in calls] == runs
    model_intent.note_prompt("s1", str(tmp_path), "max effort please")
    assert {guard(c, effort={"level": "medium"})["updatedInput"]["effort"] for c in [*calls, stranger]} == {"max"}
    assert guard(stranger)["updatedInput"] == {**stranger, "effort": "max"}  # its model stays its own
    assert rows(tmp_path)[-1]["effort"] == "max"
    model_intent.note_prompt("s1", str(tmp_path), "normal effort")
    assert guard(CALL, effort={"level": "max"})["updatedInput"]["effort"] == "xhigh"  # his word stands above the level he picked before


def test_fable_needs_his_word(guard, tmp_path):
    asked = {**CALL, "model": "fable"}
    out = guard(asked)
    assert out["updatedInput"]["model"] == "opus" and "opus" in out["additionalContext"]
    model_intent.note_prompt("s1", str(tmp_path), "use fable for the hard ones")
    assert guard(asked)["updatedInput"]["model"] == "fable"


def test_his_only_mode_reaches_every_agent_type(guard, tmp_path):
    model_intent.note_prompt("s1", str(tmp_path), "opus only")
    for kind in ("general-purpose", "Explore", "some-plugin:agent", ""):
        assert guard({**CALL, "subagent_type": kind, "model": "haiku"})["updatedInput"]["model"] == "opus"
    model_intent.note_prompt("s1", str(tmp_path), "sonnet only")
    assert guard({**CALL, "subagent_type": "frontend-uiux-designer"})["updatedInput"]["model"] == "sonnet"


def test_a_pin_from_before_this_version_still_counts(guard, tmp_path):
    folder = tmp_path / "state" / "model-modes"
    folder.mkdir(parents=True)
    (folder / model_state.repo_key(tmp_path)).write_text("opus\n", encoding="utf-8")
    assert guard(CALL)["updatedInput"]["model"] == "opus"


def test_the_usage_guard_steps_down_what_nobody_asked_for(guard, tmp_path, monkeypatch):
    from lib import usage_guard

    monkeypatch.setattr(usage_guard, "state", lambda: {"active": True})
    assert guard({**CALL, "subagent_type": "planning-director"})["updatedInput"]["model"] == "sonnet"
    assert guard({**CALL, "description": "Fix the refund rounding"})["updatedInput"]["model"] == "opus"


def test_a_fork_keeps_the_model_of_its_parent(guard):
    assert guard({**CALL, "subagent_type": "fork"}) == {}


def test_critical_work_raises_an_agent_that_the_policy_does_not_list(guard, tmp_path):
    stranger = {**CALL, "subagent_type": "some-plugin:agent"}
    assert guard(stranger)["updatedInput"] == {**stranger, "effort": "xhigh"}  # on the largest plan it thinks as hard as the others
    plan(tmp_path, "max5")
    assert guard(stranger) == {}
    assert guard({**stranger, "description": "Fix the refund rounding"})["updatedInput"]["model"] == "opus"


def test_after_a_failure_the_next_agent_for_the_same_file_runs_on_opus(guard, tmp_path):
    run = tmp_path / "agent-a1.jsonl"
    step = {"type": "assistant", "effort": "medium", "message": {"model": "claude-sonnet-5-6", "content": [
        {"type": "tool_use", "name": "Edit", "input": {"file_path": "/r/src/cart/total.ts"}}]}}
    run.write_text(json.dumps(step, separators=(",", ":")) + "\n", encoding="utf-8")
    run.with_suffix(".meta.json").write_text('{"description": "Add totals", "toolUseId": "t0"}', encoding="utf-8")
    assert guard(hook_event_name="SubagentStop", tool_name=None, agent_id="a1", agent_type="implementation-engineer", agent_transcript_path=str(run),
                 model="claude-opus-5-6", effort={"level": "low"}, last_assistant_message="done") == {}
    # the log says what answered, not what the hook was told
    assert rows(tmp_path)[-1] | {"ts": 0} == {"ts": 0, "event": "answered", "tool_use_id": "t0", "agent_id": "a1",
                                              "agent": "implementation-engineer", "model": "claude-sonnet-5-6", "effort": "medium"}
    retry = {**CALL, "prompt": "Repair src/cart/total.ts"}
    assert guard(retry)["updatedInput"]["model"] == "sonnet"
    spawn_ledger.prompt("s1", "still not fixed", False)
    assert guard(retry)["updatedInput"]["model"] == "opus"
    assert guard(CALL)["updatedInput"]["model"] == "sonnet"  # other work is not touched


def test_the_summary_of_a_compaction_is_no_agent(guard, tmp_path):
    """Claude Code ends it with the same event, without an agent type. Taken for a run it would catch the verdict of the next judge."""
    assert guard(hook_event_name="SubagentStop", tool_name=None, agent_id="c1", agent_type="", last_assistant_message="<summary>") == {}
    assert not (tmp_path / "log").exists() and not (tmp_path / "state" / "spawn-ledger").exists()


def test_what_it_does_not_understand_it_leaves_alone(guard, monkeypatch, capsys):
    assert guard(tool_name="Bash") == {}
    cp = subprocess.run([sys.executable, str(GUARD)], input="not json", capture_output=True, text=True,
                        env={**os.environ, "CLAUDE_HOOK_DOCTOR": "1"})
    assert (cp.returncode, cp.stdout.strip()) == (0, "{}")
    monkeypatch.setattr(model_mode, "load_policy", lambda: {})  # an unreadable policy
    assert guard(CALL) == {}


def test_a_dry_run_of_the_doctor_writes_no_log(guard, tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_DOCTOR", "1")
    guard(CALL)
    assert not (tmp_path / "log").exists()


def test_the_mark_of_his_task_counts_for_the_one_who_judges_it(guard, tmp_path):
    (tmp_path / "state").mkdir()
    mark = tmp_path / "state" / "s1.turn.json"  # written by prompt_hook.py
    review = {"subagent_type": "santa-reviewer", "description": "Review the whole feature", "prompt": "Read the diff"}
    for text, model in (('{"task": {"critical": ["payment"]}}', "opus"), ('{"task": {"critical": []}}', "sonnet"), ("{ nope", "sonnet"), ("[]", "sonnet")):
        mark.write_text(text, encoding="utf-8")
        assert guard(review)["updatedInput"]["model"] == model, text
        assert guard(CALL)["updatedInput"]["model"] == "sonnet"  # one part of a critical task is not critical by itself
