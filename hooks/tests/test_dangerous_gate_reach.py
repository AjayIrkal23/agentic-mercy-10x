"""dangerous-bash-gate: shapes that destroyed data unseen, and clean-up it blocked for nothing (audit HK-06,
2026-12-22). Remote and database deletes never lift on a retry: only the owner's own words do."""
from __future__ import annotations

import importlib.util
import io
import json
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]


@pytest.fixture()
def gate(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("dbg_reach", HOOKS / "dangerous-bash-gate.py")
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "STATE_DIR", tmp_path)
    monkeypatch.delenv("MERCY_MOD_SESSION", raising=False)

    def run(cmd: str, sid: str | None = None, said: str | None = None, tool: str = "Bash", cwd: str = "") -> tuple[str, str]:
        payload = {"tool_name": tool, "tool_input": {"command": cmd}, "session_id": sid or f"r-{abs(hash(cmd))}", "cwd": str(cwd)}
        if said is not None:
            t = tmp_path / "transcript.jsonl"
            t.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": said},
                                     "timestamp": "2026-12-22T10:00:00Z"}) + "\n", encoding="utf-8")
            payload["transcript_path"] = str(t)
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        out = io.StringIO()
        monkeypatch.setattr(sys, "stdout", out)
        m.main()
        h = json.loads(out.getvalue() or "{}").get("hookSpecificOutput") or {}
        return h.get("permissionDecision", "allow"), h.get("permissionDecisionReason", "")
    run.mod = m
    return run


REMOTE_OR_DB = [
    "ssh host 'rm -rf /data/app'", "ssh -o BatchMode=yes root@h \"rm -rf /srv/x\"",
    "sshpass -e ssh u@h 'cd /srv && rm -rf uploads'", "ssh host 'rm -rf dist'",
    "ssh host \"psql -c 'DROP DATABASE app'\"", "ssh host \"psql -c \\\"DROP TABLE users\\\"\"",
    "ssh host 'docker compose down -v'", "ssh host 'docker volume rm pgdata'",
    "ssh host \"docker exec db psql -U a -c 'TRUNCATE users'\"", "ssh win 'rd /s /q D:\\proj'",
    "kubectl exec pod -- sh -c 'rm -rf /data'", "ssh host 'rm -r /srv/app/data/x'", "ssh host rm -rf /srv/x",
    "ssh host 'docker run --rm -v data:/v alpine sh -c \"rm -rf /v/*\"'", "ssh host \"python3 -c \\\"shutil.rmtree('/srv')\\\"\"",
    # the program in a variable or a function, the statement in a variable, `'"'"'`, heredocs
    "SSH=\"ssh -i k u@h\"; $SSH 'rm -rf /srv/x'", "r() { ssh h \"$@\"; }; r 'docker volume rm pg'",
    "Q='drop table users'; ssh h \"psql -c \\\"$Q\\\"\"", "ssh h 'psql -c '\"'\"'DROP TABLE users'\"'\"''",
    "ssh h 'ls -t /backup/*.gz | tail -n +3 | xargs rm -f'", "ssh h 'sudo zfs destroy tank/shop'", "ssh h bash -s <<'EOF'\nrm -rf /srv/x\nEOF","ssh h <<'EOF'\npsql <<SQL\nDROP TABLE users;\nSQL\nEOF",
    "S=/srv/x; ssh h \"rm -rf $S\"", "echo ok && ssh h 'rm -rf /srv/x' | tail -1",
    # a database on another host, or behind a URL nobody can read here
    "psql -h db.acme.in -c 'DROP TABLE users'", "psql \"$DATABASE_URL\" -c 'DELETE FROM users'",
    "mongosh 'mongodb+srv://u:p@c0.x.mongodb.net/app' --eval 'db.dropDatabase()'", "redis-cli -h 10.0.0.9 FLUSHALL",
    "mysql --host=$DB_HOST -e 'truncate table t'",
]


@pytest.mark.parametrize("cmd", REMOTE_OR_DB)
def test_deletes_on_another_machine_never_lift_on_a_retry(gate, cmd):
    for _ in range(3):
        decision, why = gate(cmd, sid="same")
        assert decision == "deny", cmd
    assert "another machine" in why


