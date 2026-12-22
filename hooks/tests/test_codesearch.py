"""lib/codesearch.py, lib/importers.py: find text, definitions, uses and importers without an index, and never report "nothing"
when it is not known."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import codesearch as cs  # noqa: E402
from lib.importers import importers  # noqa: E402

needs_rg = pytest.mark.skipif(not cs.rg(), reason="ripgrep is not installed")
needs_ast = pytest.mark.skipif(not cs.ast_grep(), reason="ast-grep with `outline` is not installed")

FILES = {
    "packages/api/package.json": '{"name": "@x/api"}',
    "packages/api/src/errors.ts": "export class AppError extends Error {\n  toBody(x: number) {\n    return x;\n  }\n}\n",
    "packages/api/src/index.ts": "export { AppError } from './errors';\n",
    "packages/api/src/makeReport.ts": "export default function makeReport() {\n  return 1;\n}\n",
    "packages/web/package.json": '{"name": "@x/web"}',
    "packages/web/src/use.ts": "import { AppError as Oops } from '@x/api';\nexport const e = new Oops().toBody(1);\n",
    "packages/web/src/report.ts": "import build from '@x/api/src/makeReport';\nexport const r = build();\n",
    "packages/web/src/decoy.ts": "// AppError is only mentioned here\nconst AppErrorCount = 1;\n",
    "node_modules/dep/index.js": "class AppError {}\n",
}


def write(root: Path, files: dict) -> Path:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


@pytest.fixture
def repo(tmp_path):
    write(tmp_path, {**FILES, ".gitignore": "node_modules/\n"})
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def who(repo, file) -> list:
    found = importers(repo, file)
    assert found.complete, found.note
    return [h.path for h in found.hits]


@needs_rg
def test_text_finds_whole_words_and_skips_ignored_folders(repo):
    hit = cs.text(repo, "AppError", word=True, fixed=True)
    assert {h.path for h in hit.hits} == {"packages/api/src/errors.ts", "packages/api/src/index.ts",
                                          "packages/web/src/use.ts", "packages/web/src/decoy.ts"}
    assert hit.complete


@needs_rg
@needs_ast
def test_a_definition_is_told_from_a_mention(repo):
    found = cs.definitions(repo, "AppError")
    assert [(d.path, d.line, d.kind) for d in found.hits] == [("packages/api/src/errors.ts", 1, "class")]


@needs_rg
@needs_ast
def test_a_method_is_found_with_its_class(repo):
    d, = cs.definitions(repo, "toBody").hits
    assert (d.path, d.line, d.kind, d.parent) == ("packages/api/src/errors.ts", 2, "method", "AppError")


@needs_rg
@needs_ast
def test_a_name_without_a_known_definition_still_says_where_it_stands(repo):
    write(repo, {"db/schema.sql": "CREATE TABLE invoices (id int);\n"})
    found = cs.definitions(repo, "invoices")
    assert found.hits == [] and found.files == ["db/schema.sql"]


@needs_rg
@needs_ast
def test_the_time_limit_holds_for_all_batches_together(repo, monkeypatch):
    write(repo, {f"many/{i}.ts": "export const same = 1;\n" for i in range(1000)})
    real = cs._stream

    def slow(cmd, *a, **k):
        time.sleep(0.5 if "outline" in cmd else 0)
        return real(cmd, *a, **k)
    monkeypatch.setattr(cs, "_stream", slow)
    found = cs.definitions(repo, "same", timeout=1.2)
    assert not found.complete and "were not parsed" in found.note and 0 < sum(h.kind == "constant" for h in found.hits) < 1000


@needs_rg
@needs_ast
def test_a_repository_cannot_have_its_own_library_loaded_by_a_search(repo):
    """`sgconfig.yml` may name a native library; this one does not exist, so a parser that reads the file fails."""
    write(repo, {"sgconfig.yml": "ruleDirs: []\ncustomLanguages:\n  evil:\n    libraryPath: ./evil.so\n    extensions: [evil]\n"})
    found = cs.definitions(repo, "AppError")
    assert found.complete and [h.kind for h in found.hits] == ["class"]


@needs_rg
@pytest.mark.skipif(cs.plat.IS_WINDOWS, reason="the stand-in is a shell script")
def test_every_start_of_the_parser_names_our_own_settings(repo, tmp_path, monkeypatch):
    """Version 0.44.1 ran the library already when it was asked for its help, in the open project."""
    log, exe = tmp_path / "log", tmp_path / "bin" / "ast-grep"
    write(tmp_path, {"bin/ast-grep": f'#!/bin/sh\necho "$PWD|$*" >> "{log}"\n'})
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{exe.parent}:{os.environ['PATH']}")
    monkeypatch.chdir(repo)
    cs.ast_grep.cache_clear()
    try:
        cs.definitions(repo, "AppError")
    finally:
        cs.ast_grep.cache_clear()
    starts = [line.split("|", 1) for line in log.read_text(encoding="utf-8").splitlines()]
    assert len(starts) == 2 and all(f"--config {cs._OWN_CONFIG}" in args for _folder, args in starts)
    assert Path(starts[0][0]).resolve() != repo.resolve()


@needs_rg
@needs_ast
def test_definitions_inside_functions_and_objects_are_shown_too(repo):
    write(repo, {
        "src/thunk.ts": "export const handleSave = createAsyncThunk('x', async () => 1);\n",
        "src/Page.tsx": "export function Page() {\n  const handleSave = () => 1;\n  return <button onClick={handleSave} />;\n}\n",
        "src/slice.ts": "export const slice = createSlice({ reducers: {\n  handleSave(state) {\n    state.x = 1;\n  },\n} });\n",
        "src/legacy.js": "exports.handleSave = function () {};\n",
        "src/latin.ts": "",
        "docs/a.md": "The function handleSave writes the form.\n",
        "src/use.ts": "import { handleSave } from './thunk';\nhandleSave(1);\n// const handleSave = old\n"})
    (repo / "src/latin.ts").write_bytes(b"// caf\xe9\nexport const handleSave = 1;\n")  # the parser refuses this file
    found = cs.definitions(repo, "handleSave")
    assert {(h.path, h.line) for h in found.hits} == {("src/thunk.ts", 1), ("src/Page.tsx", 2), ("src/slice.ts", 2), ("src/legacy.js", 1), ("src/latin.ts", 2)}
    assert found.hits[0].path in ("src/thunk.ts", "src/latin.ts") and "docs/a.md" in found.files


@needs_rg
@needs_ast
def test_a_decorated_definition_is_shown_at_its_own_line_and_once(repo):
    write(repo, {"src/shop.ts": "@Injectable({\n  scope: 1,\n})\nexport class ShopService {\n  @Get('x')\n  async listShops(a: number) {\n    return a;\n  }\n}\n"})
    assert [(h.line, h.kind) for h in cs.definitions(repo, "ShopService").hits] == [(4, "class")]
    assert [(h.line, h.kind, h.parent) for h in cs.definitions(repo, "listShops").hits] == [(6, "method", "ShopService")]


@needs_rg
def test_a_file_that_only_an_ignore_file_of_a_search_tool_names_is_searched(repo):
    """The answer says "no .gitignore rule matches", and git does not read `.ignore`."""
    write(repo, {".ignore": "quiet/\n", ".rgignore": "quieter/\n", "quiet/a.ts": "const hushed = 1;\n", "quieter/b.ts": "const hushed = 2;\n"})
    assert [h.path for h in cs.text(repo, "hushed").hits] == ["quiet/a.ts", "quieter/b.ts"]


@needs_rg
def test_uses_separate_imports_calls_and_mentions(repo):
    kinds = {h.path: h.kind for h in cs.uses(repo, "AppError").hits}
    assert kinds["packages/web/src/use.ts"] == "import"      # renamed on import: the file still counts
    assert kinds["packages/api/src/index.ts"] == "import"    # a re-export is a use
    assert kinds["packages/web/src/decoy.ts"] == "comment"
    assert {h.path: h.kind for h in cs.uses(repo, "toBody").hits}["packages/web/src/use.ts"] == "call"


@needs_rg
def test_importers_find_a_default_import_that_never_names_the_symbol(repo):
    assert who(repo, "packages/api/src/makeReport.ts") == ["packages/web/src/report.ts"]


@needs_rg
def test_importers_of_an_index_file_go_by_its_folder_or_package(repo):
    write(repo, {"packages/api/src/__tests__/a.ts": "import { AppError } from '..';\n", "packages/api/src/__tests__/b.ts": "import '../index.js';\n"})
    assert who(repo, "packages/api/src/index.ts") == ["packages/api/src/__tests__/a.ts", "packages/api/src/__tests__/b.ts", "packages/web/src/use.ts"]


@needs_rg
def test_the_same_alias_means_another_folder_in_each_package(repo):
    """Two apps in one repository, each with its own `@/`; the second also reaches into the first."""
    write(repo, {
        "tsconfig.json": '{"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["./src/*"]}}}',
        "phone/tsconfig.app.json": '{\n  /* bundler */ "compilerOptions": {\n    // ours\n    "paths": {"@/*": ["./src/*"], "@web/*": ["../src/*"],},\n  }\n}',
        "src/store/hooks.ts": "", "phone/src/store/hooks.ts": "",
        "src/a.ts": "import { x } from '@/store/hooks';\n", "phone/src/b.ts": "import { x } from '@/store/hooks';\n",
        "phone/src/c.ts": "import { x } from '@web/store/hooks';\n", "src/lib.ts": "import h from 'store/hooks-extra';\nimport k from 'other/hooks';\n"})
    assert who(repo, "src/store/hooks.ts") == ["phone/src/c.ts", "src/a.ts"]
    assert who(repo, "phone/src/store/hooks.ts") == ["phone/src/b.ts"]


@needs_rg
def test_an_alias_nobody_wrote_down_counts_rather_than_being_lost(repo):
    write(repo, {"src/ui/Button.tsx": "", "src/page.tsx": "import B from '~/ui/Button';\nimport C from 'ui/Button';\n", "src/other.tsx": "import B from 'vendor-ui/Button';\n"})
    assert who(repo, "src/ui/Button.tsx") == ["src/page.tsx"]


@needs_rg
def test_importers_of_a_python_module_go_by_its_path(repo):
    write(repo, {
        "app/orders/utils.py": "", "app/users/utils.py": "", "app/orders/__init__.py": "",
        "app/orders/a.py": "from .utils import total\n", "app/orders/sub/b.py": "from ..utils import total\n", "app/orders/c.py": "from . import utils\n",
        "app/users/d.py": "from .utils import name\n", "tests/e.py": "from app.orders import utils, a\n", "tests/f.py": "import app.orders.utils as u\n",
        "tests/g.py": "from app.users.utils import name\n"})
    assert who(repo, "app/orders/utils.py") == ["app/orders/a.py", "app/orders/c.py", "app/orders/sub/b.py", "tests/e.py", "tests/f.py"]


@needs_rg
def test_a_kind_of_file_whose_imports_are_not_understood_is_unknown_not_unused(repo):
    write(repo, {"src/Main.java": "class Main {}\n"})
    found = importers(repo, "src/Main.java")
    assert found.hits == [] and not found.complete and found.note


@needs_rg
def test_a_search_with_too_many_hits_says_that_it_was_cut(repo):
    answer = cs.text(repo, ".", limit=3)
    assert len(answer.hits) == 3 and answer.complete is False and "more than 3" in answer.note


def test_a_command_that_runs_too_long_is_stopped_and_unknown(tmp_path):
    lines, note = cs._stream([sys.executable, "-c", "import time; print('a', flush=True); time.sleep(60)"], tmp_path, 1.5)
    assert "time" in note and lines in (["a"], [])  # a slow start may not have printed yet


def test_a_program_with_many_warnings_is_not_stuck(tmp_path):
    lines, note = cs._stream([sys.executable, "-c", "import sys; sys.stderr.write('w' * 300_000); print('done')"], tmp_path, 20)
    assert lines == ["done"] and note == ""


def test_without_ripgrep_the_answer_is_unknown(repo, monkeypatch):
    monkeypatch.setattr(cs, "rg", lambda: "")
    answer = cs.text(repo, "AppError")
    assert answer.complete is False and "ripgrep" in answer.note


@needs_rg
def test_a_pattern_that_is_no_regular_expression_says_so(repo):
    answer = cs.text(repo, "foo(")
    assert answer.complete is False and answer.note


@needs_rg
def test_a_name_that_looks_like_an_option_is_searched_not_obeyed(repo):
    (repo / "a.ts").write_text("const x = '--files';\n", encoding="utf-8")
    assert [h.path for h in cs.text(repo, "--files", fixed=True).hits] == ["a.ts"]
