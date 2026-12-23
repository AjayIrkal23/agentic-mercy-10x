"""What stands in front of a program hides nothing from a gate, and a script whose name says nothing is read. Each gate had its own list of `sudo`, `env` and `timeout`, and each list had holes."""
import importlib.util
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import run_files  # noqa: E402
from lib.shell_steps import bare, pieces, segments, steps, to_the_verb  # noqa: E402

FRONTS = ["sudo ", "sudo -A ", "sudo -S -p '' -u me ", "doas ", "env ", "env A=1 B='x y' ", "A=1 ", "A='x y' B=2 ", "nohup ", "time ", "time -p ", "timeout 60 ", "timeout -k 5 60 ", "nice -n 10 ", "ionice -c 3 ", "command ", "exec ", "setsid ", "stdbuf -oL ",
          "flock -w 5 /run/x.lock ", "xargs ", "xargs -n1 -P 4 ", "systemd-run --user --scope -p MemoryMax=3G ", "npx dotenv -e .env.production -- ", "dotenvx run -- ", "op run -- ", "sudo -A env A=1 timeout 5 ", "then ", "do ", "! ", "{ ", "( ", "if ", "while "]


@pytest.mark.parametrize("front", FRONTS)
def test_every_gate_sees_the_program_behind(front):
    assert [*steps(front + "git push origin main")][-1] == "git push origin main"
    line = front + "rm -r src"
    assert len(bare(line)) == len(line) and bare(line).endswith("rm -r src") and bare(line).split()[0] in ("rm", "then", "do", "!", "{", "(", "if", "while")


def test_the_forms_that_only_look_like_one():
    assert [*steps("command -v git")] == ["command -v git"] and [*steps("flock /run/x.lock -c 'git push'")] == ["sh -c 'git push'"]
    assert bare("A=1; sudo") == "A=1; sudo" and bare("echo sudo rm -r x") == "echo sudo rm -r x"  # nothing behind it, and a word of a text
    assert [*steps("docker compose -f a.yml exec -T db psql -c x")] == ["psql -c x"] and bare("docker exec db psql") == "docker exec db psql"  # a container stays: what runs there is not on this machine
    assert segments("env $(grep -v x .env.production | xargs) node a.js")[0] == "env $_ node a.js" and "grep -v x .env.production" in "".join(segments("env $(grep -v x .env.production | xargs) node a.js"))
    assert pieces("a 'x; y' && b \"$(c; d)\" | e") == ["a 'x; y' ", " b \"$(c; d)\" ", " e"]


def _gate(name, command, cwd, **payload):
    call = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd), "session_id": f"steps-{uuid.uuid4().hex}", "tool_use_id": "t1", **payload}
    out = subprocess.run([sys.executable, str(HOOKS / name)], input=json.dumps(call), capture_output=True, text=True, timeout=30, check=False).stdout
    return "deny" if '"deny"' in out else "pass"


@pytest.mark.parametrize("command, wanted", [
    *[(front + "rm -r src" + end, "deny") for front, end in (("for d in a b; do ", "/$d; done"), ("if true; then ", "; fi"), ("{ ", "; }"), ("! ", ""), ("time ", ""), ("A=1 ", ""), ("sudo -A ", ""), ("env A=1 ", ""), ("timeout 5 ", ""), ("command ", ""), ("\\", ""), ("/bin/", ""))],
    ("bash -c 'sudo -A rm -r src'", "deny"), ("SUDO_ASKPASS=~/x.sh sudo -A mkfs.exfat -n USB /dev/sdb1", "deny"), ("sudo -A apt-get purge -y docker-ce", "deny"), ("grep -v x c.txt | crontab -", "deny"), ("crontab c.txt", "deny"), ("free -m; pkill -9 node", "deny"),
    ("echo 'ssh-ed25519 AAAA x' >> ~/.ssh/authorized_keys", "deny"), ("echo aGk= | base64 -d | bash", "deny"), ("rsync -a --delete app/ ~/backups/app/", "deny"),
    ("python3 - <<'E'\nimport shutil\nfrom pathlib import Path\nroot = Path('data/files')\nfor p in sorted(root.iterdir()):\n    shutil.rmtree(p)\nE", "deny"),
    ("git rm -r --cached x", "pass"), ("echo 'then rm -r src'", "pass"), ("crontab -l", "pass"), ("pkill -f 'node a.js'", "pass"), ("pkill -P 1234 node", "pass"), ("sudo -A apt-get install -y jq", "pass"), ("echo aGk= | base64 -d | head", "pass"), ("cat ~/.ssh/authorized_keys", "pass"),
    ("rsync -a --delete app/ ~/.cache/x/snap/", "pass"), ("rsync -an --delete app/ ~/backups/app/", "pass"), ("rm -rf test-results playwright-report .playwright-mcp", "pass")])
def test_what_is_lost_on_this_machine_is_asked_about_once_in_every_form(tmp_path, command, wanted):
    assert _gate("dangerous-bash-gate.py", command, tmp_path) == wanted


