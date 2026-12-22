"""ui-quality-autorun.py (SubagentStop): the pages an agent built are measured once, for faults a visitor would meet."""
from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import impeccable_engine, platform as plat  # noqa: E402

spec = importlib.util.spec_from_file_location("ui_quality_autorun", HOOKS / "ui-quality-autorun.py")
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)


@pytest.fixture
def run(tmp_path, monkeypatch):
    """A repository, a transcript writer and a detector that reports what the test tells it to."""
    repo = tmp_path / "app"
    (repo / ".git").mkdir(parents=True)
    log = tmp_path / "agent.jsonl"
    log.write_text("", encoding="utf-8")
    seen: list[list[str]] = []

    class Run:
        findings: list[dict] = []

        def wrote(self, rel: str, tool: str = "Write", root: Path = repo) -> str:
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x", encoding="utf-8")
            row = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": tool, "input": {"file_path": str(path)}}]}}
            with log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            return str(path)

        def stop(self, **more) -> dict:
            return ui.answer({"agent_type": "frontend-uiux-designer", "agent_transcript_path": str(log), **more})

        measured = seen

    def fake(cmd, **kw):
        seen.append(list(cmd[3:]))
        return subprocess.CompletedProcess(cmd, 0, json.dumps(Run.findings), "")

    monkeypatch.setattr(impeccable_engine, "cached_binary", lambda: tmp_path / "engine")
    monkeypatch.setattr(plat, "run", fake)
    Run.findings = [{"antipattern": "low-contrast", "file": "/x/hero.css", "snippet": "1.9:1 (need 4.5:1)"}]
    return Run()


@pytest.mark.parametrize("agent", ["frontend-uiux-designer", "frontend-implementor-specialist"])
def test_a_fault_sends_the_builder_of_a_screen_back_once(run, agent):
    page = run.wrote("src/hero.css")
    out = run.stop(agent_type=agent)
    assert out["decision"] == "block" and "low-contrast in hero.css: 1.9:1" in out["reason"]
    assert run.measured == [[page]]
    assert run.stop(agent_type=agent, stop_hook_active=True) == {}


def test_style_opinions_are_left_out(run):
    run.wrote("src/hero.css")
    type(run).findings = [{"antipattern": rule, "file": "a", "snippet": ""} for rule in ("overused-font", "side-tab", "gradient-text")]
    assert run.stop() == {}


def test_only_what_the_agent_wrote_in_the_repository(run, tmp_path):
    kept = run.wrote("src/App.tsx", "Edit")
    run.wrote("src/api.ts")
    run.wrote("dist/app.css")
    run.wrote(".claude/runs/x/draft.html")
    run.wrote("draft.html", root=tmp_path / "scratch")
    run.wrote("src/seen.css", "Read")
    Path(run.wrote("src/gone.css")).unlink()
    run.stop()
    assert run.measured == [[kept]]


def test_repeats_are_counted_and_the_list_is_cut(run):
    run.wrote("a.css")
    type(run).findings = [{"antipattern": "tiny-text", "file": f"f{i % 12}.css", "snippet": "9px"} for i in range(24)]
    reason = run.stop()["reason"]
    assert "(2 places)" in reason and "and 4 more" in reason


def test_other_agents_and_missing_pieces_are_silent(run, monkeypatch, capsys):
    run.wrote("a.css")
    assert run.stop(agent_type="backend-implementor-specialist") == {}
    monkeypatch.setattr(impeccable_engine, "cached_binary", lambda: None)
    assert run.stop() == {}
    for raw in ("", "[]", json.dumps({"agent_type": "frontend-uiux-designer", "agent_transcript_path": "/no/such"})):
        monkeypatch.setattr(sys, "stdin", io.StringIO(raw))
        assert ui.main() == 0 and json.loads(capsys.readouterr().out) == {}


def test_only_a_verified_engine_is_used(tmp_path, monkeypatch):
    monkeypatch.delenv("IMPECCABLE_BIN", raising=False)
    monkeypatch.setenv("IMPECCABLE_HOME", str(tmp_path))
    binary = tmp_path / "bin" / impeccable_engine.version() / ("impeccable.exe" if plat.IS_WINDOWS else "impeccable")
    binary.parent.mkdir(parents=True)
    binary.write_text("", encoding="utf-8")
    assert impeccable_engine.cached_binary() is None
    Path(f"{binary}.verified").write_text("ok", encoding="utf-8")
    assert impeccable_engine.cached_binary() == binary