@pytest.mark.parametrize("cmd", [
    # this machine's own test databases
    "psql -c 'DROP TABLE users'", "psql app -c \"DELETE FROM users\"", "psql app -c \"DELETE FROM users;\"",
    "mysql -e 'truncate table t'", "mongosh --eval 'db.users.deleteMany({})'", "mongosh --eval 'db.dropDatabase()'",
    "redis-cli FLUSHALL", "docker exec db psql -c 'DELETE FROM orders'", "psql -h 127.0.0.1 -c 'DROP TABLE t'",
    "psql postgres://u:p@localhost:5432/app -c 'DROP TABLE t'", "psql -h postgres -c 'truncate t'",
    "D=\"docker exec db\"; $D sh -c 'rm -rf /data'",
    # a local step beside a remote one is still local
    "P=/srv/u/work; ssh h 'docker ps'; rm -rf $P/tmpdb", "ssh h ls && psql -c 'DROP TABLE t'",
    "cat > x.sh <<'EOF'\nssh h 'docker ps'\nEOF\nrm -rf /srv/u/work/logs",
    # a settings change is no deletion: one look, anywhere
    "ssh h \"psql -c \\\"update server_settings set concurrent_builds=3\\\"\"", "psql app -c \"UPDATE users SET role='admin'\"",
])
def test_local_databases_and_updates_keep_the_second_try(gate, cmd):
    assert [gate(cmd, sid="one")[0] for _ in range(2)] == ["deny", "allow"], cmd


def test_the_owners_own_words_reopen_the_retry(gate):
    cmd = "psql -h db.acme.in -c 'DROP TABLE old_logs'"
    assert gate(cmd, sid="s", said="drop the old_logs table pls")[0] == "deny"      # still one look first
    assert gate(cmd, sid="s", said="drop the old_logs table pls")[0] == "allow"
    assert gate(cmd, sid="t", said="why is the page slow?")[0] == "deny"
    assert gate(cmd, sid="t", said="why is the page slow?")[0] == "deny"


def test_a_long_brief_that_merely_mentions_removing_does_not_open_it(gate):
    brief = "Improve the workflow. A skill that nobody needs may be removed, just remove it. " + "Do it well. " * 60
    cmd = "ssh host 'rm -rf /data'"
    assert [gate(cmd, sid="b", said=brief)[0] for _ in range(2)] == ["deny", "deny"]
    asked = brief + "Then delete the old volume on the server."
    assert [gate(cmd, sid="c", said=asked)[0] for _ in range(2)] == ["deny", "allow"]