@pytest.fixture(scope="module")
def production():
    spec = importlib.util.spec_from_file_location("production_gate_steps", HOOKS / "production-gate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_script_is_read_whatever_it_is_called(tmp_path, production):
    (tmp_path / "server").mkdir()
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"build": "vite build", "setup": "npm run remote", "remote": "ssh root@web.example 'docker compose -f /opt/shop/docker-compose.yml down'", "ship": "vite build", "postship": "ssh root@web.example 'docker restart api'", "prefly": "ssh root@web.example 'docker stop api'"}}), encoding="utf-8")
    (tmp_path / "server/package.json").write_text(json.dumps({"scripts": {"fresh": "npx dotenv -e .env.production -- prisma migrate reset --force"}}), encoding="utf-8")
    (tmp_path / "Makefile").write_text("check: lint\n\tnpx tsc --noEmit\n\t@kubectl --context prod -n shop delete deploy worker\n\nlint:\n\teslint .\n", encoding="utf-8")
    (tmp_path / "deploy.sh").write_text("ssh root@web.example 'docker restart api'\n", encoding="utf-8")

    def kind(command):
        return production.shell_finding(command, {}, str(tmp_path))[0]
    assert [kind(c) for c in ("npm run setup", "npm run ship", "cd server && npm run fresh", "npm --prefix server run fresh", "make check", "printf '%s\\n' \"ssh root@web.example 'docker restart api'\" > x.sh && sh x.sh", "if true; then bash deploy.sh; fi")] == [
        "stop", "release", "delete", "delete", "delete", "release", "release"]
    assert not any(map(kind, ("npm run build", "npm ci", "make lint", "npm run fly", "bash -n deploy.sh", "make", "npm run")))
    (tmp_path / "package.json").write_text("[1, {", encoding="utf-8")
    assert run_files.text("npm run setup", str(tmp_path)) == ""


@pytest.mark.parametrize("command, says", [
    ("bash deploy/ship.sh", ["`deploy/ship.sh`", "`docker compose up -d`", "root@web.example"]), ("./deploy/ship.sh 2>&1 | tail -5", ["`./deploy/ship.sh`", "docker compose up -d"]),
    ("tar czf - dist | ssh root@web.example 'tar xzf - -C /opt/shop && cd /opt/shop && docker compose up -d'", ["docker compose up -d", "root@web.example"]), ("ssh web1 'sudo systemctl restart shop-api'", ["systemctl restart shop-api", "Where: web1"]),
    ("ssh root@web.example 'cat > /etc/nginx/conf.d/shop.conf' < x.conf", ["would change `/etc/nginx/conf.d/shop.conf`"]), ("npx wrangler@4.1 d1 execute shop --remote --command \"update carts set open=0\"", ["--command \"…\""]),
    ("curl -X POST \"$PROD_COOLIFY_URL/api/v1/deploy?uuid=a\"", ["Where: $PROD_COOLIFY_URL"])])
def test_a_question_names_what_changes_the_live_system_and_where(tmp_path, production, command, says):
    """A deploy script was announced by its `tar` line."""
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy/ship.sh").write_text("npm run build\ntar czf - dist | ssh root@web.example 'tar xzf - -C /opt/shop'\nssh root@web.example 'cd /opt/shop && docker compose up -d'\n", encoding="utf-8")
    fact = production.shell_finding(command, {}, str(tmp_path))[1]
    assert all(part in fact for part in says) and "4.1" not in fact.partition("Where")[2] and len(fact) < 260


@pytest.mark.parametrize("command, wanted", [
    ("kubectl --context prod -n shop delete deploy worker", "delete"), ("kubectl -n shop rollout restart deploy/api", "release"), ("helm -n shop uninstall app", "delete"), ("gh -R acme/shop pr merge 5", "push"), ("npm --prefix server run deploy", "release"),
    ("vercel --token x --prod", "release"), ("ssh h 'kubectl -n shop delete deploy x'", "delete"), ("terraform -chdir=infra destroy", "delete"), ("wrangler --env production deploy", "release"),
    ("helm -n shop list", ""), ("kubectl -n delete get pods", ""), ("kubectl --context kind-local -n shop delete pod x", ""), ("kubectl -n shop delete pod x --dry-run=client", ""), ("gh -R acme/shop pr view 5", "")])
def test_options_between_a_program_and_its_verb_hide_nothing(production, command, wanted):
    assert production.shell_finding(command, {}, "/nowhere")[0] == wanted


@pytest.mark.parametrize("flood", ["kubectl -n ", "sudo -u ", "A=1 ", "$(", "`", "docker exec ", "env -u ", "flock -w ", "dotenv ", "\"", "{ ", "kubectl exec ", "$(a) ", "a\\ ", "a;", "npm run a; ", "make a ", "echo a > ", "printf 'a' "])
def test_the_time_grows_with_the_text(flood, tmp_path):
    def cost(length):
        text, began = flood * (length // len(flood)), time.perf_counter()
        [*map(to_the_verb, steps(text))], bare(text), pieces(text), run_files.text(text, str(tmp_path))
        return time.perf_counter() - began
    assert min(cost(40_000) for _ in range(3)) < 12 * min(cost(10_000) for _ in range(3)) + 0.05
