"""From his sentence to the model and effort of the next agent, through the real hooks: prompt_hook.py, opus-guard.py and the status
line. The sentences are written in his style, none is his."""
from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
import prompt_hook  # noqa: E402
from lib import model_state  # noqa: E402

AGENTS = {"builder": ("backend-implementor-specialist", "Add CSV export"), "refund": ("backend-implementor-specialist", "Fix the refund rounding"),
          "designer": ("frontend-uiux-designer", "Restyle the header"), "docs": ("general-purpose", "Update the guide"),
          "reader": ("Explore", "Find the export code"), "reviewer": ("santa-reviewer", "Review the export"), "stranger": ("some-plugin:own-agent", "Do its job")}
LONG = "now build a page where a customer can change the address, the phone number and the delivery time, with a preview"  # a new task


class Session:
    def __init__(self, tmp_path, monkeypatch, capsys):
        self.state, self.repo, self.sid, self._patch, self._capsys = tmp_path / "state", tmp_path / "repo", "s1", monkeypatch, capsys
        (self.repo / ".git").mkdir(parents=True)
        self.state.mkdir()
        self.transcript = tmp_path / "t.jsonl"
        self.transcript.write_text("", encoding="utf-8")
        self.minutes = 0
        monkeypatch.setattr(model_state, "time", SimpleNamespace(time=lambda: time.time() + 60 * self.minutes))
        self.cwd = self.repo
        spec = importlib.util.spec_from_file_location("opus_guard_e2e", HOOKS / "opus-guard.py")
        self.guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.guard)

    def plan(self, tier):
        (self.state / "plan-tier.json").write_text(json.dumps({"schema": 1, "tier": tier}), encoding="utf-8")

    def say(self, *texts):
        """What the hook answers to the last of them, without the line that every prompt with work in it gets. A number: so many minutes go by."""
        for text in texts:
            if isinstance(text, int):
                self.minutes += text
                continue
            lines = prompt_hook.facts({"hook_event_name": "UserPromptSubmit", "session_id": self.sid, "cwd": str(self.cwd), "prompt": text,
                                       "transcript_path": str(self.transcript)})
        return " ".join(line for line in lines if line != prompt_hook.THINK)

    def agent(self, who, **call):
        kind, title = AGENTS[who]
        asked = {"subagent_type": kind, "description": title, "prompt": "Do it", **call}
        self._patch.setattr(sys, "stdin", io.StringIO(json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Agent", "session_id": self.sid,
                                                                  "cwd": str(self.cwd), "tool_use_id": "t", "tool_input": asked})))
        self._capsys.readouterr()
        self.guard.main()
        out = json.loads(self._capsys.readouterr().out).get("hookSpecificOutput", {})
        got, self.told = {**asked, **out.get("updatedInput", {})}, out.get("additionalContext", "")  # `told`: what the lead hears about this call
        return f"{got.get('model', '-')}/{got.get('effort', '-')}"

    def statusline(self, level, model="claude-opus-5-6"):
        data = {"session_id": self.sid, "model": {"id": model, "display_name": "Opus"}, "effort": {"level": level}}
        return subprocess.run([sys.executable, str(HOOKS.parent / "scripts" / "statusline.py")], input=json.dumps(data), capture_output=True, text=True,
                              encoding="utf-8", timeout=30, check=True).stdout

    def start(self, source, sid):
        """A SessionStart; what the model is told then."""
        self.sid = sid
        data = {"hook_event_name": "SessionStart", "source": source, "session_id": sid, "cwd": str(self.cwd)}
        return subprocess.run([sys.executable, str(HOOKS / "session-start.py")], input=json.dumps(data), capture_output=True, text=True,
                              encoding="utf-8", timeout=30, check=True).stdout

    def scheduled(self, tool, prompt, part=slice(None)):
        row = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "x", "name": tool, "input": {"prompt": prompt}}]}}
        with open(self.transcript, "a", encoding="utf-8") as fh:
            fh.write((json.dumps(row, separators=(",", ":")) + "\n")[part])