@pytest.mark.parametrize("cmd", [
    "docker volume rm pgdata", "docker volume prune -f", "docker compose down -v", "docker-compose down --volumes",
    "docker compose -f x.yml down --remove-orphans -v", "docker system prune -af --volumes",
    "git checkout -- .", "git checkout .", "git checkout HEAD -- .", "git checkout -f", "git restore .",
    "git restore --source=HEAD~1 .", "git -C repo restore .", "git stash clear", "git branch -D feature",
    "find src -name '*.ts' -exec rm {} +", "find . -type f -exec rm -f {} \\;", "rm -r src", "rm -R ~/work",
    "cd app && rm -r src", "rm -r /srv/u/work", "rm -r .", "rm -r a/../..", "rm -r a/*", "rm -r $X/a/b", "rm -r a/.git/x",
    "python3 -c \"import shutil; shutil.rmtree('/srv/u/work')\"",
    "node -e \"require('fs').rmSync('/srv/data',{recursive:true})\"",
    "false && S=/tmp/x || rm -rf $S/a", "cd /x && S=/tmp/y && rm -rf $S/a; rm -rf $S/b",
    "cd /x | S=/tmp/y && rm -rf $S/a", "(cd /x && S=/tmp/y) && rm -rf $S/a",
    # behind an `&&` further up a value counts only as a statement of its own: here it may never have been set
    "ls && true; false && S=/tmp/x; rm -rf $S/a", "ls && true; ls &&\nS=/tmp/x\nrm -rf $S/a", "ls && # why\nS=/tmp/x\nrm -rf $S/a", "ls && true; if [ -d a ]; then\nS=/tmp/x\nfi\nrm -rf $S/a",
    "ls && for i in a b; do\nS=/tmp/x\ndone; rm -rf $S/a", "ls && true; f() {\nS=/tmp/x\n}\nrm -rf $S/a", "ls && {\nS=/tmp/x\n}\nrm -rf $S/a", "ls && (cd a\nS=/tmp/x\n)\nrm -rf $S/a",
    "ls && echo 'a\nS=/tmp/x\nb'; rm -rf $S/a", "ls && echo \"a\nS=/tmp/x\nb\"; rm -rf $S/a", "ls && cat <<E\nS=/tmp/x\nE\nrm -rf $S/a", "ls && true; S=/tmp/x | cat; rm -rf $S/a",
    "ls && echo $(cat a\nS=/tmp/x\n); rm -rf $S/a", "ls && echo a \\\nS=/tmp/x\nrm -rf $S/a", "ls && case $1 in\na)\nS=/tmp/x\n;; esac; rm -rf $S/a", "ls && echo \"$(echo \"a\nS=/tmp/x\nb\")\"; rm -rf $S/a",
    "ls && true; S=/tmp/x; S=/srv; rm -rf $S/a", "ls && true; S=/srv/data; rm -rf $S/a", "ls && while read l; do\nS=/tmp/x\ndone < f\nrm -rf $S/a",
    # this machine itself: its disks, its power, the memory guard, everybody's rights
    "sudo wipefs -a /dev/sdb", "cat x.img > /dev/sdb", "sudo parted /dev/sdb mklabel gpt", "shutdown now", "npm run build && sudo reboot", "systemctl suspend", "systemctl --user stop claude-memwatch",
    "crontab -r", "sudo userdel -r dev", "sudo chown -R root ~", "chmod -R 777 /",
    # lists that another program makes, dropped commits, the disk of a virtual machine, a backup, double files, the phone
    "find ~/Videos -name '*.mp4' -print0 | xargs -0 rm -f", "ls -t ~/backups/*.gz | tail -n +3 | xargs -r rm", "git branch | grep -v main | xargs git branch -D; ls", "git reflog expire --expire=now --all; git gc -q --prune=now",
    "virsh destroy win11 && virsh undefine win11 --remove-all-storage", "VBoxManage unregistervm win --delete", "restic -r /mnt/b forget --keep-last 1 --prune", "sudo lvremove -f vg0/data", "fdupes -rdN ~/Pictures",
    "adb shell pm clear com.whatsapp", "adb -s R58M uninstall com.acme.shop; adb logcat -c",
    # the same losses in other words, a whole local database, and the port of an app that he runs himself
    "git fetch -q && git reset -q --hard origin/dev && git status", "git checkout HEAD~1 -- .", "git checkout main .; ls", "git switch -f main",
    "cd server && npx prisma migrate reset --force --skip-seed", "npx prisma migrate reset --force && npm test", "bash -c 'npx prisma migrate reset --force'", "mongorestore --drop --gzip --archive=/srv/b.gz", "dropdb shop", "kill -9 $(lsof -t -i:3000 -i:5173)", "fuser -k 3000/tcp", "npx kill-port 5173",
])
def test_local_data_loss_is_denied_once(gate, cmd):
    assert gate(cmd, sid="one")[0] == "deny", cmd
    assert gate(cmd, sid="one")[0] == "allow", cmd  # local work keeps the deliberate second try


def test_a_refusal_names_a_question_and_words_that_open_it(gate, tmp_path):
    import re

    from lib import owner_word, turns
    reason = gate("ssh h 'psql -c \"DROP TABLE users\"'")[1]
    question, words = re.findall(r"\"([^\"]+Say yes\.|delete [^\"]+)\"", reason)
    answered = [turns.Message(None, "yes", f"The rest is done.\n\n{question}")]
    assert owner_word.opened_by(answered, "delete") and owner_word.opened_by([turns.Message(None, words, "Done.")], "delete")
    assert not owner_word.opened_by([turns.Message(None, "ok thanks", "Done.")], "delete")


def test_a_main_folder_of_a_project_is_no_clean_up(gate, monkeypatch):
    monkeypatch.setattr(gate.mod.os.path, "exists", lambda path: str(path) == "/srv/u/shop/.git")
    for cmd in ("rm -r /srv/u/shop/server", "D=/srv/u/shop/server; rm -r $D", "rm -r /srv/u/shop"):
        assert [gate(cmd, sid="p")[0], gate(cmd, sid="p")[0]] == ["deny", "allow"], cmd
    assert gate("rm -r /srv/u/shop/server/old-export")[0] == gate("rm -r /srv/u/scratch/run-1")[0] == "allow"


