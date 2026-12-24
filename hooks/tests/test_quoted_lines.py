"""What `npx -c '…'`, `npm exec -c`, `pnpm exec -c` and `bash -c '…'` run is judged, and it changes nothing for the rest of the command: its `cd` and its variables end with its own
shell. Each command goes through the dispatcher and the four gates of the shipped list. Real git, and nothing else is run."""
import io
import itertools
import json
import subprocess
import sys
import time
import uuid

import pytest

from test_database_tools import _load  # puts the hooks folder on the path
import dispatch
from lib.package_runners import readings

GATES = [one for one in json.loads(dispatch.CONFIG.read_text(encoding="utf-8"))["chains"]["pre-tool-use"]
         if one["id"] in ("production-gate", "dangerous-bash-gate", "settings-protection", "commit-gate")]


@pytest.fixture()
def shop(tmp_path, monkeypatch):
    """A repository of its own outside of the temporary folders that the gates leave alone: its `.env` leads to another machine, and a secrets file is staged. `sub` has nothing of that."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / ".claude"))
    monkeypatch.setenv("CLAUDE_HOOK_DOTSTATE_DIR", str(tmp_path / "dot"))
    (tmp_path / ".claude" / "hooks").mkdir(parents=True)
    (tmp_path / ".claude" / "hooks" / "dispatch.py").write_text("x\n", encoding="utf-8")
    home = tmp_path / "shop"
    (home / "sub").mkdir(parents=True)
    (home / ".env").write_text("DATABASE_URL=postgresql://db.acme.example:5432/app\n", encoding="utf-8")
    for args in (("init", "-q", "-b", "dev"), ("add", "-f", ".env")):
        subprocess.run(["git", "-C", str(home), *args], check=True, capture_output=True)
    return home


@pytest.fixture()
def ask(shop):
    def run(command, session=None, cwd=None, **more):
        payload = {"session_id": session or f"q-{uuid.uuid4().hex}", "tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd or shop), **more}
        return (dispatch.run_chain("pre-tool-use", payload, GATES).get("hookSpecificOutput") or {}).get("permissionDecision")
    return run


SHELLS = ["npx -c ", "npm exec -c ", "pnpm exec -c ", "npx -p typescript --call=", "bash -c ", "sh -c "]
CHANGES_ITS_SHELL = ["cd sub", "cd /usr", "cd /tmp/x", "D=/tmp/x", "export D=/tmp/x", "cd /tmp/x && ls", "pushd /tmp/x", "true; cd /tmp/x", "DATABASE_URL=postgres://localhost/shop_test", "set -a; D=/tmp/x", "unset DATABASE_URL",
                     "echo ok", "builtin cd /tmp/x", "git checkout -b dev2", "git init", "eval cd /tmp/x", "if true; then cd /tmp/x; fi", ". ./x.env", "# cd"]
REFUSED = ["rm -rf \"$D\"/*", "rm -rf build-output", "npx prisma migrate deploy", "git commit -m x", "npx prisma migrate reset --force", "npx vercel --prod", "ssh web1 'docker rm -f shop'", "git push origin main"]


@pytest.mark.parametrize("behind", REFUSED)
def test_a_line_in_a_shell_of_its_own_opens_nothing_behind_it(ask, behind):
    """`npx -c 'cd /tmp/x' && rm -rf build-output` passed, because the `cd` was read as one of the command."""
    assert ask(behind) == "deny", "the case itself has to be one that is stopped"
    for shell, inner, joint in itertools.product(SHELLS, CHANGES_ITS_SHELL, (" && ", "; ")):
        assert ask(f"{shell}'{inner}'{joint}{behind}") == "deny", (shell, inner, joint)


@pytest.mark.parametrize("inner", ["rm -rf src", "prisma migrate reset --force", "npx prisma migrate deploy", "vercel --prod", "ssh web1 \"docker rm -f shop\"", "git push origin main", "git commit -m x", "cd sub && vercel --prod"])
@pytest.mark.parametrize("shell", ["npx -c ", "npm exec -c ", "pnpm exec -c ", "npx --call=", "timeout 60 npx -c ", "cd . && npx -c ", "npx -c 'cd /tmp/x' && npx -c ", "bash -c 'D=/tmp/x'; npx -c "])
def test_what_such_a_line_runs_is_judged(ask, shell, inner):
    assert ask(f"{shell}'{inner}'") == "deny"
    assert ask(f"{shell}'echo \"it is\" && {inner}' && echo done") == "deny"


@pytest.mark.parametrize("command", [
    "bash -c 'vercel --prod'", "bash -c 'cd sub && vercel --prod'", "timeout 60 bash -lc \"npx 'vercel@33' --prod\"", "bash -c 'npx prisma migrate deploy'", "/bin/bash -c \"npx prisma migrate deploy\"", "sudo sh -c 'npx prisma migrate deploy'",
    "npx -c \"vercel --prod -m 'it is out'\"", "bash -c \"npx -c 'vercel --prod'\"", "bash -c \"npx \\\"prisma@5\\\" migrate reset --force\"", "ssh web1 \"npx -c 'docker rm -f shop'\"", "npx \"prisma@^5\" migrate reset --force",
    "npx 'prisma@>=5 <6' migrate deploy", "pnpm dlx \"prisma\" migrate reset", "npx -c \"echo it's\"; rm -rf /srv/shop; echo 'a'", "npx -c 'echo a # b'; rm -rf /srv/shop", "npx 'x@1' && rm -rf /srv/shop",
    " && ".join(["npx -c 'ls'"] * 12) + " && npx -c 'vercel --prod'"])
def test_every_way_to_write_it(ask, command):
    assert ask(command) == "deny"


def test_a_secrets_file_behind_such_a_call_and_inside_of_it(ask, shop, monkeypatch):
    assert ask("npx -c 'cat .env'") == ask("npx -c 'cd /tmp/x' && cat .env") == "deny"
    danger = _load("dangerous-bash-gate")
    monkeypatch.setattr(danger, "_SAFE_RM_PREFIXES", ("/nowhere/",))  # the gate leaves temporary folders alone, and a test has no other place
    for command in ("rm .env", "npx -c 'cd sub' && rm .env", "bash -c 'cd sub' && rm .env", "npx -c 'rm .env'", "npm exec -c 'cd . && rm -f .env'"):
        payload = {"session_id": f"q-{uuid.uuid4().hex}", "tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(shop)}
        said = io.StringIO()
        monkeypatch.setattr(sys, "stdout", said)
        for view in dispatch._views(GATES[1], payload):
            monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(view)))
            danger.main()
        assert '"deny"' in said.getvalue(), command


def test_a_file_of_the_checks_behind_such_a_call_is_asked_about(ask, shop):
    hooks = shop.parent / ".claude" / "hooks"
    for command in ("npx -c 'rm dispatch.py'", "pnpm exec -c \"rm dispatch.py && echo 'ok'\"", "npx -c 'cd /tmp/x' && rm dispatch.py", "bash -c 'cd /tmp/x' && rm dispatch.py"):
        assert ask(command, cwd=hooks) == "ask", command
    assert ask("npx -c 'cat dispatch.py'", cwd=hooks) is None


@pytest.mark.parametrize("command", [
    "npx -c 'tsc && eslint .'", "npx -c 'prisma generate'", "npx \"prisma@^5\" generate", "npx -c 'rm -rf dist && tsc'", "npx -c 'git status'", "npx -c 'git push origin feat/x'", "bash -c 'npm run build && ls dist'", "npx -c 'vercel build && echo done'",
    "DATABASE_URL=postgres://localhost/shop_test npx \"prisma@^5\" migrate reset --force", "DATABASE_URL=postgres://localhost/shop_test npx -c 'prisma migrate reset --force'", "npx tsx -c 'prisma migrate reset'",
    "npx -c 'firebase deploy --project shop-dev'", "bash -c 'firebase deploy --project shop-dev'", "bash -c 'cd sub && fly deploy --app shop-dev'", "npx -c 'cdk synth'",
    # only a text
    "echo \"npx -c 'prisma migrate reset'\"", "echo \"bash -c 'vercel --prod'\"", "grep -rn \"bash -c 'vercel --prod'\" docs", "cat > notes.md <<'E'\nbash -c 'vercel --prod'\nnpx -c 'vercel --prod'\nE"])
def test_the_harmless_ones_stay_free(ask, command):
    assert ask(command) is None


def test_one_second_look_is_enough_for_the_whole_command(ask):
    """A local loss passes when it is sent again, and the further readings of the same command ask for no second one."""
    for n, command in enumerate(("rm -rf src && npx -c 'echo hi'", "npx -c 'rm -rf src'", "rm -rf src && npx -c 'rm -rf lib'")):
        assert [ask(command, session=f"look-{n}") for _ in range(2)] == ["deny", None], command


def test_the_first_reading_is_the_command_itself():
    for shell, inner, behind in itertools.product(SHELLS, CHANGES_ITS_SHELL, REFUSED):
        command = f"{shell}'{inner}' && {behind}"
        assert readings(command, "npx|sh")[0] == command


@pytest.mark.parametrize("flood", ["npx -a ", "npx -p a ", "pnpm -F a exec ", "npx -c '", "npx -c 'a' ", "npm \"", "bash -c 'a' ", "bash -c \"", "x=1 ", "bash -c 'bash -c ", "yarn workspace a ", "npx \"a\" ", "'x' ", "npx -c \"npx -c 'a'\" "])
def test_the_time_grows_with_the_text(ask, flood):
    def cost(text):
        began = time.perf_counter()
        ask(text)
        return time.perf_counter() - began
    harmless = cost("echo hello world vercel " * 1700)
    assert cost("vercel ls; " + flood * (40_000 // len(flood))) < harmless * 20 + 1
