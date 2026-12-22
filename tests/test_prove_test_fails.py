"""scripts/prove_test_fails.py: a new test has to fail on the code before the change."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prove_test_fails.py"
OLD = "def total(rows):\n    return sum(rows)\n"
NEW = "def total(rows):\n    return round(sum(rows), 2)\n"
KEPT = "from calc import total\n\n\ndef test_adds():\n    assert total([1, 2]) == 3\n"
GOOD = "\n\ndef test_rounds_to_paise():\n    assert total([0.1, 0.2]) == 0.3\n"
WEAK = "\n\ndef test_empty_is_zero():\n    assert total([]) == 0\n"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout


def write(repo: Path, **files: str) -> None:
    for name, text in files.items():
        path = repo / name.replace("__", "/").replace("_dot_", ".")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "a repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    write(root, calc_dot_py=OLD, test_calc_dot_py=KEPT, _dot_gitignore="node_modules\n.env\n.claude\n__pycache__\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "old")
    return root


def prove(repo: Path, *args: str) -> tuple[int, str]:
    done = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=repo, capture_output=True, text=True, timeout=300)
    return done.returncode, done.stdout + done.stderr


def test_a_test_that_needs_the_change_is_proven(repo):
    write(repo, calc_dot_py=NEW, test_calc_dot_py=KEPT + GOOD)
    code, out = prove(repo, "test_calc.py")
    assert code == 0 and "proven: test_calc.py: 1 of 2 tests fail on the old code" in out, out


def test_a_new_test_that_passes_without_the_change_is_named(repo):
    write(repo, calc_dot_py=NEW, test_calc_dot_py=KEPT + GOOD + WEAK)
    code, out = prove(repo, "test_calc.py")
    assert code == 1 and "test_empty_is_zero" in out and "test_adds" not in out, out


def test_a_test_that_is_red_now_is_not_proof(repo):
    write(repo, test_calc_dot_py=KEPT + GOOD)  # the change itself is missing
    code, out = prove(repo, "test_calc.py")
    assert code == 1 and "fails on the present code: test_rounds_to_paise" in out, out


def test_a_new_module_is_reported_as_its_own_case(repo):
    write(repo, tax_dot_py="RATE = 18\n", test_tax_dot_py="from tax import RATE\n\n\ndef test_rate():\n    assert RATE == 18\n")
    code, out = prove(repo, "test_tax.py")
    assert code == 0 and "cannot load on the old code" in out and "No module named 'tax'" in out, out


def test_committed_work_is_judged_against_a_named_base(repo):
    write(repo, calc_dot_py=NEW, test_calc_dot_py=KEPT + GOOD)
    git(repo, "commit", "-qam", "new")
    assert prove(repo, "test_calc.py")[0] == 1
    assert prove(repo, "--base", "HEAD~1", "test_calc.py")[0] == 0


def test_the_repository_is_left_as_it_was(repo):
    write(repo, calc_dot_py=NEW, test_calc_dot_py=KEPT + GOOD, node_modules__keep_dot_txt="real", _dot_env="A=1\n")
    hook = repo / ".git/hooks/post-checkout"
    hook.write_text("#!/bin/sh\ntouch \"$(git rev-parse --git-common-dir)/ran\"\n", encoding="utf-8")
    hook.chmod(0o755)
    before = git(repo, "status", "--porcelain")
    assert prove(repo, "test_calc.py")[0] == 0
    assert git(repo, "status", "--porcelain") == before
    assert (repo / "node_modules/keep.txt").read_text(encoding="utf-8") == "real" and (repo / ".env").is_file()
    assert len(git(repo, "worktree", "list").splitlines()) == 1 and not (repo / ".git/ran").exists()


def test_without_a_test_file_it_says_so(repo):
    code, out = prove(repo, "calc.py")
    assert code == 2 and "cannot judge" in out
    assert prove(repo, "missing_test.go")[0] == 2


# The runner's own file format, without installing it: reads `rows.json` beside the code as if it had run the tests.
VITEST = """import fs from 'node:fs'
const out = process.argv.find(a => a.startsWith('--outputFile=')).slice(13)
const src = fs.readFileSync('sum.js', 'utf8')
const test = fs.readFileSync(process.argv[3], 'utf8')
const rows = [...test.matchAll(/it\\('([^']+)', '([^']+)'\\)/g)].map(m => ({ title: m[1], status: src.includes(m[2]) ? 'passed' : 'failed' }))
fs.writeFileSync(out, JSON.stringify({ testResults: [{ message: '', assertionResults: rows }] }))
"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_vitest_in_a_package_uses_the_linked_node_modules(repo):
    write(repo, web__package_dot_json="{}", web__sum_dot_js="plain", web__src__sum_dot_test_dot_ts="it('adds', 'plain')\n",
          node_modules__vitest__vitest_dot_mjs=VITEST)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "web")
    write(repo, web__sum_dot_js="plain rounded",
          web__src__sum_dot_test_dot_ts="it('adds', 'plain')\nit('rounds', 'rounded')\n")
    code, out = prove(repo, "web/src/sum.test.ts")
    assert code == 0 and "1 of 2 tests fail on the old code" in out, out


@pytest.mark.skipif(not shutil.which("go"), reason="needs go")
def test_go_runs_only_the_tests_of_the_file(repo):
    body = "package calc\n\nfunc Total(a, b int) int { return a %s b }\n"
    test = "package calc\n\nimport \"testing\"\n\nfunc TestTotal(t *testing.T) {\n\tif Total(1, 2) != 3 {\n\t\tt.Fatal(\"wrong\")\n\t}\n}\n"
    write(repo, go__go_dot_mod="module calc\n\ngo 1.21\n", go__calc_dot_go=body % "-")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "go")
    write(repo, go__calc_dot_go=body % "+", go__calc_test_dot_go=test)
    code, out = prove(repo, "go/calc_test.go")
    assert code == 0 and "1 of 1 tests fail on the old code" in out, out
