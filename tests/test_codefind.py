"""scripts/codefind.py: one command for text, definitions, uses and the package map; every answer says what it covered."""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not (shutil.which("rg") and shutil.which("git")), reason="needs ripgrep and git")

FILES = {
    "package.json": '{"name": "shop", "private": true}',
    "packages/api/package.json": '{"name": "@shop/api"}',
    "packages/api/src/price.ts": "export function priceOf(x: number) {\n  return x;\n}\n",
    "packages/web/package.json": '{"name": "@shop/web"}',
    "packages/web/src/cart.ts": "import { priceOf } from '@shop/api/src/price';\nexport const total = priceOf(2);\n",
    "packages/admin/package.json": '{"name": "@shop/admin"}',
    "packages/admin/src/list.ts": "import { priceOf } from '../../api/src/price';\nexport const row = priceOf(3);\n",
}


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "shop"
    for rel, text in FILES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    for cmd in (["init", "-q"], ["add", "-A"]):
        subprocess.run(["git", "-C", str(root), *cmd], check=True)
    return root


def find(repo, *args, cwd=None):
    cp = subprocess.run([sys.executable, str(ROOT / "scripts" / "codefind.py"), *args], cwd=str(cwd or repo),
                        capture_output=True, encoding="utf-8", timeout=60)
    return cp.returncode, cp.stdout.strip().splitlines()


def test_uses_are_counted_per_package_and_the_last_line_says_what_was_covered(repo):
    rc, out = find(repo, "uses", "priceOf")
    body = "\n".join(out)
    assert rc == 0
    assert "packages/web/src/cart.ts:1" in body and "packages/admin/src/list.ts:2" in body
    assert "@shop/web" in body and "@shop/admin" in body
    assert out[-1].startswith("covered: all text files")


def test_a_file_that_is_only_loaded_as_a_worker_or_mocked_is_not_called_unused(repo):
    for rel, text in {"packages/web/src/pdf.worker.ts": "", "packages/web/src/start.ts": "new Worker(new URL('./pdf.worker.ts', import.meta.url));\n",
                      "packages/web/src/cart.test.ts": "vi.mock('@shop/api/src/price');\n", "packages/web/src/lonely.ts": ""}.items():
        (repo / rel).write_text(text, encoding="utf-8")
    rc, out = find(repo, "uses", "packages/web/src/pdf.worker.ts")
    assert rc == 0 and "1 files" in out[0] and out[1].startswith("packages/web/src/start.ts:1")
    rc, out = find(repo, "uses", "packages/api/src/price.ts")
    assert rc == 0 and "2 files import it" in out[0] and "1 files only mock it" in out[0]
    rc, out = find(repo, "uses", "packages/web/src/lonely.ts")
    assert rc == 1 and "Not seen:" in out[-1]  # what "nothing found" does not rule out


def test_a_path_without_a_file_is_no_proof_that_nobody_uses_it(repo):
    (repo / "packages/web/src/old.ts").write_text("import { a } from './moved';\n", encoding="utf-8")
    rc, out = find(repo, "uses", "packages/web/src/moved.ts")  # somebody still imports what was moved away
    assert rc == 0 and "no such file" in out[0] and out[1].startswith("packages/web/src/old.ts:1")
    rc, out = find(repo, "uses", "src/cart.ts")  # a wrong path: the file is packages/web/src/cart.ts
    assert rc == 2 and "no such file" in out[0]


def test_a_definition_that_is_not_the_only_file_with_the_name_says_so(repo):
    (repo / "packages/web/src/total.ts").write_text("export function sum() {\n  const priceOf = (n: number) => n;\n  return priceOf(1);\n}\n", encoding="utf-8")
    _rc, out = find(repo, "def", "priceOf")
    assert out[0].startswith("packages/api/src/price.ts:1") and out[1].startswith("packages/web/src/total.ts:2: local")
    assert out[2].startswith("2 more files hold the name")