@pytest.fixture()
def he(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("CLAUDE_HOOK_TELEMETRY_DIR", str(tmp_path / "log"))
    monkeypatch.setenv("NO_COLOR", "1")
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    for name in ("CLAUDE_HOOK_DOCTOR", "CLAUDE_CONFIG_DIR", "CLAUDE_PROJECT_DIR"):
        monkeypatch.delenv(name, raising=False)
    return Session(tmp_path, monkeypatch, capsys)


# --- models ----------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("tier,says,runs", [
    ("ultra", ["dont use sonnet"], {"builder": "opus/xhigh", "refund": "opus/xhigh", "designer": "opus/xhigh", "docs": "opus/xhigh"}),
    ("max5", ["dont use sonnet"], {"builder": "opus/medium", "refund": "opus/high", "reader": "haiku/medium"}),  # what never ran on it stays
    ("max5", ["dont use haiku"], {"reader": "sonnet/medium", "builder": "sonnet/medium"}),
    ("ultra", ["never use opus again", LONG], {"designer": "sonnet/xhigh", "refund": "sonnet/xhigh"}),  # down, because nothing he allows is above
    ("ultra", ["opus only", "dont use opus for the readme", LONG], {"builder": "opus/xhigh"}),
    ("ultra", ["dont use sonnet", "use sonnet for the docs"], {"builder": "opus/xhigh", "docs": "opus/xhigh"}),  # a part: test_words_for_a_part.py
    ("ultra", ["opus only", "set the default selection of the dropdown to today"], {"builder": "opus/xhigh"}),
    ("ultra", ["use opus and build the settings page", "the same for the other page too"], {"builder": "opus/xhigh"}),
    # a model for a task: a longer word soon after it is about the same work, and nobody can tell for sure
    ("ultra", ["use opus and build the settings page", LONG], {"builder": "opus/xhigh"}),
    ("ultra", ["use opus and build the settings page", 50, "go on", 50, LONG], {"builder": "opus/xhigh"}),  # he was never away for an hour
    ("ultra", ["use opus and build the settings page", 61, LONG], {"builder": "sonnet/xhigh"}),
    ("ultra", ["use opus and build the settings page", 61, "once all of it is done open the page on a phone and tell me what still looks wrong there"], {"builder": "opus/xhigh"}),
    ("ultra", ["use opus and build the settings page", 61, "what these changes still need is a proper empty state, a loading state and a clear error"], {"builder": "opus/xhigh"}),
    ("ultra", ["use sonnet for this small one", 5, LONG], {"refund": "sonnet/xhigh"}),
    ("ultra", ["use sonnet for this small one", 11, LONG], {"refund": "opus/xhigh"}),  # it would hold critical work down
    ("ultra", ["opus only", "use sonnet for this", LONG], {"builder": "opus/xhigh"}),  # his standing order is back at once
    ("ultra", ["dont use sonnet", "use sonnet for this", LONG], {"builder": "opus/xhigh"}),
    ("ultra", ["opus only", "use fable for this section", 5, LONG], {"builder": "fable/xhigh"}),  # above it, so in doubt it stays as well
    ("ultra", ["opus only", "use fable for this section", 61, LONG], {"builder": "opus/xhigh"}),
    ("ultra", ["use opus for this project", "use fable for this section", 5, LONG], {"builder": "fable/xhigh"}),
    ("ultra", ["change all agents from sonnet to opus", LONG], {"builder": "opus/xhigh"}),
    ("ultra", ["opus only", "no more opus only"], {"builder": "sonnet/xhigh"}),
    ("ultra", ["turn on opus only mode", LONG], {"builder": "opus/xhigh"}),
    ("ultra", ["dont run everything on opus"], {"builder": "sonnet/xhigh", "refund": "opus/xhigh", "reader": "sonnet/xhigh"}),
    ("ultra", ["opus only", "dont use opus for everything"], {"builder": "sonnet/xhigh", "reader": "sonnet/xhigh"}),
    ("ultra", ["fable only for the hero section"], {"builder": "sonnet/xhigh", "designer": "opus/xhigh"}),
    ("ultra", ["opus only", "no more opus only, use sonnet for this", LONG], {"builder": "sonnet/xhigh"}),  # what he ended stays ended
    ("ultra", ["opus only", "back to normal, use fable for the plan"], {"builder": "sonnet/xhigh"}),
    ("ultra", ["opus only", "stop opus only mode, sonnet only now", LONG], {"refund": "sonnet/xhigh"}),
    ("ultra", ["opus only", "everything is back to normal now, the upload works again"], {"builder": "opus/xhigh"}),
    ("ultra", ["opus only", "dont turn off opus only", LONG], {"builder": "opus/xhigh"}),
    ("ultra", ["please dont move them to opus"], {"builder": "sonnet/xhigh", "refund": "sonnet/xhigh"}),
    ("ultra", ["you dont have to use opus"], {"builder": "sonnet/xhigh", "refund": "opus/xhigh"}),
    ("max5", ["dont use haiku", "opus only", "no more opus only"], {"builder": "sonnet/medium", "reader": "sonnet/medium"}),
    ("pro", ["fable only"], {"builder": "opus/medium"})])
