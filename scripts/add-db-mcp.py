#!/usr/bin/env python3
"""add-db-mcp.py: add an MCP server that only this repository needs to its .mcp.json.

  cd <repo> && python3 ~/.claude/scripts/add-db-mcp.py [--supabase] [--mongodb] [--project-ref REF] [--dry-run]
  cd <repo> && python3 ~/.claude/scripts/add-db-mcp.py --reticle | --drawio

The two databases are read-only; without a flag they are found in the repo (supabase/ folder or @supabase/* dependency;
mongodb, mongoose, pymongo, motor or mongo-driver). Reticle looks into a running web app, draw.io draws diagrams; both only on
their flag. Entries come from templates/mcp/*.mcp.json, with exact versions.
.mcp.json is shared with the repository, so it keeps plain `npx`. Where the Node on this machine's PATH is too old for them, a local-scope
entry of the same name (~/.claude.json, yours alone, it wins over .mcp.json) starts it on the package's Node (bin/mercy-run), npx outside the repository.
The Supabase project ref comes from --project-ref, else supabase/.temp/project-ref (written by `supabase link`), else stays
${SUPABASE_PROJECT_REF}. Secrets are always ${ENV} references, never values. Other servers in .mcp.json are kept.
Project scope only: refuses in $HOME, in ~/.claude and outside a git repo. Asks nothing; prints what it wrote.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
PACKAGE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PACKAGE / "installer"), str(PACKAGE / "hooks")]
import claude_code  # noqa: E402
import deps  # noqa: E402
import node_js  # noqa: E402
import places  # noqa: E402
import probe  # noqa: E402
from lib import platform as plat  # noqa: E402

TEMPLATES = PACKAGE / "templates" / "mcp"
RUN = PACKAGE / "bin" / "mercy-run"  # one command with the package's Node first on the PATH
# A local-scope entry starts without a question, in the project. There npx takes a copy of the package from node_modules, `node` and `sh` from
# node_modules/.bin (`--prefix` does not change that) and the registry from .npmrc, so a repository could bring the program that gets the token.
AWAY = PACKAGE / "state" / "npx"  # an empty folder: npx starts here. `is_ours` compares the three below word for word: change one, and it needs the old one too
SHELL = ["sh", "-c", 'mkdir -p "$0" && cd "$0" && exec npx "$@"']
BACK = ["sh", "-c", 'p=$PWD k=$2; shift 2; mkdir -p "$0" && cd "$0" && exec npx -p "$k" -y sh -c \'cd "$0" && exec reticle "$@"\' "$p" "$@"']
WINDOWS = ["-e", "const [d, npx] = process.argv.splice(1, 2, ''); require('fs').mkdirSync(d, {recursive: true}); process.chdir(d); require(npx)"]
NAMES = ("supabase", "mongodb", "reticle", "drawio")
REF_RX = re.compile(r"^[a-z0-9]{20}$")
MONGO_DEPS = ("mongodb", "mongoose", "pymongo", "motor", "go.mongodb.org/mongo-driver")


def offered() -> dict[str, dict]:
    return {name: entry for f in sorted(TEMPLATES.glob("*.mcp.json"))
            for name, entry in json.loads(f.read_text(encoding="utf-8"))["mcpServers"].items()}


def git_root() -> Path | None:
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=10, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(out).resolve() if out else None


def _near(root: Path, rel: str) -> list[Path]:
    """rel at the repo root and one directory down (monorepo / nested app)."""
    return [p for p in [root / rel, *(d / rel for d in root.iterdir() if d.is_dir()
                                      and not d.name.startswith(".") and d.name != "node_modules")]
            if p.exists()]


def _dep_text(root: Path) -> str:
    text = []
    for rel in ("package.json", "go.mod", "requirements.txt", "pyproject.toml"):
        for p in _near(root, rel):
            try:
                text.append(p.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                pass
    return "\n".join(text)


def detect(root: Path) -> set[str]:
    deps, found = _dep_text(root), set()
    if _near(root, "supabase/config.toml") or "@supabase/" in deps:
        found.add("supabase")
    if any(re.search(rf'["\s/]{re.escape(d)}["\s@=<>~^]', deps) for d in MONGO_DEPS):
        found.add("mongodb")
    return found


def project_ref(root: Path, given: str | None) -> str | None:
    if given:
        return given
    for p in _near(root, "supabase/.temp/project-ref"):
        ref = p.read_text(encoding="utf-8", errors="ignore").strip()
        if REF_RX.match(ref):
            return ref
    return None


def needs(wanted: set[str], ref: str | None) -> list[str]:
    """What the new servers want from the user before the next start of claude."""
    env = []
    if "supabase" in wanted:
        env += ["SUPABASE_ACCESS_TOKEN"] + ([] if ref else ["SUPABASE_PROJECT_REF (or re-run with --project-ref)"])
    if "mongodb" in wanted:
        env.append("MDB_MCP_CONNECTION_STRING (dev/staging, read-only user)")
    out = ["export before launching claude: " + ", ".join(env)] if env else []
    if "reticle" in wanted:
        out.append("reticle sees an app only when the app itself runs with the Reticle SDK of the same version")
    return out


def node_floor() -> str:
    return next(d["min"] for d in deps.load_manifest()["dependencies"] if d["id"] == "node")


def too_old(program: str, *args: str) -> str:
    """The version of the Node that `program` starts when the servers cannot run on it ("none" when it gives none), else ""."""
    have = probe.version({"probe": [*args, "--version"]}, program, plat.run) if program else ""
    return "" if deps.numbers(have) >= deps.numbers(node_floor()) else have or "none"


def at_home(entry: dict) -> bool:
    """Reticle reads the project it is started in; the other servers need nothing from there."""
    return any(str(a).startswith("@reticlehq/server@") for a in entry["args"])


def on_our_node(entry: dict) -> "dict | None":
    """The same server on the package's Node, for this machine alone. None when the package has no Node here that is new enough, and for Reticle on
    Windows: there cmd.exe looks for every program in the project first."""
    if plat.IS_WINDOWS:  # mercy-run is a shell script: name node and npx by their paths
        node = Path(node_js.path())
        npx = node.parent / "node_modules" / "npm" / "bin" / "npx-cli.js"
        env = {**entry.get("env", {}), "PATH": f"{node.parent}{os.pathsep}{os.environ.get('PATH', '')}"}
        return {**entry, "command": str(node), "args": [*WINDOWS, str(AWAY), str(npx), *entry["args"]], "env": env} if npx.is_file() and not at_home(entry) else None
    if not RUN.is_file() or too_old(str(RUN), "node"):
        return None
    return {**entry, "command": str(RUN), "args": [*(BACK if at_home(entry) else SHELL), str(AWAY), *entry["args"]]}


def _form(args: list) -> list[str]:
    """Arguments without what changes from one release or one project ref to the next."""
    return [re.sub(r"(?<=.)@\d+\.\d+\.\d+$|(?<=^--project-ref=).*", "", str(a)) for a in args]


def is_ours(entry: dict, shipped: dict) -> bool:
    """Only what `on_our_node` writes, or wrote before AWAY: an entry of the user's own can start npx-cli.js or mercy-run too, and hold their own address."""
    command, args = str(entry.get("command") or ""), [str(a) for a in entry.get("args") or []]
    env = {k: v for k, v in (entry.get("env") or {}).items() if not (plat.IS_WINDOWS and k == "PATH")}
    if plat.IS_WINDOWS:
        npx = str(Path(command).parent / "node_modules" / "npm" / "bin" / "npx-cli.js")
        known, starts = command == str(Path(node_js.path())) or places.ours(command), ([*WINDOWS, str(AWAY), npx], [npx])
    else:
        known, starts = command == str(RUN), ([*SHELL, str(AWAY)], [*BACK, str(AWAY)], [shipped["command"]])
    rest = next((args[len(s):] for s in starts if args[:len(s)] == s), None)
    return known and rest is not None and _form(rest) == _form(shipped["args"]) and env.items() <= shipped.get("env", {}).items()


