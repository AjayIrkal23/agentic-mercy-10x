"""lib/memwatch_victims.py: which processes the memory guard may stop. The first ones are those of the crash of 2026-12-22, when it stopped an 11 MB esbuild
while four `node (vitest 1)` without a parent held 15 GB."""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

from memguard import LOW, NOWHERE, SESSION, CFG, Ladder, env, kills, ladder, local, p, table  # noqa: F401 (env is a fixture)
from lib.memwatch_sample import program_of, read_procs

WORKER = "node (vitest 1)"
ESBUILD = "/x/node_modules/@esbuild/linux-x64/bin/esbuild --service=0.25.4 --ping"


def verdict(q, *others, **kw) -> str:
    procs = [*SESSION, *others, q]
    return ladder(procs, **kw).classify(q, table(procs))


@pytest.mark.parametrize("unit", ["run-p2100888-i2118238.scope", "claude-100.scope", "claude-code-bash", None])
def test_the_crash_of_2026_12_22(unit):
    workers = [p(201, WORKER, 1, 3400, unit), p(202, WORKER, 1, 4200, unit), p(203, WORKER, 1, 3700, unit), p(204, WORKER, 1, 3800, unit)]
    procs = [*SESSION, p(300, "esbuild", 1, 11, unit, cmd=ESBUILD), *workers]
    assert kills(ladder(procs), procs) == [202, 204, 203, 201]


def test_a_swapped_out_worker_counts_with_its_swap():
    procs = [*SESSION, p(201, WORKER, 1, 900), {**p(202, WORKER, 1, 40), "swap_mb": 3500}]
    assert kills(ladder(procs), procs, 5) == [202]


@pytest.mark.parametrize("cmd", [
    "node (vitest 1)", "node (vitest)", "node (vitest 12)", "node (jest 3)", "node (tsc)", "node (playwright 2)",
    "node /x/node_modules/vitest/dist/workers/forks.js", "node --conditions node --max-old-space-size=4096 /x/node_modules/vitest/dist/workers/forks.js",
    "node /x/node_modules/tinypool/dist/entry/process.js", "node --import tsx /x/node_modules/.bin/vitest run",
    "node /x/node_modules/jest-worker/build/workers/processChild.js", "node /x/node_modules/.bin/tsc --noEmit", "node /x/node_modules/vitest/vitest.mjs run"])
def test_workers_without_a_parent_are_victims_even_in_the_scope_of_a_session(cmd):
    assert verdict(p(200, "node", 1, 2000, "claude-100.scope", cmd=cmd)) == "victim"


def test_the_whole_leftover_run_goes_not_only_its_top():
    procs = [*SESSION, p(200, "node", 1, 150, "claude-100.scope", cmd="node /x/node_modules/vitest/vitest.mjs run"), p(201, WORKER, 200, 3000, "claude-100.scope")]
    assert kills(ladder(procs), procs) == [201, 200]


def test_a_user_systemd_as_new_parent_is_no_parent_either():
    procs = [*SESSION, p(40, "systemd", 1, 12, cmd="/usr/lib/systemd/systemd --user"), p(200, WORKER, 40, 3000, "claude-100.scope")]
    assert kills(ladder(procs), procs) == [200]


@pytest.mark.parametrize("cmd, parent, parent_cmd", [
    (WORKER, 100, ""),                                                        # a test run of a living session
    (ESBUILD, 210, "node /x/node_modules/vite/bin/vite.js"), (ESBUILD, 210, "node /x/node_modules/.bin/vite --port 5173"),
    (ESBUILD, 210, "node /x/node_modules/.bin/tsx watch src/server.ts"),
    ("node /x/node_modules/.bin/tsc -b", 210, "npm --prefix server run dev:http"), ("node /x/node_modules/.bin/tsc -b -w", 210, "zsh"),
    ("node /x/node_modules/.bin/webpack serve", 210, "zsh"), ("node /x/node_modules/.bin/next dev", 210, "npm run dev"),
    ("mongod --dbpath /data", 1, ""), ("mongod --port 0", 210, WORKER), ("postgres: app db 127.0.0.1 idle", 1, ""),
    ("node /x/jcodemunch-mcp/server.js", 100, ""), ("python3 -m jdocmunch_mcp", 1, ""),
    ("node --require /x/tsx/dist/preflight.cjs server/evals/run.ts", 1, ""),  # his long evaluations
    ("node (dwg-server)", 1, ""), ("node (vitest-report-server)", 1, ""),
    # the name of a build tool in an argument makes nobody a build
    ("mongod --dbpath /srv/data/cargo", 1, ""), ("node /srv/api/server.js --root /srv/sites/webpack", 1, ""), ("rsync -a /data/code/cargo /mnt/backup/", 1, ""),
    ("vim /x/node_modules/.bin/vitest", 1, ""), ("python3 /x/report.py /x/jest", 1, "")])
def test_what_is_never_stopped(cmd, parent, parent_cmd):
    procs = [*SESSION, p(210, (parent_cmd or "node").split()[0], 1, 60, cmd=parent_cmd or "node"), p(200, cmd.split()[0].rsplit("/", 1)[-1][:15], parent, 5000, cmd=cmd)]
    assert 200 not in kills(ladder(procs), procs)


CODE = "/usr/share/code/code"
CHROME = "/opt/google/chrome/chrome"