def test_what_the_next_agents_run_on(he, tier, says, runs):
    he.plan(tier)
    he.say(*says)
    assert {who: he.agent(who) for who in runs} == runs


@pytest.mark.parametrize("row,ago,stays", [
    ({"stop_reason": "tool_use"}, 80, True), ({"stop_reason": "end_turn"}, 80, False), ({"stop_reason": "tool_use"}, 900, False), ({}, 80, False), (None, 0, False)])
def test_what_he_says_while_claude_is_at_work_is_about_that_work(he, row, ago, stays):
    he.say("use opus and build the settings page", 90)
    if row is not None:  # the newest thing Claude wrote, so many minutes ago; a row of an agent says nothing about the turn
        when = (datetime.now(timezone.utc) - timedelta(minutes=ago)).isoformat()
        rows = [{"type": "assistant", "timestamp": when, "message": row}, {"type": "assistant", "isSidechain": True, "message": {"stop_reason": "end_turn"}}, {"type": "user"}]
        he.transcript.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows), encoding="utf-8")
    he.say(LONG)
    assert he.agent("builder") == ("opus/xhigh" if stays else "sonnet/xhigh")


def test_a_clear_word_for_the_task_stays_above_a_mention(he):
    he.say("use fable for this")
    he.say("now build a page where a customer can change the address and the phone number, it needs taste, maybe fable")
    assert he.agent("builder") == "fable/xhigh"


def test_a_model_that_the_lead_names_counts_unless_he_banned_it(he):
    he.say("dont use sonnet")
    assert (he.agent("builder", model="opus"), he.agent("builder", model="sonnet"), he.agent("reader", model="haiku")) == ("opus/xhigh", "opus/xhigh", "haiku/xhigh")


def test_the_lead_hears_of_a_ban_and_of_no_model_he_did_not_name(he):
    told = he.say("dont use sonnet")
    assert "sonnet" in told and not any(m in told for m in ("haiku", "opus", "fable"))
    assert he.say("continue") == ""  # said once


def test_an_agent_of_a_project_or_a_plugin_keeps_its_own_file(he):
    he.plan("max5")
    assert he.agent("stranger") == "-/-"
    he.say("opus only")
    assert he.agent("stranger") == "opus/-"


# --- effort ------------------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("says,level", [
    (["fix the header"], "xhigh"), (["max effort"], "max"), (["restart all sub agents on max"], "max"), (["remove max effort from the agents"], "xhigh"),
    (["max effort", "turn off max effort"], "xhigh"), (["max effort", "too slow, go to medium"], "medium"), (["max effort", "use high effort now"], "high"),
    (["max effort", LONG], "max"), (["max effort", "dont turn off max effort"], "max"), (["max effort", "dont go down to medium"], "max"),
    (["max effort", "back to normal but keep max effort"], "max"), (["max effort", "back to normal"], "xhigh"), (["use medium effort", "normal effort"], "xhigh"),
    (["max effort", "everything is back to normal now, the upload works again"], "max")])
def test_what_effort_the_next_agents_get(he, says, level):
    he.say(*says)
    assert {he.agent(who).split("/")[1] for who in AGENTS} == {level}  # a kind of agent that nobody listed, too


