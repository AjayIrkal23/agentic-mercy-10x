"""subagent-context.py (SubagentStart): short facts, and only for the agents they concern."""
from __future__ import annotations

import importlib.util
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
spec = importlib.util.spec_from_file_location("subagent_context", HOOKS / "subagent-context.py")
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)

COVERED = "This repository is indexed in jcodemunch as Owner/proj, 29,009 of 29,009 files."
MODE = "Every subagent runs on opus for this session, until the owner changes it."


@pytest.fixture
def world(monkeypatch):
    """A repository with an index, a mode in force and critical memory: the longest text there is."""
    state = SimpleNamespace(level="crit", mem_available_mb=900)
    monkeypatch.setitem(sys.modules, "lib.coverage", SimpleNamespace(line=lambda root: COVERED))
    monkeypatch.setitem(sys.modules, "lib.mcp_ids", SimpleNamespace(project_root=lambda cwd: Path("/r") if cwd else None))
    monkeypatch.setitem(sys.modules, "lib.model_intent",
                        SimpleNamespace(active=lambda sid, cwd: {"model": "opus"}, describe=lambda mode: MODE if mode else ""))
    monkeypatch.setitem(sys.modules, "lib.memwatch_state", SimpleNamespace(read=lambda stale_s: state))
    import lib
    for name in ("coverage", "mcp_ids", "model_intent", "memwatch_state"):
        monkeypatch.setattr(lib, name, sys.modules[f"lib.{name}"], raising=False)
    return state


def told(kind) -> str:
    return sc.build({"agent_type": kind, "session_id": "s", "cwd": "/r"})


def test_who_hears_what(world):
    world.level = "ok"
    #            agent                               owner/edit coverage waits  mode
    table = {"backend-implementor-specialist":      (True,  True,  True,  False),
             "release-engineer":                    (True,  False, True,  False),
             "media-producer":                      (True,  False, True,  False),
             "frontend-uiux-designer":              (True,  True,  False, False),
             "santa-reviewer":                      (False, True,  False, False),
             "researcher":                          (False, False, False, False),
             "general-purpose":                     (True,  True,  True,  True),
             "workflow-subagent":                   (True,  True,  True,  True)}
    for kind, (writes, index, waits, mode) in table.items():
        text = told(kind)
        assert sc.TASK in text
        assert ((sc.OWNER in text), (sc.EDIT in text)) == (writes, writes), kind
        assert (COVERED in text, sc.WAIT in text, MODE in text) == (index, waits, mode), kind
        assert sc.HEAVY in text, kind  # each of them has a shell


def test_every_agent_of_ours_can_think_step_by_step_and_hears_it(world):
    ours = [p.stem for p in (HOOKS.parent / "agents").glob("*.md") if p.read_text(encoding="utf-8").startswith("---\n")]
    assert len(ours) > 10 and [kind for kind in [*ours, "general-purpose", "Plan"] if sc.THINK not in told(kind)] == []


def test_an_agent_hears_nothing_about_tools_it_does_not_have(world, tmp_path, monkeypatch):
    (tmp_path / "reader.md").write_text("---\nname: reader\ntools: Read\n---\n", encoding="utf-8")
    monkeypatch.setattr(sc, "AGENTS_DIR", tmp_path)
    assert sc.HEAVY not in told("reader") and sc.THINK not in told("reader")


def test_readers_built_into_claude_code_get_the_index_line(world):
    world.level = "ok"
    assert told("Explore") == COVERED and told("Plan").startswith(COVERED)


def test_agents_with_their_own_rules_hear_nothing(world):
    for kind in ("some-plugin:reviewer", "statusline-setup", "", None):
        assert told(kind) == ""


def test_memory_is_mentioned_only_when_it_is_critical(world):
    assert "0.9 GB free" in told("santa-reviewer")
    for level in ("warn", "ok"):
        world.level = level
        assert "GB free" not in told("santa-reviewer")


def test_the_text_stays_short(world):
    for path in sorted((HOOKS.parent / "agents").glob("*.md")):
        assert len(told(path.stem)) <= 1130, path.stem
    world.level = "ok"
    assert len(told("backend-implementor-specialist")) <= 1030


def test_a_missing_library_costs_only_its_own_line(monkeypatch):
    for name in ("coverage", "model_intent", "memwatch_state"):
        monkeypatch.setitem(sys.modules, f"lib.{name}", None)
        monkeypatch.delattr(sys.modules["lib"], name, raising=False)
    assert told("general-purpose") == "\n".join((sc.TASK, sc.THINK, sc.OWNER, sc.EDIT, sc.HEAVY, sc.WAIT))


@pytest.mark.parametrize("raw", ["", "x", "[]", "null", '{"agent_type": "../../etc/passwd"}'])
def test_strange_input_never_fails(raw, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(raw))
    assert sc.main() == 0
    json.loads(capsys.readouterr().out)