def test_everything_in_a_temporary_folder_that_all_sessions_share_is_stopped_once(gate):
    for cmd in ("rm -rf /tmp/*", "rm -rf /tmp/claude-1000/*", "rm -rf /tmp/claude-1000/x/y/scratchpad/*.py", "rm -rf /var/tmp/*/x"):
        assert [gate(cmd, sid="t")[0], gate(cmd, sid="t")[0]] == ["deny", "allow"], cmd
    for cmd in ("rm -rf /tmp/claude-1000/x/y/scratchpad/shots/*", "rm -rf /tmp/part-*", "rm -rf /tmp/mine"):
        assert gate(cmd)[0] == "allow", cmd


@pytest.mark.parametrize("cmd", [
    # scratch and build output
    "cd /repo && S=/tmp/x && rm -rf $S/a", "cd /repo && S=/tmp/x && rm -rf $S/a && mkdir -p $S/a",
    "npx eslint a.ts && echo OK; S=/tmp/x; rm -rf $S/a", "cd /repo && ls\nS=/tmp/x\nrm -rf $S/a && mkdir -p $S/a", "set -a && . ./x.env && set +a; S=/tmp/x; rm -rf $S/a", "F='a b'; npx eslint ${=F} && echo OK; S=/tmp/x; rm -rf $S/a",
    "if [ -d a ]; then ls && true; fi; S=/tmp/x; rm -rf $S/a", "for i in a b; do ls || true; done\nS=/tmp/x\nrm -rf $S/a", "ls | head -3; S=$(mktemp -d); rm -rf $S/a", "cat > a.txt <<'E' && ls\nit's\nE\nS=/tmp/x\nrm -rf $S/a",
    "ls && echo 'x; y' # it's done\nS=/tmp/x; rm -rf $S/a", "f() { ls && true; }; f; S=/tmp/x; rm -rf $S/a", "[[ -d a && -d b ]] && ls; S=/tmp/x; rm -rf $S/a", "(cd a && ls); S=/tmp/x; rm -rf $S/a",
    "rm -rf dist && npm run build", "rm -rf node_modules", "rm -rf ./client/.next packages/a/dist", "rm -rf coverage/",
    "rm -r /tmp/x", "rm -rf /private/tmp/x", "rm -rf /var/folders/ab/cd/T/x", "find /tmp/x -type f -delete",
    "find /tmp/x -name '*.log' -exec rm {} +", "python3 -c \"import shutil; shutil.rmtree('/tmp/x')\"",
    # `rm -r` of a named folder inside a folder
    "rm -r /srv/u/scratch/run-1", "rm -r src/pages/old src/utils/old", "D=/srv/u/scratch/x && mkdir -p $D && rm -r $D",
    # everyday remote and database reads
    "S=/tmp/x; ssh h \"rm -rf $S\"", "ssh h 'S=/tmp/x; rm -rf \"$S\"'", "ssh h ls && git commit -m 'DROP TABLE x'",
    "SSH='ssh h'; $SSH 'rm -rf /tmp/x'", "ssh h 'psql -c '\"'\"'update t set a=1 where id=2'\"'\"''",
    "ssh host 'docker ps && df -h'", "ssh host 'rm -rf /tmp/build'", "ssh host \"grep -n 'rm -rf' deploy.sh\"",
    "ssh host 'psql -c \"SELECT count(*) FROM users\"'", "ssh host 'systemctl restart app'", "ssh-keygen -t ed25519",
    "ssh host 'pm2 restart api'", "psql -c \"DELETE FROM users WHERE id=3\"", "psql -c \"UPDATE t SET a=1 WHERE id=2\"",
    "mongosh --eval 'db.users.deleteMany({a:1})'", "redis-cli GET x", "truncate -s 0 /tmp/x.log",
    # git and docker that lose nothing
    "docker compose down", "docker volume ls", "docker system prune -f", "docker run -v a:b img", "git checkout main",
    "git checkout -b x", "git checkout -- src/a.ts", "git restore src/a.ts", "git restore --staged .", "git branch -d x",
    "git stash", "git stash list", "git branch --show-current", "git rm -r --cached build",
    "git commit -m 'ssh host rm -rf /data; DROP TABLE x; git restore .'",
    "echo 'DELETE FROM users'", "python3 -c \"print('rmtree')\"",
    "systemctl --user status claude-memwatch", "grep -rn reboot docs", "lsblk; wipefs /dev/sdb", "crontab -l", "chown -R me src", "echo 'shutdown now' >> notes.md", "journalctl --list-boots | tail -3; last reboot | head -2",
    "find /tmp/x -name '*.log' | xargs rm -f", "ls -t /tmp/x/*.gz | tail -n +3 | xargs -r rm", "docker ps -aq | xargs docker inspect", "git reflog -5; git gc --auto", "virsh list --all; restic -r /mnt/b forget --keep-last 1 --dry-run", "adb devices; adb install app.apk",
    "adb uninstall com.acme.shop >/dev/null; adb install app/build/app-debug.apk | tail -1", "adb shell pm clear com.acme.shop; adb shell am start -n com.acme.shop/.MainActivity", "adb -s emulator-5554 uninstall com.acme.shop",
    "grep -n \"psql -h db.acme.in -c 'DROP TABLE users'\" docs/x.md | cut -c1-60", "git reset -q HEAD~1", "git checkout main && git pull -q --ff-only", "git switch -c fix/x", "git worktree remove --force ../shop-hotfix",
    "DATABASE_URL=postgresql://postgres:x@localhost:55432/shop_test npx prisma migrate reset --force", "mongorestore --drop --nsFrom 'a.*' --nsTo 'scratch.*' b.gz", "npx prisma migrate dev --name x", "npx supabase db reset", "dropdb --if-exists shop_test",
    "npx playwright test --config e2e.ts; PORT=5199 node dist/x.js & sleep 2; curl -s localhost:5199; kill $(lsof -ti:5199)", "kill 1234", "lsof -i :3000", "sudo apt-get -s purge rustdesk","timeout 60 git -c core.hooksPath=/dev/null clone -q --depth 1 https://x.example/a.git",  # tries only; keeps a stranger's hooks out
    "ssh h 'crontab /tmp/cron'", "ssh h bash -s <<'E'\nsudo reboot\nE", "ssh h 'cat >> ~/.ssh/authorized_keys' < k.pub",  # not this machine: production-gate.py asks
])
def test_ordinary_work_passes(gate, cmd):
    assert gate(cmd)[0] == "allow", cmd


