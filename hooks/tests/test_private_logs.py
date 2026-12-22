"""What the hooks write down is for this user alone, and holds no password from a command line or from Claude's last message."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
WORD = "Kq7" + "vT2mXw9Lr4"  # invented


@pytest.fixture
def run(tmp_path):
    (tmp_path / "home/.claude").mkdir(parents=True)
    env = {**os.environ, "HOME": str(tmp_path / "home"), "USERPROFILE": str(tmp_path / "home"), "CLAUDE_CONFIG_DIR": str(tmp_path / "home/.claude"), "CLAUDE_HOOK_STATE_DIR": str(tmp_path / "state"),
           "CLAUDE_HOOK_TELEMETRY_DIR": str(tmp_path / "telemetry"), "CLAUDE_HOOK_DOTSTATE_DIR": str(tmp_path / "dot"), "CLAUDE_CODE_TOOL_MEMORY_LIMIT": "10G"}
    env.pop("CLAUDE_HOOK_DOCTOR", None)

    def go(script: str, **payload) -> dict[str, Path]:
        done = subprocess.run([sys.executable, str(HOOKS / script)], input=json.dumps({"session_id": "s", "cwd": str(tmp_path), "transcript_path": "", **payload}), capture_output=True, text=True,
                              env=env, timeout=60)
        assert done.returncode == 0, done.stderr
        return {p.read_text(encoding="utf-8"): p for part in ("state", "telemetry", "dot") for p in (tmp_path / part).rglob("*") if p.is_file()}
    return go


@pytest.mark.parametrize("script, payload, kept", [
    ("dangerous-bash-gate.py", {"tool_name": "Bash", "tool_input": {"command": f"PGPASSWORD={WORD} psql -h db.example.com -c 'DROP TABLE a'"}}, "psql -h db.example.com"),
    ("dangerous-bash-gate.py", {"tool_name": "Bash", "tool_input": {"command": f"mongosh 'mongodb://app:{WORD}@db.example.com/x' --eval 'db.dropDatabase()'"}}, "db.example.com"),
    ("tool-failure-hint.py", {"tool_name": "Bash", "tool_input": {"command": f"DB_PASS={WORD} npm run build"}, "error": "Exit code 137\nKilled"}, "npm run build"),
    ("session-breadcrumb.py", {"last_assistant_message": f"Done. The login is app, DB_PASSWORD={WORD}, and the page loads."}, "the page loads"),
], ids=["variable", "address", "killed command", "last message"])
def test_a_password_is_not_written_down_and_the_rest_is(run, script, payload, kept):
    written = run(script, **payload)
    assert any(kept in text for text in written), "this case writes nothing any more, so it proves nothing"
    assert not [p.name for text, p in written.items() if WORD in text]


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_new_logs_can_be_read_by_this_user_only(run):
    run("dangerous-bash-gate.py", tool_name="Bash", tool_input={"command": "git reset --hard"})
    files = run("tool-failure-hint.py", tool_name="Bash", tool_input={"command": "npm test"}, error="Exit code 137\nKilled").values()
    logs = [p for p in files if p.suffix in (".jsonl", ".events")]
    assert len(logs) == 2 and not [p.name for p in logs if p.stat().st_mode & 0o077]