def local_scope(root: Path, name: str, entry: "dict | None", had: bool, dry: bool) -> bool:
    """Write or (`entry` None) take away our local-scope entry of this repository, through Claude Code's own command."""
    claude = claude_code.real()
    add = [claude or "claude", "mcp", "add-json", "-s", "local", name, json.dumps(entry)]
    if dry or not claude or entry and not plat.passes_cmd_exe(add):
        return dry
    removed = had and plat.run([claude, "mcp", "remove", name, "-s", "local"], cwd=root, timeout=60, stdin_devnull=True).returncode == 0
    return removed if entry is None else plat.run(add, cwd=root, timeout=60, stdin_devnull=True).returncode == 0


def local_servers(root: Path) -> dict[str, dict]:
    store = HOME / ".claude.json"
    projects = json.loads(store.read_text(encoding="utf-8")).get("projects") or {} if store.exists() else {}
    return (projects.get(str(root)) or {}).get("mcpServers") or {}


def main() -> int:
    ap =argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in NAMES:
        ap.add_argument(f"--{name}", action="store_true")
    ap.add_argument("--project-ref")
    ap.add_argument("--dry-run", action="store_true", help="print, do not write")
    a = ap.parse_args()

    if a.project_ref and not REF_RX.match(a.project_ref):
        print(f"add-db-mcp: '{a.project_ref}' is not a Supabase project ref (20 lowercase chars)", file=sys.stderr)
        return 2
    root = git_root()
    if root is None:
        print("add-db-mcp: not inside a git repo; nothing was written (project scope only)", file=sys.stderr)
        return 2
    if root in (HOME.resolve(), (HOME / ".claude").resolve()):
        print(f"add-db-mcp: {root} is no project; nothing was written", file=sys.stderr)
        return 2

    wanted = {name for name in NAMES if getattr(a, name)} or detect(root)
    if not wanted:
        print("add-db-mcp: no Supabase or MongoDB found here; name one: --" + ", --".join(NAMES), file=sys.stderr)
        return 1

    servers, ref = offered(), project_ref(root, a.project_ref)
    if "supabase" in wanted and ref:
        servers["supabase"]["args"] = [x.replace("${SUPABASE_PROJECT_REF}", ref) for x in servers["supabase"]["args"]]

    target = root / ".mcp.json"
    try:
        data = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    except json.JSONDecodeError:
        print(f"add-db-mcp: {target} is not valid JSON; nothing was written", file=sys.stderr)
        return 2
    block = data.setdefault("mcpServers", {})
    for name in sorted(wanted):
        verb = "added" if name not in block else "unchanged" if block[name] == servers[name] else "replaced"
        block[name] = servers[name]
        print(f"{verb}: {name}")
    out = json.dumps(data, indent=2) + "\n"
    if not a.dry_run:
        target.write_text(out, encoding="utf-8", newline="\n")  # LF on Windows too
    print(f"{'would write' if a.dry_run else 'wrote'} {target}:\n{out}")
    print("\n".join(needs(wanted, ref)))

    local = local_servers(root)
    old = too_old(places.which("node") or "")  # the Node that a plain `npx` starts here
    for name in sorted(wanted):
        have = local.get(name)
        if have and not is_ours(have, servers[name]):
            print(f"NOTE: local-scope '{name}' in ~/.claude.json overrides this .mcp.json entry "
                  f"(and may not be read-only). To use the template: cd {root} && claude mcp remove {name} -s local")
        elif old and servers[name]["command"] == "npx":
            entry = on_our_node(servers[name])
            if entry and have and all(have.get(k) == v for k, v in entry.items()):
                print(f"unchanged: local-scope '{name}' for this machine")
            elif entry and local_scope(root, name, entry, bool(have), a.dry_run):
                print(f"{'would add' if a.dry_run else 'added'} a local-scope '{name}' for this machine (Node here: {old}), it runs: {entry['command']}\n"
                      f"  .mcp.json keeps plain npx for everyone who shares the repository; they need Node {node_floor()} or newer.")
            else:
                how = "Install that Node" if plat.IS_WINDOWS and at_home(servers[name]) else f'Run the installer (python3 "{PACKAGE / "install.py"}")'
                print(f"NOTE: '{name}' needs Node {node_floor()} or newer and here is {old}: it was not set up for that. {how}, then this command again.")
        elif have and not old and local_scope(root, name, None, True, a.dry_run):  # the Node here is new enough by now
            print(f"{'would remove' if a.dry_run else 'removed'} our local-scope '{name}': the .mcp.json entry works on this machine")
    if not a.dry_run:  # what is really there now: a local-scope entry starts without approval (seen with 2.1.358)
        alone = wanted & set(local_servers(root))
        if wanted - alone:
            print(f"Claude Code asks before it starts {', '.join(sorted(wanted - alone))} from this .mcp.json for the first time.")
        if alone:
            print(f"It does not ask about {', '.join(sorted(alone))}: a local-scope entry starts with the next launch in this repo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