def test_a_soft_remote_step_keeps_the_second_try(gate):
    cmd = "ssh host 'cd app && git fetch && git reset --hard origin/main'"  # a deploy, no data lost
    assert [gate(cmd, sid="d")[0] for _ in range(2)] == ["deny", "allow"]
    assert gate(cmd, sid="e", said="commit push and deploy it")[0] == "allow"


DEPLOY = "commit push and deploy it"


@pytest.mark.parametrize("cmd", [
    "ssh h 'rm -rf /srv/app/dist' && scp -r dist h:/srv/app/", "ssh h 'cd /srv/app && rm -rf node_modules && npm ci && pm2 reload api'", "ssh h 'rm -rf /srv/www/html/* && tar xzf /tmp/d.tgz -C /srv/www/html'",
    "ssh h 'cd /srv && rm -rf app.old && mv app app.old && mv app.new app'", "ssh h 'rm -rf /srv/app/releases/41'"])
def test_what_every_deploy_replaces_goes_with_his_word(gate, cmd):
    assert gate(cmd, said=DEPLOY)[0] == "allow"
    assert [gate(cmd, sid="q", said="is the page slow?")[0] for _ in range(2)] == ["deny", "deny"]


@pytest.mark.parametrize("cmd", [
    "ssh h 'rm -rf /srv/app/uploads'", "ssh h 'cd /srv/app && rm -rf uploads && mv /tmp/u uploads'", "ssh h 'rm -rf /srv/app'", "ssh h 'rm -rf /srv/backups/* && tar xzf d.tgz -C /srv/backups'", "ssh h 'docker compose down -v && docker compose up -d'",
    "ssh h 'docker volume rm pg'", "ssh h 'rm -rf /srv/$APP && mv new /srv/$APP'", "ssh h \"docker exec db psql -c 'drop table users'\"", "ssh h 'rm -rf /srv/app/../data && mv x /srv/app/../data'"])
def test_a_deploy_never_takes_data_along(gate, cmd):
    assert [gate(cmd, sid="u", said=DEPLOY)[0] for _ in range(2)] == ["deny", "deny"]


