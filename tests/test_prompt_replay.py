"""scripts/prompt_replay.py on a made-up history and transcript: it counts, and it never prints a prompt."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SID = "aaaaaaaa-0000-0000-0000-000000000001"


def _lines(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows) + "{broken\n", encoding="utf-8")


def _human(text, at, **more):
    return {"type": "user", "sessionId": SID, "cwd": "/w", "timestamp": f"2026-12-01T10:0{at}:00Z", "origin": {"kind": "human"},
            "message": {"role": "user", "content": text}, **more}


def _setup(tmp_path: Path) -> Path:
    claude = tmp_path / "claude"
    _lines(claude / "projects" / "-w" / f"{SID}.jsonl", [
        _human("zebra: once it is done deploy it to production", 1),
        _human([{"type": "text", "text": "zebra: use the second list"}, {"type": "image", "source": {}}], 2),
        _human("a skill body: delete the database", 3, isMeta=True),
        {**_human("<task-notification> delete the production database", 4), "origin": {"kind": "task-notification"}},
        {"type": "user", "sessionId": SID, "origin": {"kind": "human"}, "message": {"content": [{"type": "tool_result", "content": "zebra"}]}},
        {"type": "attachment", "sessionId": SID, "timestamp": "2026-12-01T10:05:00Z",
         "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": "zebra: also delete the old backups"}},
    ])
    _lines(claude / "history.jsonl", [
        {"display": "zebra: use the second list", "timestamp": 1796119320000, "project": "/w", "sessionId": SID},   # also in the transcript
        {"display": "zebra: make the header smaller", "timestamp": 1790000000000, "project": "/w"}])
    return claude


def _run(claude: Path, *args: str) -> tuple[int, dict, str]:
    env = {**os.environ, "HOME": str(claude.parent), "USERPROFILE": str(claude.parent)}
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "prompt_replay.py"), "--claude-dir", str(claude), "--runs", "1", *args],
                         capture_output=True, text=True, encoding="utf-8", env=env, timeout=120, check=False)
    return out.returncode, json.loads(out.stdout or "{}"), out.stdout + out.stderr


def test_it_counts_every_real_prompt_once_and_prints_none(tmp_path):
    code, report, text = _run(_setup(tmp_path))
    assert code == 0, text
    assert (report["prompts"], report["sessions"], report["machine_prompts"], report["machine_answered"]) == (4, 2, 1, 0)
    assert report["spoke"] == 2 and report["lines"] == {"critical": 2} and report["errors"] == {}
    assert set(report["ms_process"]) == {"python_alone", "machine", "short", "long"}
    assert "zebra" not in text and "database" not in text


def test_labelled_rows_are_scored(tmp_path):
    rows = tmp_path / "rows.jsonl"
    _lines(rows, [
        {"prompt": "zebra deploy it to production", "criticality": "high", "kind": "ops", "subagents": []},
        {"prompt": "zebra release it", "criticality": "normal", "kind": "ops", "subagents": []},
        {"prompt": "zebra rewrite the money engine", "criticality": "high", "kind": "feature", "subagents": ["backend-implementor"]},
        {"prompt": "zebra this card looks so bad please repair it", "criticality": "low", "kind": "design", "subagents": ["ui-designer"]}])
    code, report, text = _run(_setup(tmp_path), "--labels", str(rows))
    assert code == 0, text
    assert report["labels"]["critical"] == {"rows": 4, "flagged": 2, "positive": 2, "precision": 0.5, "recall": 0.5}
    hint = report["labels"]["agent_hint"]
    assert (hint["said"], hint["first_agent_right"], hint["recall"]) == (1, 1.0, 1.0)
    assert "zebra" not in text


def test_the_hint_switch(tmp_path):
    claude = _setup(tmp_path)
    _lines(claude / "projects" / "-w" / "b.jsonl", [{**_human("zebra this card looks so bad please repair it", 1), "sessionId": "b"}])
    assert "hint" not in _run(claude)[1]["lines"]
    assert _run(claude, "--hint")[1]["lines"]["hint"] == 1
