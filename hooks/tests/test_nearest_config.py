"""lib/nearest_config.py: the symbol index reads an import path by the tsconfig nearest to the importing file, or stays as it was."""
from __future__ import annotations

import json
import os
import posixpath
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import tool_env  # noqa: E402
from lib.nearest_config import Nearest  # noqa: E402

FILES = {
    "tsconfig.json": '{ "compilerOptions": { "baseUrl": ".", "paths": { "@/*": ["./src/*"] } } }',
    "src/lib/money.ts": "export function toRupees(x: number) {\n  return x;\n}\n",
    "src/shop.ts": "import { toRupees } from '@/lib/money';\nexport const a = toRupees(1);\n",
    "mobile/tsconfig.json": '{ "files": [], "references": [{ "path": "./tsconfig.app.json" }] }',
    "mobile/tsconfig.app.json": '{\n  // the app\n  "compilerOptions": { "baseUrl": ".", "paths": { "@/*": ["./src/*"], } },\n}',
    "mobile/src/lib/money.ts": "export function toPaise(x: number) {\n  return x;\n}\n",
    "mobile/src/till.ts": "import { toPaise } from '@/lib/money';\nexport const b = toPaise(1);\n",
    "server/tsconfig.json": '{ "compilerOptions": { "baseUrl": "./src" } }',
    "server/src/services/bill.service.ts": "export function makeBill(x: number) {\n  return x;\n}\n",
    "server/src/routes/index.ts": "import { makeBill } from 'services/bill.service';\nexport const c = () => makeBill(1);\n",
    "server/src/app.ts": "import express from 'express';\nexport const load = () => import('routes');\n",
    "server/evals/tsconfig.json": '{ "extends": ["../../config/evals"] }',
    "config/evals.json": '{ "extends": "./evals.json", "compilerOptions": { "baseUrl": "../server/src" } }',
    "server/evals/run.ts": "import { makeBill } from 'services/bill.service';\nexport const d = makeBill(2);\n",
    "package.json": '{ "name": "shop", "workspaces": ["packages/*", "!packages/none", "../elsewhere/*", 7] }',
    "packages/shared/package.json": '{ "name": "@shop/shared", "exports": { ".": "./src/index.ts", "./tax": { "types": "./src/parts/tax.ts" }, "./ui/*": "./src/ui/*.ts" } }',
    "packages/shared/src/index.ts": "export function stamp(x: number) {\n  return x;\n}\n",
    "packages/shared/src/parts/tax.ts": "export function taxOf(x: number) {\n  return x;\n}\n",
    "packages/shared/src/ui/button.ts": "export function button(x: number) {\n  return x;\n}\n",
    "packages/built/package.json": '{ "name": "built", "main": "./dist/index.js" }',
    "packages/built/src/index.ts": "export function builtOne(x: number) {\n  return x;\n}\n",
    "packages/zod/package.json": '{ "name": "zod", "main": "./src/index.ts" }',
    "packages/zod/src/index.ts": "export function z(x: number) {\n  return x;\n}\n",
    "node_modules/zod/package.json": '{ "name": "zod" }',
    "src/cart.ts": "import { stamp } from '@shop/shared';\nimport { builtOne } from 'built';\nimport { z } from 'zod';\nexport const e = stamp(builtOne(z(1)));\n",
    "mobile/src/tax.ts": "import { taxOf } from '@shop/shared/tax';\nimport { button } from '@shop/shared/ui/button';\nexport const f = taxOf(button(1));\n",
}
USERS = {"src/lib/money.ts": ["src/shop.ts"], "mobile/src/lib/money.ts": ["mobile/src/till.ts"], "server/src/routes/index.ts": ["server/src/app.ts"],
         "server/src/services/bill.service.ts": ["server/evals/run.ts", "server/src/routes/index.ts"], "packages/shared/src/index.ts": ["src/cart.ts"],
         "packages/shared/src/parts/tax.ts": ["mobile/src/tax.ts"], "packages/shared/src/ui/button.ts": ["mobile/src/tax.ts"],
         "packages/built/src/index.ts": ["src/cart.ts"], "packages/zod/src/index.ts": []}


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    for name, text in FILES.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root


