"""workflow-model-guard.py: a workflow in a session without the mod gets the same model rules. The changed script is really run by
node, with a stand-in for `agent()`."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
sys.path.insert(0, str(HOOKS / "tests"))
from lib import model_intent, workflow_script  # noqa: E402
from test_model_cases import importlib_guard, node  # noqa: E402

META = "export const meta = { name: 'x', description: 'a } brace', phases: [{ title: 'P' }] };\n"
SCRIPT = META + """phase('P')
const a = await agent('Build the export', { agentType: 'implementation-engineer', label: 'build:export' })
const b = await agent('Repair it', { agentType: 'implementation-engineer', label: 'fix refund rounding', schema: { type: 'object' } })
const c = await agent('Plan it', { agentType: 'planning-director', effort: 'low' })
const d = await agent('Read the files')
const e = await agent('Do it', { model: 'fable' }, 'third')
const f = await tools.agent('not ours')
return [a, b, c, d, e, f]
"""


@pytest.fixture()
def guard(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("CLAUDE_HOOK_TELEMETRY_DIR", str(tmp_path / "log"))
    monkeypatch.delenv("MERCY_MODEL_ROUTER", raising=False)
    module = importlib_guard()

    def run(tool_input, tool="Workflow", session="s1", tier=None):
        if tier:
            (tmp_path / "state").mkdir(exist_ok=True)
            (tmp_path / "state" / "plan-tier.json").write_text(json.dumps({"schema": 1, "tier": tier}), encoding="utf-8")
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "session_id": session, "cwd": str(tmp_path), "tool_input": tool_input}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        assert module.main() == 0
        return json.loads(capsys.readouterr().out).get("hookSpecificOutput", {}).get("updatedInput")

    return run


def play(script: str, types=()) -> list:
    """Runs a workflow script the way Claude Code does and returns what its agents were started with. A saved workflow that the
    script starts by name would run from its file: here it answers `from its file`."""
    body = script.replace("export const meta", "const meta", 1)
    out = node("const phase = () => {}, tools = { agent: (p) => p };\n"
               f"const args = {{ types: {json.dumps(types)} }}, workflow = async (ref) => ['from its file'];\n"
               "const agent = async (p, o, ...rest) => ({ ...o, prompt: p, rest });\n"
               f"const run = async () => {{\n{body}\n}};\nconsole.log(JSON.stringify(await run()));", "")
    return [r if isinstance(r, str) else f"{r.get('model')}/{r.get('effort')}" for r in json.loads(out)]


def test_the_agent_types_can_come_from_a_file_that_the_script_reads(guard):
    script = "const out = []\nfor (const t of args.types) out.push(await agent('x', { agentType: t }))\nreturn out"
    types = ["frontend-uiux-designer", "release-engineer", "Explore", "own-agent"]
    assert play(guard({"script": script})["script"], types) == ["opus/xhigh", "sonnet/xhigh", "sonnet/xhigh", "None/xhigh"]
    assert play(guard({"script": script}, tier="max5")["script"], types) == ["opus/medium", "sonnet/medium", "haiku/medium", "None/None"]


def test_every_agent_of_an_inline_script_gets_its_model(guard):
    got = guard({"script": SCRIPT, "args": {"x": 1}})
    assert got["args"] == {"x": 1} and got["script"].startswith(META.rstrip("\n"))
    assert play(got["script"]) == ["sonnet/xhigh", "opus/xhigh", "opus/xhigh", "sonnet/xhigh", "opus/xhigh", "not ours"]
    # on a smaller plan the level that the script names stays, also a low one
    assert play(guard({"script": SCRIPT}, tier="max5")["script"]) == ["sonnet/medium", "opus/high", "opus/low", "sonnet/medium", "opus/medium", "not ours"]


def test_his_mode_holds_in_a_workflow(guard, tmp_path):
    model_intent.note_prompt("s1", str(tmp_path), "sonnet only")
    assert {m.split("/")[0] for m in play(guard({"script": SCRIPT})["script"])[:5]} == {"sonnet"}


def test_maximum_effort_holds_in_a_workflow(guard, tmp_path):
    model_intent.note_prompt("s1", str(tmp_path), "max effort")
    assert play(guard({"script": SCRIPT})["script"])[:5] == ["sonnet/max", "opus/max", "opus/max", "sonnet/max", "opus/max"]


def test_a_project_on_opus_with_extra_effort_holds_in_a_workflow(guard, tmp_path):
    model_intent.note_prompt("s0", str(tmp_path), "use opus with xhigh effort for this project")
    assert play(guard({"script": SCRIPT}, tier="max5")["script"])[:5] == ["opus/xhigh", "opus/xhigh", "opus/low", "opus/xhigh", "opus/xhigh"]
    named = "return [await agent('x', { effort: 'max' }), await agent('y', { effort: 'low' })]"
    assert play(guard({"script": named})["script"]) == ["opus/max", "opus/low"]  # what the script names, stays
    assert play(guard({"script": named}, tier="ultra")["script"]) == ["opus/max", "opus/xhigh"]
    model_intent.note_prompt("s0", str(tmp_path), "use opus with medium effort for this project")  # his word goes below the level of his plan
    assert play(guard({"script": named})["script"]) == ["opus/max", "opus/medium"] and play(guard({"script": SCRIPT})["script"])[0] == "opus/medium"


def test_what_the_script_passes_beside_the_model_survives(guard):
    script = "const a = await agent('x', { schema: { type: 'object' }, phase: 'P' }, 'third')\nreturn [JSON.stringify(a)]"
    kept = json.loads(play(guard({"script": script})["script"])[0])
    assert (kept["schema"], kept["phase"], kept["rest"]) == ({"type": "object"}, "P", ["third"])


@pytest.mark.parametrize("where", ["by name", "by path", "of the project"])
def test_a_saved_workflow_runs_as_a_changed_copy(guard, tmp_path, monkeypatch, where):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "home"))
    folder = tmp_path / (".claude" if where == "of the project" else "home") / "workflows"
    folder.mkdir(parents=True)
    (folder / "ship.js").write_text(SCRIPT, encoding="utf-8")
    call = {"scriptPath": str(folder / "ship.js")} if where == "by path" else {"name": "ship"}
    got = guard({**call, "args": {"a": 1}})
    assert set(got) == {"script", "args"} and play(got["script"])[1] == "opus/xhigh"
    assert (folder / "ship.js").read_text(encoding="utf-8") == SCRIPT


@pytest.mark.parametrize("call", [
    {"name": "not-there"}, {"script": "return 1"}, {"script": "export const meta = { name: 'x'\nawait agent('y')"},
    {"script": SCRIPT, "resumeFromRunId": "wf_1"}, {}, {"script": 5}])
def test_left_as_it_is(guard, call):
    assert guard(call) is None


def test_a_script_that_runs_again_gets_what_holds_now(guard, tmp_path):
    """Claude Code stores the changed script and runs it again by its path."""
    kept = tmp_path / "kept.js"
    kept.write_text(guard({"script": SCRIPT})["script"], encoding="utf-8")
    assert guard({"scriptPath": str(kept)}) is None  # nothing new to say
    model_intent.note_prompt("s1", str(tmp_path), "opus only, max effort")
    assert set(play(guard({"scriptPath": str(kept)})["script"])[:5]) == {"opus/max"}
    assert guard({"script": SCRIPT}, tool="Bash") is None


def test_a_saved_workflow_that_the_script_starts_gets_the_same_rules(guard, tmp_path):
    folder = tmp_path / ".claude" / "workflows"
    folder.mkdir(parents=True)
    child = "export const meta = { name: 'check' }\nreturn await agent(args.what, { agentType: 'santa-reviewer' })\n"
    (folder / "check.js").write_text(child, encoding="utf-8")
    script = "const a = await workflow('check', { what: 'the diff' })\nconst b = await agent('x', { agentType: 'santa-reviewer' })\nreturn [a, b, ...await workflow('not-saved')]"
    assert play(guard({"script": script})["script"]) == ["sonnet/xhigh", "sonnet/xhigh", "from its file"]
    model_intent.note_prompt("s1", str(tmp_path), "opus only, max effort")
    assert play(guard({"script": script})["script"]) == ["opus/max", "opus/max", "from its file"]
    assert play(guard({"script": "return [await workflow('check', { what: 'x' })]"})["script"]) == ["opus/max"]  # it starts no agent itself


def test_a_prompt_text_with_the_word_agent_stays_as_it_is(guard):
    script = "const a = await agent('Ask each agent (one per folder), then call workflow(\"x\")')\nreturn [a.prompt]"
    assert play(guard({"script": script})["script"]) == ["Ask each agent (one per folder), then call workflow(\"x\")"]


def test_with_the_mod_there_is_nothing_to_do(guard, monkeypatch):
    monkeypatch.setenv("MERCY_MODEL_ROUTER", "s1")
    assert guard({"script": SCRIPT}) is None
    assert guard({"script": SCRIPT}, session="a-child-session") is not None  # the variable of a parent session does not count


@pytest.mark.parametrize("script,end", [("await agent('x')", 0), (META, len(META) - 1), ("export const meta = {a: '}', b: `}`, c: \"\\\"}\"}\nrest", 46),
                                        ("export const meta = {a: 1", None)])
def test_where_the_meta_block_ends(script, end):
    assert workflow_script.meta_end_index(script) == end
