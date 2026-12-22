"""scripts/grep_gates.py: this tree keeps every rule, and the rules notice what they are for."""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("grep_gates", ROOT / "scripts" / "grep_gates.py")
gates = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gates)


def test_this_tree_keeps_every_rule():
    broken, kept = gates.run_gates()
    assert not broken, "\n".join(broken)
    assert [title[:2] for title in kept] == ["G1", "G2", "G3", "G4", "G5", "G6", "G7"]


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A small repository of its own; ``put`` writes a tracked file."""
    root = tmp_path.resolve()
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
    monkeypatch.setattr(gates, "ROOT", root)

    def put(name, text):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
        subprocess.run(["git", "-C", str(root), "add", "-f", name], check=True)
    for folder in ("agents", "skills", "hooks", "docs"):
        put(f"{folder}/ok.md", "nothing to see, not even in /home/.../ or ~/.claude\n")
    (root / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "validate_imports.py", root / "scripts")
    return put


@pytest.mark.parametrize("name, text, rule", [
    ("hooks/a.py", "if sys.platform == 'win32':\n", "G1"),
    ("installer/a.py", "HERE = '/home/someone/x'\n", "G2"),
    ("mods/m/a.ts", "const here = '/Users/someone/x'\n", "G2"),
    ("tests/a.py", "p = 'C:\\\\x'\n", "G3"),
    ("hooks/run.sh", "true\n", "G4"),
    ("scripts/a.py", "text = path.read_text()\n", "G5"),
    ("docs/archive/a.md", "run `/home/someone/.local/bin/x`\n", "G6"),
    ("skills/s/SKILL.md", "npx some-program@latest\n", "G7")])
def test_each_rule_names_the_place(tree, name, text, rule):
    assert gates.run_gates()[0] == []
    tree(name, text)
    broken = gates.run_gates()[0]
    assert [title[:2] for title in broken] == [rule] and name in broken[0]


def test_files_git_ignores_are_left_out(tree):
    """git quotes a backslash or an accent in plain output; every Windows path came back quoted and matched nothing."""
    tree(".gitignore", "/mods/m/gen/\n")
    ignored = gates.ROOT / "mods" / "m" / "gen" / "é.ts"
    ignored.parent.mkdir(parents=True)
    ignored.write_text("'/home/someone/x'", encoding="utf-8")
    assert gates.run_gates()[0] == []