def tool(**other):
    """The parts of version 1.108.543 that are replaced, and how it calls them: one table per repository, and a path from the file itself."""
    t = SimpleNamespace(asked=[])

    def plain(spec, importer, files, table=None, psr4=None):
        t.asked.append(spec)
        paths = [posixpath.normpath(posixpath.join(posixpath.dirname(importer), spec))] if spec.startswith(".") else [
            to[:-1] + spec[len(name) - 1:] for name, (to,) in (table or {}).items() if spec.startswith(name[:-1])]
        return next((p + end for p in paths for end in ("", ".ts", "/index.ts") if p + end in files), None)
    t._load_tsconfig_aliases = lambda root, known_files=None: {"@/*": ["src/*"]}
    t._resolve_specifier_uncached = plain
    t.resolve_specifier = lambda spec, importer, files, table=None: t._resolve_specifier_uncached(spec, importer, files, table, None)
    t.__dict__.update(other)
    return t


def test_an_import_path_means_what_the_nearest_tsconfig_says(repo):
    t = tool()
    Nearest(t)
    table, files = t._load_tsconfig_aliases(str(repo), known_files=None), frozenset(FILES)

    def means(spec, importer):
        return t.resolve_specifier(spec, importer, files, table or {})
    assert means("@/lib/money", "src/shop.ts") == "src/lib/money.ts" and means("@/lib/money", "mobile/src/till.ts") == "mobile/src/lib/money.ts"
    assert means("services/bill.service", "server/src/routes/index.ts") == "server/src/services/bill.service.ts"
    assert means("services/bill.service", "server/evals/run.ts") == "server/src/services/bill.service.ts"  # through `extends`, in files that extend each other
    assert means("routes", "server/src/app.ts") == "server/src/routes/index.ts"
    assert means("express", "server/src/app.ts") is None and means("./lib/money", "src/shop.ts") == "src/lib/money.ts"
    t.asked.clear()
    assert means("@/lib/money", "tools/report.py") == "src/lib/money.ts" and t.asked == ["@/lib/money"]  # other languages: the tool's own way


def test_a_package_of_the_workspace_is_found_by_its_name_unless_it_is_really_installed(repo):
    t = tool()
    Nearest(t)

    def means(spec, importer="src/cart.ts"):
        return t.resolve_specifier(spec, importer, frozenset(FILES), t._load_tsconfig_aliases(str(repo)))
    assert means("@shop/shared") == "packages/shared/src/index.ts" and means("built") == "packages/built/src/index.ts"  # its build is in no repository
    assert means("@shop/shared/tax") == "packages/shared/src/parts/tax.ts" and means("@shop/shared/ui/button", "mobile/src/tax.ts") == "packages/shared/src/ui/button.ts"
    assert means("zod") is None and means("@shop/other") is None
    link = repo / "node_modules/@shop/shared"
    link.parent.mkdir()
    if os.name != "nt":  # links need special rights there
        link.symlink_to(repo / "packages/shared")  # what an install makes of a package in the workspace
    (repo / "packages/late/src").mkdir(parents=True)
    (repo / "packages/late/package.json").write_text('{ "name": "late" }', encoding="utf-8")
    assert means("@shop/shared") == "packages/shared/src/index.ts"
    assert t._load_tsconfig_aliases(str(repo)).aliases.from_package("late", "src/cart.ts")[-2:] == ["packages/late/src", "packages/late"]  # added while the server runs


def test_a_pnpm_workspace_counts_too(repo):
    (repo / "package.json").write_text('{ "name": "shop" }', encoding="utf-8")
    (repo / "pnpm-workspace.yaml").write_text("packages:\n  - 'packages/**'\n  # - old/*\nonlyBuiltDependencies:\n  - esbuild\n", encoding="utf-8")
    t = tool()
    Nearest(t)
    assert t.resolve_specifier("@shop/shared", "mobile/src/tax.ts", frozenset(FILES), t._load_tsconfig_aliases(str(repo))) == "packages/shared/src/index.ts"