@pytest.mark.parametrize("words,on_the_call,runs", [
    ("", "low", "xhigh"), ("", "medium", "xhigh"), ("", "max", "max"),  # the lead can only raise it
    ("use medium effort", "max", "medium"), ("use low effort", "xhigh", "low"), ("max effort", "low", "max")])  # his word decides
def test_only_his_words_go_below_the_level_of_his_plan(he, words, on_the_call, runs):
    he.say(words)
    assert {he.agent(who, effort=on_the_call).split("/")[1] for who in AGENTS} == {runs}


def test_a_smaller_plan_gets_its_own_levels_and_not_the_ones_in_the_agent_files(he):
    he.plan("max5")
    assert [he.agent(who) for who in ("builder", "refund", "designer", "reader", "reviewer")] == ["sonnet/medium", "opus/high", "opus/medium", "haiku/medium", "sonnet/medium"]
    assert he.agent("builder", effort="low") == "sonnet/low"
    he.plan("pro")
    assert [he.agent(who) for who in ("builder", "refund", "reviewer")] == ["sonnet/medium", "opus/medium", "sonnet/low"]


def test_a_level_he_picks_later_ends_his_words(he):
    assert "effort" not in he.statusline("medium")
    he.say("max effort")
    assert "agents: max effort" in he.statusline("medium") and he.agent("builder") == "sonnet/max"
    assert "effort" not in he.statusline("low").split("agents:")[-1] and he.agent("builder") == "sonnet/xhigh"
    he.say("max effort")  # and his next word ends that one
    assert "agents: max effort" in he.statusline("low") and he.agent("builder") == "sonnet/max"


def test_the_status_line_shows_the_level_that_goes_out(he, monkeypatch):
    """With the mod his words count for the main session as well, and Claude Code goes on to report the level of /effort."""
    monkeypatch.setenv("MERCY_MODEL_ROUTER", he.sid)
    assert "Opus (medium)" in he.statusline("medium")
    he.say("max effort")
    assert "Opus (max)" in he.statusline("medium") and "agents: max effort" in he.statusline("medium")
    he.say("normal effort")
    assert "Opus (medium)" in he.statusline("medium")
    monkeypatch.setenv("MERCY_MODEL_ROUTER", "another-session")  # here the mod did not load
    he.say("max effort")
    assert "Opus (medium)" in he.statusline("medium") and "agents: max effort" in he.statusline("medium")


@pytest.mark.parametrize("session", ["the one where he says it", "a later one"])
def test_every_agent_of_a_project_on_opus_with_extra_effort(he, monkeypatch, session):
    he.plan("max5")
    monkeypatch.setenv("MERCY_MODEL_ROUTER", he.sid)
    he.say("max effort")  # his newer word ends that
    told = he.say("all agents on opus with extra effort in this project")
    if session == "a later one":
        he.sid = "s2"
        told = he.say("continue")
    assert "at least xhigh effort in this repository" in told and "this session" not in told and "effort" not in he.say("fix the header")  # said once, and not about the session
    assert {he.agent(who) for who in ("builder", "refund", "designer", "docs", "reader", "reviewer", "stranger")} == {"opus/xhigh"}
    assert [he.agent("reader", effort=e) for e in ("low", "xhigh", "max")] == ["opus/low", "opus/xhigh", "opus/max"]  # a level on the call counts
    assert "agents: opus (project), xhigh effort" in he.statusline("medium") and "Opus (medium)" in he.statusline("medium")
    he.say("use sonnet for this small one")
    assert he.agent("builder") == "sonnet/xhigh"
    he.say("normal effort")
    assert he.agent("builder") == "sonnet/medium"  # his newer word, for this session
    he.say("back to normal in this project")
    he.sid = "s3"
    assert he.agent("builder") == "sonnet/medium" and he.agent("reader") == "haiku/medium"


@pytest.mark.parametrize("words,runs", [
    ("use opus with xhigh effort for this project", {None: "xhigh", "low": "xhigh", "max": "max"}),
    ("use opus with max effort for this project", {None: "max", "low": "max", "xhigh": "max"}),
    ("use opus with medium effort for this project", {None: "medium", "low": "medium", "high": "high"})])  # his word for this project, below the level of his plan
