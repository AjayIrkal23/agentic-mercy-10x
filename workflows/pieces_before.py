"""`pieces.py before`: a command of the project on the state in which a build began, or on the present one without some files. That proves what is older than
the build, and what comes from somebody else who works in the same repository: `build` reports both and corrects neither."""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from pieces_common import TOOLS, git, top_folder

PACKAGE = Path(__file__).resolve().parents[1]
SECONDS = 540  # an agent's own command ends after ten minutes at the latest, and this one cleans up behind itself
MANIFESTS = ("*package.json", "*pyproject.toml", "*requirements.txt", "*go.mod")
HEAVY = re.compile(r"tsc|type-?check|build|mypy|pyright", re.I)
LARGE = 5_000_000  # bytes. A new file above that is a film or a database: it would only fill his `.git`, and no check of the code needs it


def snapshot(top: Path) -> str:
    """The name of a commit with everything as it lies there now, also what nobody has committed. His index, his branch and his files stay as they are, and
    git drops the commit after two weeks. "" when it cannot be made."""
    try:
        with tempfile.TemporaryDirectory() as tmp:
            index, his = Path(tmp) / "index", top / git(top, "rev-parse", "--git-path", "index", must=True).strip()
            if his.is_file():
                shutil.copy2(his, index)
            env = {"GIT_INDEX_FILE": str(index), **{f"GIT_{who}_{what}": "build" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}}
            large = [n for n in git(top, "ls-files", "-o", "--exclude-standard", "-z").split("\0") if n and (top / n).is_file() and (top / n).stat().st_size > LARGE]
            git(top, "add", "-A", "--ignore-errors", "--", ".", ":(exclude,glob)**/.env*", *(f":(exclude,glob)**/{t}/**" for t in TOOLS), *(f":(exclude,literal){n}" for n in large),
                must=True, env=env)
            head = git(top, "rev-parse", "--verify", "--quiet", "HEAD").strip()
            tree = git(top, "write-tree", must=True, env=env).strip()
            return git(top, "commit-tree", tree, *(["-p", head] if head else []), "-m", "the state before a build", must=True, env=env).strip()
    except (OSError, ValueError):
        return ""


def kept(run: Path) -> str:
    """The state before the first package; "" when it was not kept."""
    try:
        return (run / "state.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def before(a) -> dict:
    home = Path(a.root).expanduser().resolve()
    top, state = top_folder(home), kept(Path(a.run).expanduser())
    start = state and snapshot(top) if a.without else state
    if not start:
        raise ValueError("the state before this build was not kept: count nothing as older than it")
    sys.path[:0] = [str(PACKAGE / "hooks"), str(PACKAGE / "scripts")]
    import prove_test_fails as prove
    from lib import platform as plat, turn_env
    work, links = Path(tempfile.mkdtemp(prefix="before-", dir="/var/tmp" if Path("/var/tmp").is_dir() else None)).resolve(), []  # /tmp can lie in memory
    tree = work / "tree"
    try:
        git(top, "-c", f"core.hooksPath={work / 'none'}", "worktree", "add", "--quiet", "--detach", str(tree), start, must=True)
        for name in a.without or []:
            if git(top, "ls-tree", state, "--", name).strip():
                git(tree, "checkout", "--quiet", state, "--", name, must=True)
            else:
                (tree / name).unlink(missing_ok=True)
        links = prove.link_untracked(top, tree, [Path(n) for n in ("x", *git(tree, "ls-files", *MANIFESTS).splitlines())])
        shell, here = ["cmd", "/c", a.command] if plat.IS_WINDOWS else ["sh", "-c", a.command], tree / home.relative_to(top)
        free = (plat.mem_probe() or {}).get("mem_available_mb") or 0
        most = "types" if HEAVY.search(a.command) and free > turn_env.CAP_MB["types"] + turn_env.SPARE_MB else "test"  # the memory it may take
        code, text = turn_env.sh(most, shell, here, SECONDS)
    except turn_env.Skip as why:
        raise ValueError(f"it did not run ({why}), so it proves nothing") from None
    finally:
        for link in links:  # before the tree goes: a delete must never follow a link into the real folders
            (os.rmdir if plat.IS_WINDOWS and link.is_dir() else os.unlink)(link)
        shutil.rmtree(work, ignore_errors=True)
        git(top, "worktree", "prune")
    return {"on": f"the present state without {', '.join(a.without)}" if a.without else "the state before the build", "exit": code, "output": text[-6000:]}