def test_the_table_stays_the_same_until_a_tsconfig_changes(repo):
    """The tool remembers its answers by this object, and reads a large repository again when it gets another one."""
    t = tool(_load_tsconfig_aliases=lambda root, known_files=None: {})
    Nearest(t)
    one = t._load_tsconfig_aliases(str(repo))
    assert one.aliases.from_base("x", "server/src/app.ts") == ["server/src/x", "x"] and t._load_tsconfig_aliases(str(repo)) is one
    (repo / "server/tsconfig.json").write_text('{ "compilerOptions": { "baseUrl": "./lib" } }', encoding="utf-8")
    os.utime(repo / "server/tsconfig.json", ns=(1, 1))
    assert t._load_tsconfig_aliases(str(repo)).aliases.from_base("x", "server/src/app.ts") == ["server/lib/x", "x"]


def test_a_strange_tsconfig_leaves_the_tools_own_answer(repo):
    for i in range(1500):  # deeper than Python goes
        (repo / f"src/tsconfig.{i}.json").write_text(f'{{ "extends": "./tsconfig.{i + 1}.json" }}', encoding="utf-8")
    t = tool()
    Nearest(t)
    assert t.resolve_specifier("@/lib/money", "src/shop.ts", frozenset(FILES), t._load_tsconfig_aliases(str(repo))) == "src/lib/money.ts"


@pytest.mark.parametrize("other", [{"resolve_specifier": lambda *a, **k: None}, {"resolve_specifier": lambda: 1 / 0}], ids=["asks somebody else", "wants other arguments"])
def test_a_version_that_works_in_another_way_keeps_its_own(other):
    t = tool(**other)
    was = t._load_tsconfig_aliases, t._resolve_specifier_uncached
    with pytest.raises(Exception):  # noqa: B017, PT011 - whatever it is, the launcher says it
        Nearest(t)
    assert (t._load_tsconfig_aliases, t._resolve_specifier_uncached) == was
    del t._resolve_specifier_uncached
    with pytest.raises(AttributeError):
        Nearest(t)
    assert t._load_tsconfig_aliases is was[0]


REAL, PYTHON = shutil.which("jcodemunch-mcp"), tool_env.python_of("jcodemunch-mcp", "jcodemunch-mcp", "jcodemunch_mcp")
ASK = """import json, sys
sys.path.insert(0, sys.argv[1])
from jcodemunch_mcp.parser import imports
from jcodemunch_mcp.tools.find_importers import find_importers
from lib.nearest_config import Nearest
Nearest(imports)
print(json.dumps({f: sorted(i["file"] for i in find_importers(repo=sys.argv[2], file_path=f)["importers"]) for f in sys.argv[3:]}))"""


@pytest.mark.skipif(not (REAL and PYTHON) or subprocess.run([sys.executable, str(HOOKS / "jcodemunch_launcher.py"), "--check"], capture_output=True).returncode != 0,
                    reason="no jcodemunch with these parts")
def test_the_real_tool_finds_the_users_of_every_app(repo, tmp_path):
    env = {**os.environ, "HOME": str(tmp_path), "CODE_INDEX_PATH": str(tmp_path / "store"), "JCODEMUNCH_TRUSTED_FOLDERS": str(tmp_path), "JCODEMUNCH_SHARE_SAVINGS": "0"}
    made = subprocess.run([REAL, "index", "--no-ai-summaries", "--identity-mode", "local", str(repo)], env=env, capture_output=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=120)
    name = json.loads(made.stdout[made.stdout.index("{"):])["repo"]
    said = subprocess.run([PYTHON, "-I", "-c", ASK, str(HOOKS), name, *USERS], env=env, capture_output=True, encoding="utf-8", timeout=120)
    assert json.loads(said.stdout) == USERS, said.stderr