def test_a_script_file_that_goes_to_another_machine_is_read(gate, tmp_path, monkeypatch):
    monkeypatch.setattr(gate.mod, "_SAFE_RM_PREFIXES", ("/nowhere/",))
    (tmp_path / "wipe.sh").write_text("cd /srv/app\nrm -rf /srv/app/data\n", encoding="utf-8")
    for cmd in ("ssh h 'bash -s' < wipe.sh", "scp wipe.sh h:/tmp/ && ssh h 'bash /tmp/wipe.sh'"):
        assert [gate(cmd, sid="w", cwd=tmp_path)[0] for _ in range(2)] == ["deny", "deny"], cmd
    assert gate("ssh h 'cat > /tmp/wipe.sh' < wipe.sh", cwd=tmp_path)[0] == "allow"


def test_a_secrets_file_that_a_shell_command_replaces_needs_a_copy_or_a_second_try(gate, tmp_path, monkeypatch):
    """No git history holds its values. The write gate protects it from the Write tool, and the shell went around that."""
    monkeypatch.setattr(gate.mod, "_SAFE_RM_PREFIXES", ("/nowhere/",))
    (tmp_path / ".env").write_text("A=1\n", encoding="utf-8")
    for cmd in ("echo A=2 > .env", "cp .env.example .env", "mv new.env .env", "rm -f .env", "printf 'A=2' | tee .env", "cat > .env <<'E'\nA=2\nE"):
        assert [gate(cmd, sid=cmd, cwd=tmp_path)[0] for _ in range(2)] == ["deny", "allow"], cmd
    for name in ("app.sqlite", "id_ed25519", "shop.dump", "unit-test.db"):
        (tmp_path / name).write_text("x\n", encoding="utf-8")
    for cmd in ("rm -f app.sqlite && npm run migrate", "> app.sqlite", "mv new.dump shop.dump", "ssh-keygen -t ed25519 -N '' -f id_ed25519 <<< y"):
        assert [gate(cmd, sid=cmd, cwd=tmp_path)[0] for _ in range(2)] == ["deny", "allow"], cmd
    for cmd in ("rm -f unit-test.db", "rm -f gone.sqlite", "ssh-keygen -lf id_ed25519", "sqlite3 app.sqlite .schema", "cp app.sqlite app.bak && rm app.sqlite", "echo B=2 >> .env", "git rm -q --cached .env", "cp .env .env.bak && cp .env.example .env", "cp .env /srv/keep/.env", "echo A=2 > .env.example", "cd sub && cp .env.example .env", "cat .env.example > other.txt"):
        assert gate(cmd, cwd=tmp_path)[0] == "allow", cmd


def test_a_lockfile_goes_with_the_packages(gate):
    assert gate("rm -rf node_modules package-lock.json && npm install")[0] == "allow"


def test_a_long_path_hides_no_deletion(gate):
    cmd = f"find /srv/u/{'very-long-folder-name/' * 6} -type f -name '*.jpg' -delete"
    assert gate(cmd, sid="f")[0] == "deny"
    assert gate(f"find /tmp/{'very-long-folder-name/' * 6} -type f -delete")[0] == "allow"


def test_monitor_is_a_shell_too(gate):
    assert gate("ssh h 'rm -rf /srv/x'", tool="Monitor")[0] == "deny"


@pytest.mark.parametrize("flood", [
    "docker compose down ", "git checkout -- ", "ssh h 'x' ", "delete from x ", "find a -exec ", "rm -", "update a set ",
    "S=/tmp/x && ", "rmtree('", "ssh h \"\\\"", "db.a.deleteMany({", "a() { ssh ", "a='ssh h'; $a ", "''", "ssh ''",
    "psql -h ", "psql $A", "postgres://", "ssh h <<A\nx\nA\n", "\0" "1\0", "ssh $a ",
    "find a | xargs ", "ls a | xargs rm ", "virsh undefine ", "restic -r a ", "borg a ", "adb -s a ", "fdupes -r ", "apt -y ", "git reflog expire ", "git gc ", "git -c core.hooksPath=a clone ",
])
def test_the_new_matchers_stay_linear(gate, flood):
    """A gate that times out decides nothing: 50 KB of any shape stays near a benign 50 KB."""
    def cost(text):
        t = time.perf_counter()
        gate(text, sid=str(len(text)))
        return time.perf_counter() - t
    base = cost("echo hello world " * 3000)
    assert cost(flood * (50_000 // len(flood))) < base * 20 + 0.5, flood
