"""scripts/agent_costs.py on a tiny made-up transcript folder."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "agent_costs.py"
spec = importlib.util.spec_from_file_location("agent_costs", SCRIPT)
costs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(costs)


def row(key, model, agent=None, effort="medium", at="2026-12-20T10:00:00Z", **usage):
    base = {"type": "assistant", "timestamp": at, "effort": effort, "message": {"id": key, "model": model, "usage": usage}}
    return json.dumps({**base, **({"attributionAgent": agent} if agent else {})}, separators=(",", ":")) + "\n"


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    session = tmp_path / "projects" / "p" / "s1"
    (session / "subagents" / "workflows" / "wf_1").mkdir(parents=True)
    one = row("m1", "claude-opus-5-6", input_tokens=1_000_000, output_tokens=0)
    (tmp_path / "projects" / "p" / "s1.jsonl").write_text(one + one + "{ broken \"type\":\"assistant\"\n" + '{"type":"user"}\n', encoding="utf-8")
    (session / "subagents" / "agent-a.jsonl").write_text(
        row("m2", "claude-sonnet-5-6", "implementation-engineer", output_tokens=1_000_000)
        + row("m3", "claude-sonnet-5-6", "implementation-engineer", cache_read_input_tokens=1_000_000, cache_creation_input_tokens=1_000_000,
              cache_creation={"ephemeral_1h_input_tokens": 400_000})
        + row("m2", "claude-sonnet-5-6", "implementation-engineer", output_tokens=1_000_000), encoding="utf-8")
    (session / "subagents" / "workflows" / "wf_1" / "agent-b.jsonl").write_text(
        row("m4", "claude-haiku-5-5", "Explore", input_tokens=200_000) + row("m5", "claude-new-9", "Explore", output_tokens=5)
        + row("m6", "claude-opus-5-6", "Explore", at="2020-01-01T00:00:00Z", output_tokens=9), encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    return tmp_path


def test_every_answer_counts_once_at_its_own_price(folder):
    totals, unknown = costs.collect(folder / "projects", 1_700_000_000)
    by = {(agent, model): t for (_, agent, model, _), t in totals.items()}
    assert by["main session", "claude-opus-5-6"]["usd"] == pytest.approx(4)
    worker = by["implementation-engineer", "claude-sonnet-5-6"]
    assert worker["responses"] == 2 and worker["usd"] == pytest.approx(10 + .10 + .6 * 2.5 + .4 * 4)
    assert by["Explore", "claude-haiku-5-5"]["usd"] == pytest.approx(.2 * .10 * 5)  # a long prompt costs five times more
    assert unknown == {"claude-new-9"}
    assert ("Explore", "claude-opus-5-6") not in by  # older than asked for


def test_the_report_names_the_share_and_what_has_no_price(folder, capsys):
    assert costs.main(["--days", "36500"]) == 0
    out = capsys.readouterr().out
    assert "agents by model: sonnet 99%" in out and "claude-new-9" in out and str(folder) not in out
    assert costs.main(["--days", "36500", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["no_price"] == ["claude-new-9"]


def test_an_empty_folder_is_no_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert costs.main([]) == 0 and "No answers" in capsys.readouterr().out