def test_the_pin_of_a_project_on_his_plan(he, words, runs):
    he.say(words)
    he.sid = "s2"
    assert {level: {he.agent(who, **({"effort": level} if level else {})) for who in AGENTS} for level in runs} == {k: {f"opus/{v}"} for k, v in runs.items()}
    he.say("normal effort")
    assert {he.agent(who) for who in AGENTS} == {"opus/xhigh"}


def test_a_model_for_the_task_and_an_effort_are_told_as_what_they_are(he):
    told = he.say("use opus with max effort")
    assert "at least" not in told and "for this task" in told and "for this session" in told  # the model ends with the task, the effort does not
    assert he.say("use sonnet and high effort for this").count("for this task") == 2


def test_an_effort_on_the_call_survives(he):
    he.plan("max5")
    assert he.agent("builder", effort="xhigh") == "sonnet/xhigh"
    he.say("use opus for this project")
    assert he.agent("builder", effort="xhigh") == "opus/xhigh" and he.agent("builder") == "opus/medium"


def test_a_cleared_window_keeps_what_he_set_and_the_model_is_told(he, monkeypatch):
    monkeypatch.setenv("CLAUDE_PID", "4711")
    he.start("startup", "s1")
    he.say("opus only, max effort")
    told = he.start("clear", "s2")
    assert "opus" in told and "max" in told and he.agent("builder") == "opus/max"
    assert "agents: opus only, max effort" in he.statusline("medium")
    monkeypatch.setenv("CLAUDE_PID", "4712")  # another window
    assert "opus" not in he.start("startup", "s3") and he.agent("builder") == "sonnet/xhigh"


# --- text that is not his ------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("tool", ["CronCreate", "ScheduleWakeup"])
def test_a_prompt_that_claude_scheduled_sets_nothing(he, tool):
    check = "Look whether the render is done. So far: fable only for the agents, 3 of 8 films. Then deploy it to production."
    he.scheduled(tool, check)
    assert he.say(check) == "" and he.agent("builder") == "sonnet/xhigh"
    assert not (he.state / "s1.turn.json").exists() or not json.loads((he.state / "s1.turn.json").read_text(encoding="utf-8")).get("task")
    he.say("use opus and build the settings page", check)
    assert he.agent("builder") == "opus/xhigh"  # and it ends nothing
    assert "fable" in he.say("fable only for the agents")  # the same words from him count


def test_what_claude_scheduled_is_remembered_whatever_happens_to_the_transcript(he):
    check, later = "look whether the render is done. opus only for a restart", "look at the queue and delete the old jobs in production"
    he.transcript.write_text("not json\n", encoding="utf-8")
    he.scheduled("CronCreate", check)
    he.scheduled("CronCreate", later, slice(0, 90))  # this row is being written
    assert "opus" not in he.say(LONG) and he.say(check) == ""
    he.scheduled("CronCreate", later, slice(90, None))
    assert he.say(later) == ""
    for rest in (b"", b"\xff\xfe\x00\n"):  # shorter than before, unreadable, gone
        he.transcript.write_bytes(rest)
        assert he.say(check) == ""
    he.transcript.unlink()
    assert he.say(check) == ""
    he.sid = "another"
    assert "opus" in he.say(check)  # there it is his


# --- the project ------------------------------------------------------------------------------------------------------------ #
def test_a_pin_reaches_the_whole_project_also_without_git(he, tmp_path):
    films = tmp_path / "films"
    (films / "one").mkdir(parents=True)
    he.cwd = films
    he.say("use opus for this project")
    he.sid, he.cwd = "s2", films / "one"
    assert he.agent("builder") == "opus/xhigh"


def test_the_mod_finds_the_pin_when_the_session_opens_with_continue(he):
    he.say("use opus for this project")
    he.sid = "s2"
    he.say("continue")
    stored = json.loads((he.state / "model-modes" / "sessions" / "s2.json").read_text(encoding="utf-8"))
    assert stored["active"]["model"] == "opus"  # the mod reads only this file
