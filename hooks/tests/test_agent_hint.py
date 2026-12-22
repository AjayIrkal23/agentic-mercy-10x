"""lib/agent_hint.py, the optional line that names one agent. Goes together with the module if phase 6 drops it."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

import prompt_hook as X  # noqa: E402
from lib import agent_hint as H, prompt_text as P  # noqa: E402


def kind(prompt: str) -> str:
    own = P.plain(P.own_words(prompt))
    return H.kind(own, all(asked for _, asked in P.clauses(own)), prompt.count("[Image #"))


@pytest.mark.parametrize("prompt, expected", [
    ("this section looks so bad ewww please make it proper", "design"),
    ("i dont like the ui of the driver page make it more modern", "design"),
    ("on mobile this page does not look good please fix it", "design"),
    ("now redesign the pricing page properly end to end", "design"),
    ("when i save the entry its not showing in the list please check", "debug"),
    ("same error still please check why the upload fails", "debug"),
    ("there is a serious issue in the phone app it closes when i press back", "debug"),
    ("now audit my whole backend and tell me what is missing", "audit"),
    ("move everything from the old server to the new vps and setup coolify there for all three apps please", "release"),
    ("start the fire video same standard and same rules frame by frame", "media"),
    ("do a deep research on how others solve the location tracking on phones", "research"),
])
def test_clear_work_gets_its_agent(prompt, expected):
    assert kind(prompt) == expected


@pytest.mark.parametrize("prompt", [
    "status ?", "continue", "yess finish it properly end to end", "is the audit done ?", "what is a good design for this page ?",       # nothing to start
    "make the logo bigger", "change the text of this button to save", "make the heading bold and reduce the padding of the card",     # small edits
    "add a new export button in the reports page with the date filter",                                                                # a feature
    "commit and push it to dev", "deploy it",                                                                                         # small operations
    '<pasted_content id="1">the page looks so bad, redesign it</pasted_content id="1">', "● The upload is not working\n● audit the whole app",
    "the export is not working, and i want a new page for the vendors with search and filters, and implement the invoice mail",    # several requests
])
def test_everything_else_gets_silence(prompt):
    assert kind(prompt) == ""


@pytest.fixture
def ask(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(X, "_needs_login", lambda: set())
    real = X._json
    monkeypatch.setattr(X, "_json", lambda path: {"agent_hint": True} if path.name == "prompt_hook.config.json" else real(path))
    return lambda prompt: [line for line in X.facts({"session_id": "h", "cwd": "", "prompt": prompt}) if line != X.THINK]


def test_it_is_shipped_switched_off():
    assert json.loads((HOOKS / "prompt_hook.config.json").read_text(encoding="utf-8")) == {"agent_hint": False}


def test_one_line_that_states_a_fact_and_the_same_agent_for_more_of_the_same(ask):
    said = ask("this section looks so bad ewww please make it proper and attractive")
    assert said == ["This looks like a screen that has to look better; frontend-uiux-designer is made for it."]
    assert ask("continue") == [] and ask("status ?") == []
    assert ask("same for the about page also") == said
    assert ask("commit and push it to git") == [] and ask("make the text a bit smaller") == []


def test_a_new_task_forgets_the_agent(ask):
    ask("this section looks so bad ewww please make it proper and attractive")
    ask("now what i want is an export of the attendance per site with the total hours and the overtime in one sheet for the client")
    assert ask("same for the salary list also") == []
