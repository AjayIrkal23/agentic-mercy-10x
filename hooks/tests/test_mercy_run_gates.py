"""`~/.claude/bin/mercy-run <command>` runs one command with the package's Node and FFmpeg, and the skills call it by that path. Every gate reads what stands behind
it as the command itself: the wrapper frees nothing that would be stopped without it, and stops nothing that passes."""
import importlib.util
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import shell_writes  # noqa: E402
from lib.shell_steps import bare, steps  # noqa: E402

FRONTS = ["mercy-run ", "~/.claude/bin/mercy-run ", '"$HOME/.claude/bin/mercy-run" ']


def verdict(gate, command, home, **payload):
    call = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "/x/shop", "session_id": f"m-{uuid.uuid4().hex}", **payload}
    env = {**{k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}, "HOME": str(home), "USERPROFILE": str(home)}
    out = subprocess.run([sys.executable, str(HOOKS / gate)], input=json.dumps(call), capture_output=True, text=True, timeout=30, env=env, check=False).stdout
    return (json.loads(out or "{}").get("hookSpecificOutput") or {}).get("permissionDecision")


@pytest.mark.parametrize("front", FRONTS)
def test_the_steps_begin_at_the_program_behind_it(front):
    assert [*steps(front + "git push origin main")] == ["git push origin main"]
    assert bare(front + "rm -r src").split() == ["rm", "-r", "src"]


STOPPED = [  # (gate, the command with a place for the wrapper, what else the call says)
    ("dangerous-bash-gate.py", "{}rm -rf src", {}),
    ("dangerous-bash-gate.py", "{}git push --force origin main", {}),
    ("dangerous-bash-gate.py", "{}git commit --no-verify -m x", {}),
    ("dangerous-bash-gate.py", "HUSKY=0 {}git commit -m x", {}),
    ("dangerous-bash-gate.py", "{}npm run dev", {}),
    ("dangerous-bash-gate.py", "{}npx vite", {}),
    ("dangerous-bash-gate.py", "timeout 600 {}npm run watch", {}),
    ("production-gate.py", "{}vercel --prod", {}),
    ("production-gate.py", "{}cat .env", {}),
    ("production-gate.py", "{}psql -h db.acme.example -U app -c 'delete from users where id=3'", {}),
    ("production-gate.py", "{}mongosh 'mongodb+srv://c0.acme.example/app' --eval 'db.users.drop()'", {}),
    ("production-gate.py", "{}redis-cli -h redis.acme.example FLUSHALL", {}),
    ("production-gate.py", "DATABASE_URL=postgres://db.acme.example/app {}npx prisma migrate deploy", {}),
    ("production-gate.py", "{}ssh web1 'sudo systemctl restart api'", {}),
    ("commit-gate.py", "{}git push origin main", {}),
    ("commit-gate.py", "{}git commit -m x", {"agent_id": "a1"}),
    ("settings-protection-gate.py", "{}rm ~/.claude/settings.json", {}),
    ("settings-protection-gate.py", '{}rm ~/.claude/settings.json "', {}),  # half a quote: the gate splits such a line by hand
]


@pytest.mark.parametrize("front", FRONTS)
@pytest.mark.parametrize("gate, command, more", STOPPED)
def test_what_is_stopped_without_it_is_stopped_behind_it(tmp_path, gate, command, more, front):
    wanted = verdict(gate, command.format(""), tmp_path, **more)
    assert wanted in ("deny", "ask"), "the case itself has to be one that the gate stops"
    assert verdict(gate, command.format(front), tmp_path, **more) == wanted


@pytest.mark.parametrize("front", FRONTS)
@pytest.mark.parametrize("command", ["npm run build", "npx vitest run", "git status", "timeout 30 npm run watch"])
def test_what_passes_without_it_passes_behind_it(tmp_path, command, front):
    assert verdict("dangerous-bash-gate.py", front + command, tmp_path) is None


@pytest.mark.parametrize("front", FRONTS)
@pytest.mark.parametrize("command", ["psql -h db.acme.example -U app -c 'select 1'", "redis-cli -h redis.acme.example GET x", "ssh web1 'systemctl status api'"])
def test_a_read_on_another_machine_passes_behind_it(tmp_path, command, front):
    assert verdict("production-gate.py", front + command, tmp_path) is None


@pytest.mark.parametrize("front", FRONTS)
@pytest.mark.parametrize("command", ["tee a.py","sed -i s/a/b/ a.py", "python3 -c \"open('b.py','w').write('x')\""])
def test_a_source_file_written_behind_it_is_seen(tmp_path, command, front):
    (tmp_path / "a.py").write_text("a\n", encoding="utf-8")
    wanted = shell_writes.files(command, str(tmp_path))
    assert wanted and shell_writes.files(front + command, str(tmp_path)) == wanted


@pytest.fixture(scope="module")
def heavy():
    spec = importlib.util.spec_from_file_location("memory_note_mercy", HOOKS / "memory-note.py")
    note = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(note)
    return note.heavy


@pytest.mark.parametrize("front", FRONTS)
def test_heavy_work_behind_it_is_heavy(heavy, front):
    assert heavy(front + "npm test") and heavy(front + "vitest run") and not heavy(front + "node -v")
    assert heavy("A=/x/mercy-run " + front + "npm test") and heavy("ls\n\n  " + front + "npm test")


@pytest.mark.parametrize("unit", ["a=/x/mercy-run ", "/x/mercy-run ", "mercy-run a=b ", "\n"])
def test_the_look_for_heavy_work_takes_no_longer_for_a_repeated_wrapper(heavy, unit):
    """22 repeats of the first took 2.4 seconds, and each one more doubled that."""
    def cost(text):
        began = time.perf_counter()
        heavy(text)
        return time.perf_counter() - began
    harmless = cost("echo hello " * 2000)
    for size in (24 * len(unit), 20_000):  # the short one first: without the fix the long one never ends
        assert cost(unit * (size // len(unit))) < harmless * 20 + 0.5
