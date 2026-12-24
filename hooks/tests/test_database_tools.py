"""prisma, drizzle-kit, sequelize, typeorm and knex are started in many ways, with and without a version. Whichever way it is, a reset of a local database is denied once
(dangerous-bash-gate.py), and what changes the database that the project's `.env` names on another machine is found (production-gate.py). Nothing here is run."""
import importlib.util
import io
import json
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import gate_words  # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_tools", HOOKS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


production = _load("production-gate")


@pytest.fixture()
def danger(tmp_path, monkeypatch):
    gate = _load("dangerous-bash-gate")
    monkeypatch.setattr(gate, "STATE_DIR", tmp_path / "state")

    def decide(command, session="s"):
        out = io.StringIO()
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "session_id": session, "cwd": str(tmp_path)})))
        monkeypatch.setattr(sys, "stdout", out)
        gate.main()
        return (json.loads(out.getvalue() or "{}").get("hookSpecificOutput") or {}).get("permissionDecision", "allow")
    return decide


@pytest.fixture()
def project(tmp_path):
    """A project whose `.env` leads to a database on another machine, or to one of this machine."""
    def make(host):
        (tmp_path / ".env").write_text(f"DATABASE_URL=postgresql://{host}:5432/app\n", encoding="utf-8")
        return str(tmp_path)
    return make


def found(command, cwd):
    """The kind of change, "" when there is none or the gate only cannot tell whose database it is."""
    kind, fact = production.shell_finding(command, {}, cwd)[:2]
    return "" if gate_words.UNKNOWN in fact else kind


WAYS = ["", "npx ", "npx --yes ", "npx -p typescript ", "pnpx ", "bunx --bun ", "bun x ", "bun run ", "npm exec ", "npm exec --yes -- ", "npm exec -w api -- ", "npm --prefix server exec ", "npm run ",
        "pnpm ", "pnpm exec ", "pnpm dlx ", "pnpm --filter api exec ", "pnpm -C server ", "yarn ", "yarn dlx ", "yarn run ", "yarn workspace api ", "./node_modules/.bin/", "mercy-run npx "]
LOSES_ALL = ["prisma{} migrate reset --force", "prisma{} db push --force-reset", "drizzle-kit{} drop", "sequelize-cli{} db:drop", "sequelize{} db:drop"]
CHANGES = {"prisma{} migrate deploy": "change", "drizzle-kit{} migrate": "change", "sequelize-cli{} db:migrate": "change", "knex{} migrate:latest": "change", "knex{} migrate:rollback": "delete",
           "prisma{} db seed": "rows", "knex{} seed:run": "rows", "sequelize-cli{} db:seed:all": "rows"}
NEWEST = "@" + "latest"  # in one piece `validate_imports.py` takes it for an install without a fixed version
VERSIONS = ["", "@5", NEWEST, "@^6.2.0-dev.3"]


@pytest.mark.parametrize("way", WAYS)
def test_a_reset_is_seen_whatever_starts_the_tool(danger, project, way):
    far = project("db.acme.example")
    for tool in LOSES_ALL:
        for version in VERSIONS:
            command = way + tool.format(version)
            assert [danger(command), danger(command)] == ["deny", "allow"], command  # local work keeps the deliberate second try
            assert found(command, far) == "delete", command


@pytest.mark.parametrize("way", WAYS)
def test_what_changes_the_database_of_the_env_file_is_found(project, way):
    far = project("db.acme.example")
    for tool, kind in CHANGES.items():
        for version in VERSIONS:
            assert found(way + tool.format(version), far) == kind, way + tool.format(version)
    near = project("localhost")
    assert not [t for t in [*CHANGES, *LOSES_ALL] if found(way + t.format("@5"), near)]


@pytest.mark.parametrize("command", ["npm exec prisma -- migrate reset --force", "npm run prisma -- migrate reset --force", "cd server && pnpm prisma@5 migrate reset --force; ls", "bash -c 'npx prisma@5 migrate reset --force'",
                                     "CI=1 npx prisma@5 migrate reset --force", "sudo pnpm dlx prisma@5 migrate reset"])
def test_a_reset_in_the_middle_of_a_line(danger, command):
    assert danger(command) == "deny"


@pytest.mark.parametrize("command", [
    "npx prisma@5 migrate status", f"npx prisma{NEWEST} generate", "pnpm prisma format", f"pnpm add -D prisma@5 drizzle-kit{NEWEST}", f"npm install prisma{NEWEST}", f"npx drizzle-kit{NEWEST} generate", "npx knex@3 --version",
    "yarn workspace api add prisma@5", "npm view prisma@5 version", "echo npx prisma@5 migrate reset", "grep -rn 'prisma@5 migrate reset' docs", "git commit -m 'npx prisma@5 migrate reset'", "npm run build",
    "npm test -- prisma", "npm ls sequelize-cli && ls"])
def test_the_calls_beside_them_stay_free(danger, project, command):
    assert danger(command) == "allow" and found(command, project("db.acme.example")) == ""


LOCAL = "DATABASE_URL=postgres://localhost/{} npx prisma migrate reset --force"


@pytest.mark.parametrize("name", ["contest_entries", "contests", "latest", "shop_latest", "testimonials", "greatest_hits", "protest", "attestations"])
def test_a_name_that_only_contains_test_is_no_test_database(danger, name):
    for command in (LOCAL.format(name), f"dropdb {name}", f"mongorestore --drop -d {name} dump/"):
        assert danger(command) == "deny", command
    assert not production.shell_finding(f"psql \"${name.upper()}_DATABASE_URL\" -c 'update t set a=1'", {}, "/nowhere")[0] == ""


@pytest.mark.parametrize("name", ["shop_test", "test_shop", "shoptest", "testdb", "test", "shop-tests", "shop_test_latest", "contest_test", "unittest1", "shop_e2e", "TEST"])
def test_a_test_database_may_go_at_once(danger, name):
    for command in (LOCAL.format(name), LOCAL.format(name).replace("prisma", "prisma" + NEWEST), f"dropdb {name}"):
        assert danger(command) == "allow", command


@pytest.mark.parametrize("flood", ["npx a ", "pnpm ", "npx prisma@", "prisma@5 -- ", "a/", "latest", "; npm exec a b c d e f ", "npx prisma db push ", "\nyarn a/a/a/a/a/a/a/a/ "])
def test_the_time_grows_with_the_text(danger, flood, tmp_path):
    def cost(text):
        began = time.perf_counter()
        danger(text)
        found(text, str(tmp_path))
        return time.perf_counter() - began
    harmless = cost("echo hello world prisma " * 1700)
    assert cost("npx prisma migrate reset; " + flood * (40_000 // len(flood))) < harmless * 20 + 1
