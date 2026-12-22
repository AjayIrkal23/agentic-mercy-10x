"""code_files.py: what counts as source code, and which folders never get an index."""
from __future__ import annotations

import os
from pathlib import Path

from .repo_context import git_root  # noqa: F401  (re-exported)

# The languages jcodemunch reads, without data formats (JSON, YAML, XML, HTML, TOML): one lock file or export holds more
# "symbols" than the code around it, and a text search finds them.
CODE_EXTENSIONS = frozenset("""
    .py .pyi .js .jsx .mjs .cjs .ts .tsx .mts .cts .vue .svelte .astro .ejs .erb .cshtml .razor .aspx .ascx
    .go .rs .c .h .cc .cpp .cxx .hpp .hh .hxx .ino .m .mm .swift .java .kt .kts .scala .sc .groovy .gradle .dart
    .cs .fs .fsi .fsx .php .rb .rake .lua .luau .pl .pm .r .jl .ex .exs .erl .hrl .hs .lhs .ml .mli .clj .cljs .cljc
    .nim .zig .d .sol .gd .gleam .nix .tcl .lisp .el .rkt .pas .f90 .f95 .f03 .f08 .vhd .vhdl .v .sv .svh .asm
    .sh .bash .zsh .ps1 .psm1 .psd1 .sql .proto .graphql .gql .tf .hcl .css .scss .sass .less .styl
""".split())


def is_package_checkout(root: "str | os.PathLike") -> bool:
    """True for any copy of this package (a clone, a worktree, a staging copy). Never raises."""
    try:
        r = Path(root).expanduser()
        return (r / "hooks" / "dispatch.config.json").is_file() and (r / "installer" / "manifest.json").is_file()
    except (OSError, RuntimeError):
        return False


def is_infra_root(root: "str | os.PathLike | None") -> bool:
    """True for the folders that are never indexed: `$HOME`, `~/.claude`, `~/.codex` and every copy of this package. An index of
    one of them would claim the repositories below it. Never raises."""
    if root is None:
        return False
    try:
        r, h = Path(root).expanduser().resolve(), Path.home().resolve()
        return r in (h, h / ".claude", h / ".codex", Path(__file__).resolve().parents[2]) or is_package_checkout(r)
    except (OSError, RuntimeError):
        return False


__all__ = ["CODE_EXTENSIONS", "git_root", "is_infra_root", "is_package_checkout"]
