"""lib/importers.py: a file that is in use never reads as unused, whichever way the code leads to it."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import codesearch as cs  # noqa: E402
from lib.importers import importers  # noqa: E402

pytestmark = pytest.mark.skipif(not cs.rg(), reason="ripgrep is not installed")
needs_ast = pytest.mark.skipif(not cs.ast_grep(), reason="ast-grep with `outline` is not installed")


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)

    def add(files: dict):
        for rel, text in files.items():
            p = tmp_path / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
    add.root = tmp_path
    return add


def kinds(repo, file) -> dict:
    found = importers(repo.root, file)
    assert found.complete, found.note
    return {h.path: h.kind for h in found.hits}


MANY = ", ".join(f"someImportedName{i:02}" for i in range(40))
WAYS = {
    "plain.ts": ("import { toRupees } from '@/lib/money';\n", "import"),
    "long.ts": (f"import {{ {MANY}, toRupees }} from '@/lib/money';\n", "import"),
    "lazy.ts": ("export const load = () =>\n  import(\n    '@/lib/money'\n  );\n", "import"),
    "named.ts": ("export const load = () => import(/* webpackChunkName: \"m\" */ '../lib/money');\n", "import"),
    "template.ts": ("export const load = () => import(`@/lib/money`);\n", "import"),
    "nextline.ts": ("import { toRupees } from\n  '../lib/money';\n", "import"),
    "raw.ts": ("import source from '../lib/money?raw';\n", "import"),
    "worker.ts": ("export const w = new Worker(new URL('../lib/money.ts', import.meta.url));\n", "path"),
    "resolve.js": ("module.exports = require.resolve('../lib/money');\n", "path"),
    "mock.test.ts": ("vi.mock('@/lib/money', () => ({ toRupees: () => 1 }));\n", "mock"),
    "mocklong.test.ts": ("vi.mock(\n  '@/lib/money',\n  () => ({}),\n);\n", "mock"),
    "actual.test.ts": ("const m = await vi.importActual<typeof money>('../lib/money');\n", "mock"),
    "both.test.ts": ("import { toRupees } from '@/lib/money';\nvi.mock('@/lib/money');\n", "import"),
    "page.mdx": ("import { toRupees } from '../lib/money'\n\n# {toRupees(1)}\n", "import"),
    "nul.ts": ("const separator = '\0';\nimport { toRupees } from '../lib/money';\n", "import"),
}
NOT = {
    "comment.ts": "// once this used './money' and '@/lib/money'\n/** see `money.ts` */\nexport const a = 1;\n",
    "route.ts": "app.get('/money', handler);\nget(`${BASE}/money`);\nconst [a] = 'x.y'.split('.');\n",
    "twin.ts": "import { x } from '../other/money';\n",
}


def test_every_way_to_lead_to_a_module_counts_and_nothing_else(repo):
    repo({"tsconfig.json": '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}', "src/lib/money.ts": "", "src/other/money.ts": "",
          **{f"src/ways/{n}": text for n, (text, _kind) in WAYS.items()}, **{f"src/not/{n}": text for n, text in NOT.items()}})
    assert kinds(repo, "src/lib/money.ts") == {f"src/ways/{n}": kind for n, (_text, kind) in WAYS.items()}


def test_a_path_from_base_url_counts_also_when_it_is_one_word(repo):
    """`import("routes")` was missed, and the last line said that everything had been searched."""
    repo({"server/tsconfig.json": '{"compilerOptions": {"baseUrl": "./src"}}', "server/src/routes/index.ts": "", "server/src/app.ts": "const load = () => import('routes');\n",
          "server/src/express.d.ts": "", "server/src/old.ts": "import express from 'express';\nimport { a } from 'other/routes';\n", "web/app.ts": "import routes from 'routes';\n"})
    assert kinds(repo, "server/src/routes/index.ts") == {"server/src/app.ts": "import"}


def test_a_worker_that_is_only_named_by_its_file_is_in_use(repo):
    repo({"src/jobs/pdf.worker.ts": "", "src/jobs/start.ts": "new Worker(new URL('./pdf.worker.ts', import.meta.url));\n",
          "src/main.js": "new Worker(path.join(__dirname, 'jobs', 'pdf.worker.js'));\n"})
    assert kinds(repo, "src/jobs/pdf.worker.ts") == {"src/jobs/start.ts": "path", "src/main.js": "path"}


def test_a_pattern_that_loads_a_folder_leads_to_its_files(repo):
    repo({"tsconfig.json": '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}',
          "src/ops/add.ts": "", "src/ops/add.test.ts": "", "src/ops/deep/sub.ts": "",
          "src/registry.ts": "load(import.meta.glob<Record<string, unknown>>(['./ops/*.ts', '!./ops/*.test.ts']));\n",
          "src/all.ts": "load(import.meta.glob('@/ops/**/*.{ts,tsx}'));\n", "src/other.ts": "load(import.meta.glob('./pages/*.tsx'));\n",
          "src/root.ts": "load(import.meta.glob('/src/ops/deep/*.ts'));\n", "src/old.js": "require.context('./ops', true, /\\.ts$/);\n"})
    assert kinds(repo, "src/ops/add.ts") == {"src/registry.ts": "glob", "src/all.ts": "glob", "src/old.js": "glob"}
    assert set(kinds(repo, "src/ops/add.test.ts")) == {"src/all.ts", "src/old.js"}
    assert set(kinds(repo, "src/ops/deep/sub.ts")) == {"src/all.ts", "src/root.ts", "src/old.js"}


def test_a_package_may_name_its_parts_as_it_likes(repo):
    repo({"ui/package.json": '{"name": "@x/ui", "exports": {".": "./src/start.ts", "./button": "./src/components/button.tsx"}}',
          "ui/src/start.ts": "", "ui/src/components/button.tsx": "", "ui/src/components/card.tsx": "",
          "web/a.ts": "import { Button } from '@x/ui/button';\n", "web/b.ts": "import { all } from '@x/ui';\n", "web/c.ts": "import { Button } from '@x/ui/dist/button';\n"})
    assert set(kinds(repo, "ui/src/components/button.tsx")) == {"web/a.ts", "web/c.ts"}
    assert set(kinds(repo, "ui/src/start.ts")) == {"web/b.ts"}
    assert kinds(repo, "ui/src/components/card.tsx") == {}


def test_a_file_that_no_code_leads_to_is_looked_for_in_files_of_other_kinds(repo):
    repo({"web/src/main.tsx": "", "web/index.html": '<script type="module" src="/src/main.tsx"></script>\n',
          "srv/src/server.ts": "", "srv/package.json": '{"scripts": {"dev": "tsx watch src/server.ts"}}', "docs/map.md": "The server starts in `srv/src/server.ts`.\n",
          "other/src/server.ts": "", "src/lonely.ts": "", "docs/x.md": "lonely.tsx and my-lonely.ts are other files.\n"})
    assert kinds(repo, "web/src/main.tsx") == {"web/index.html": "path"}
    assert kinds(repo, "srv/src/server.ts") == {"srv/package.json": "named", "docs/map.md": "document"}
    assert kinds(repo, "src/lonely.ts") == {}


def test_python_modules_in_brackets_and_in_strings(repo):
    repo({"app/__init__.py": "", "app/views/__init__.py": "from app.views import (  # each one registers itself\n    alerts,\n    menu as main_menu,  # (last)\n)\n",
          "app/views/alerts.py": "", "app/views/menu.py": "", "app/views/slash.py": "from app.views import alerts, \\\n    menu\n",
          "app/views/list.py": "names = [\n    menu,\n]\n", "tests/test_a.py": "@patch('app.views.menu.draw')\ndef test_x(m): ...\n", "app/start.py": "from . import VERSION\n"})
    assert kinds(repo, "app/views/menu.py") == {"app/views/__init__.py": "import", "app/views/slash.py": "import", "tests/test_a.py": "string"}
    assert kinds(repo, "app/views/alerts.py") == {"app/views/__init__.py": "import", "app/views/slash.py": "import"}
    assert kinds(repo, "app/__init__.py")["app/start.py"] == "import"


@needs_ast
def test_go_files_are_used_through_their_package_and_by_the_files_beside_them(repo):
    repo({"go.mod": "module example.com/net\n\ngo 1.24\n", "client.go": "package net\n\nfunc Dial() int { return retry() }\n",
          "retry.go": "package net\n\nfunc retry() int { return 3 }\n", "cmd/a/main.go": 'package main\n\nimport "example.com/net"\n\nfunc main() { net.Dial() }\n',
          "wire/packet.go": "package wire\n\nfunc Decode() {}\n", "wire/unused.go": "package wire\n\n// Decode is elsewhere\nvar spare = 1\n",
          "cmd/b/main.go": 'package main\n\nimport w "example.com/net/wire"\n\nfunc main() { w.Decode() }\n', "cmd/c/main.go": 'package main\n\nimport "other.org/wire"\n'})
    assert kinds(repo, "retry.go") == {"cmd/a/main.go": "import", "client.go": "same folder"}
    assert kinds(repo, "wire/packet.go") == {"cmd/b/main.go": "import"}  # a comment beside it is no use