def test_a_search_from_a_subfolder_still_covers_the_whole_repository(repo):
    _rc, out = find(repo, "def", "priceOf", cwd=repo / "packages" / "web" / "src")
    assert any(ln.startswith("packages/api/src/price.ts:1") for ln in out)


def test_a_folder_narrows_the_search_and_the_last_line_names_it(repo):
    _rc, out = find(repo, "text", "priceOf", "packages/web")
    assert not any("admin" in ln for ln in out)
    assert "packages/web" in out[-1]


def test_nothing_found_is_stated_with_its_coverage(repo):
    rc, out = find(repo, "def", "noSuchName")
    assert rc == 1 and "not found" in out[0] and out[-1].startswith("covered: all text files")


def test_a_failed_search_never_reads_as_nothing_found(repo):
    rc, out = find(repo, "text", "foo(")
    assert rc == 2 and "not found" not in "\n".join(out) and out[-1].startswith("covered: only part")


def test_the_map_shows_who_depends_on_whom(repo):
    rc, out = find(repo, "map", "@shop/api")
    body = "\n".join(out)
    assert rc == 0 and "used by" in body and "@shop/web" in body and "@shop/admin" in body
    rc, out = find(repo, "map", "--json")
    edges = json.loads("\n".join(out))["packages"]
    assert edges["packages/web"]["uses"] == ["packages/api"]
    assert edges["packages/admin"]["uses"] == ["packages/api"]


def test_the_map_inside_a_package_follows_imports_that_name_a_folder(repo):
    """A Go import always names a folder, and so does the import of an index file: 33 of 83 true edges were lost in a real repository."""
    for rel, text in {"net/go.mod": "module example.com/net\n", "net/internal/app/run.go": 'package app\n\nimport (\n\t"fmt"\n\n\tcfg "example.com/net/internal/config" // settings\n)\n',
                      "net/internal/config/load.go": "package config\n", "net/internal/routes/all.go": 'package routes\n\nimport "example.com/net/internal/app"\n',
                      "ui/package.json": '{"name": "ui"}', "ui/src/store/index.ts": "", "ui/src/pages/home.ts": "import { store } from '../store';\n"}.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    body = "\n".join(find(repo, "map", "net/internal")[1])
    assert "net/internal/app uses: net/internal/config" in body and "net/internal/routes uses: net/internal/app" in body
    assert "ui/src/pages uses: ui/src/store" in "\n".join(find(repo, "map", "ui/src")[1])


def test_the_map_survives_odd_import_paths(repo):
    (repo / "packages/web/src/odd.ts").write_text("import '/abs.js';\nimport '';\nimport '..';\nimport '@/cart';\n", encoding="utf-8")
    rc, out = find(repo, "map", "--json")
    assert rc == 0 and json.loads("\n".join(out))["packages"]["packages/web"]["uses"] == ["packages/api"]


def test_long_results_are_shortened_with_the_true_total(repo):
    (repo / "many.ts").write_text("priceOf(1);\n" * 6000, encoding="utf-8")
    rc, out = find(repo, "uses", "priceOf")
    assert rc == 0 and len(out) < 120 and any("6000 call" in ln for ln in out)


def test_outside_a_repository_it_says_so(tmp_path):
    rc, out = find(tmp_path, "text", "x")
    assert rc == 2 and "git repository" in out[0]


def test_a_definition_in_an_unindexed_part_of_a_large_repository_gets_that_part_indexed(repo, monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("codefind_test", ROOT / "scripts" / "codefind.py")
    cf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cf)
    monkeypatch.setenv("CLAUDE_HOOK_DOTSTATE_DIR", str(tmp_path / "state"))
    asked = []
    monkeypatch.setattr(cf.plat, "spawn_detached", lambda cmd, cwd=None: asked.append(cmd[-1]))
    for files, units, expect in ((100, {}, 0), (90_000, {}, 1), (90_000, {"packages/api": {"repo_id": "x"}}, 0)):
        asked.clear()
        cf.coverage.save(repo, "jcodemunch", {"on_disk": files, "units": units})
        cf.index_part(repo, "packages/api/src/price.ts")
        assert len(asked) == expect, (files, units)