@pytest.mark.parametrize("name, cmd, want", [
    ("code", f"{CODE} --type=renderer --vscode-window-config=x", "other"), ("code", f"{CODE} --type=utility --utility-sub-type=node.mojom.NodeService", "other"),
    ("electron", "/usr/lib/electron/electron --type=renderer --user-data-dir=/x/.config/obsidian", "other"),
    ("chrome", f"{CHROME} --type=renderer --lang=en", "victim"), ("chrome", CHROME, "protected"), ("chrome", f"{CHROME} --type=gpu-process", "protected"),
    ("chrome", f"{CHROME} --type=utility --utility-sub-type=network.mojom.NetworkService", "protected"),
    ("firefox", "/usr/lib/firefox/firefox", "protected"), ("firefox", "/usr/lib/firefox/firefox -contentproc 7 tab", "victim"), ("Isolated Web Co", "x", "victim"),
    ("WebKitWebProcess", "x", "victim"), ("cargo", "cargo build", "victim"), ("gradle", "/x/gradle build", "victim"),
    ("tmux", "tmux", "protected"), ("gnome-shell", "gnome-shell", "protected"), ("sshd", "sshd", "protected"), ("ptyxis", "ptyxis", "protected"), ("mongod", "mongod", "other")])
def test_a_tab_may_go_but_no_window_no_editor_and_no_helper_of_all_tabs(name, cmd, want):
    assert verdict(p(200, name, 1, 900, "app-x.scope", cmd=cmd)) == want


@pytest.mark.parametrize("more, want", [({"protected_extra": ["mongod"]}, "protected"), ({"victims_extra": ["mongod"]}, "victim"),
                                        ({"protected_extra": ["mongod"], "victims_extra": ["mongod"]}, "protected")])
def test_his_own_lists_count_and_protection_wins(env, more, want):  # noqa: F811
    assert verdict(p(200, "mongod"), local=local(env, **more)) == want


@pytest.mark.parametrize("name, cmd, want", [
    ("2.1.312", "/opt/u/.local/share/claude/versions/2.1.312 --session-id x", "protected"),
    ("MainThread", "node /u/lib/node_modules/@anthropic-ai/claude-code/cli.js", "protected"), ("bash", "/usr/bin/bash", "victim"), ("2.1.312", "/opt/other/2.1.312", "victim")])
def test_what_runs_below_claude_stays_however_claude_was_installed(name, cmd, want):
    above = [p(610, name, 1, 700, cmd=cmd), p(620, "node", 610, 200, cmd="node /x/typescript-language-server --stdio")]
    assert verdict(p(630, "node", 620, 900, cmd="node /x/tsserver.js"), *above) == want


def test_nothing_goes_that_a_claude_runs_below():
    shell = [p(510, "node", 1, 300, cmd="node /x/node_modules/.bin/webpack"), p(520, "zsh", 510, 5), p(530, "claude", 520, 900)]
    procs = [*SESSION, *shell, p(540, "node", 1, 200, cmd="node /x/node_modules/.bin/webpack")]
    assert kills(ladder(procs), procs) == [540]


def test_what_was_detached_on_purpose_in_the_scope_of_a_session_stays():
    procs = [*SESSION, p(200, "timeout", 1, 1, "claude-100.scope", cmd="timeout 36000 npx vitest run"),
             p(201, "node", 200, 3000, "claude-100.scope", cmd="node /x/node_modules/vitest/vitest.mjs run")]
    assert kills(ladder(procs), procs) == []


def test_a_production_build_is_no_dev_server():
    procs = [*SESSION, p(210, "node", 1, 60, cmd="node /x/node_modules/.bin/vite build"), p(200, "esbuild", 210, 2000, cmd=ESBUILD)]
    assert kills(ladder(procs), procs) == [200]


def test_a_title_counts_only_in_a_project_folder(tmp_path_factory):
    project, other = tmp_path_factory.mktemp("p"), tmp_path_factory.mktemp("o")
    (project / "server" / "src").mkdir(parents=True)
    (project / "server" / "package.json").write_text("{}", encoding="utf-8")
    seen = {str(project / "server" / "src"): "victim", str(other): "other", "/var/tmp/gone/server (deleted)": "victim", "": "victim"}
    assert {cwd: verdict(p(200, WORKER), cwds={200: cwd}) for cwd in seen} == seen


def test_processes_of_other_accounts_are_left_alone():
    procs = [*SESSION, p(700, "node", 1, 3000, "docker-abc.scope", uid=0, cmd=WORKER), p(701, WORKER, 1, 1500)]
    assert kills(ladder(procs), procs) == [701]


def test_the_program_and_its_script():
    assert program_of(["/usr/bin/node", "--import", "tsx", "--inspect", "src/a.ts", "tsc"]) == "/usr/bin/node src/a.ts"
    assert program_of(["cargo", "build"]) == "cargo" and program_of(["node", "-r"]) == "node" and program_of([]) == "" and program_of([WORKER]) == WORKER


@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="reads /proc")
def test_a_real_process_with_a_title_is_recognised(tmp_path):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    proc = subprocess.Popen(["bash", "-c", "exec -a 'node (vitest 1)' sleep 20"], cwd=tmp_path)
    try:
        lad = Ladder(CFG, "/proc", NOWHERE)
        for _ in range(50):
            lad._argv = {}
            if lad.cmd(proc.pid).startswith("node ("):
                break
            time.sleep(0.05)
        row = next(r for r in read_procs() if r["pid"] == proc.pid)
        assert lad.cwd(proc.pid) == str(tmp_path) and lad.is_worker(row)
    finally:
        proc.kill()
        proc.wait()
