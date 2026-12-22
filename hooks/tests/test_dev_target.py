"""One start or restart of something whose own name says dev or staging passes without a word of his; nothing else does. No command here is run."""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HOOKS), str(HOOKS / "tests")]
from lib.dev_target import only_dev  # noqa: E402
from test_owner_word import transcript  # noqa: E402

PASSES = """ssh root@web1 'docker restart api-dev'
ssh web1 docker restart api-dev
ssh web1 "docker restart api-dev web-staging" 2>/dev/null
ssh -i ~/.ssh/k.pem -o BatchMode=yes -o ConnectTimeout=8 root@10.0.0.7 'docker start shop-dev-api-1'
ssh web1 'docker compose -p shop-dev up -d'
ssh web1 'cd /srv/shop && docker compose -p shop-staging up -d --build api'
ssh web1 'docker compose -p shop-dev restart'
ssh web1 'pm2 restart api-dev --update-env'
ssh web1 'sudo systemctl restart api-staging.service' 2>&1
ssh web1 'systemctl --user restart dev-api'
fly deploy --app api-dev
cd ~/code/shop && fly deploy --app api-dev
heroku restart -a shop-staging
firebase deploy --project shop-dev""".split("\n")

WAITS = """ssh web1 'docker restart api' 2>/dev/null
ssh prod-host 'docker restart api' 2>/dev/null
ssh dev1 'docker restart api'
ssh dev@web1 'docker restart api'
ssh web1 'npm ci --omit=dev && pm2 restart api'
ssh web1 'npm install --save-dev x && npm run dev && pm2 restart api'
ssh web1 'docker logs api > dev.log; docker restart api'
ssh web1 'docker compose up -d' # dev
ssh web1 'docker restart devops'
ssh web1 'docker restart developer-portal'
ssh web1 'docker restart dev1'
ssh web1 'docker restart land-development-portal'
ssh web1 'docker restart /dev'
ssh web1 'pm2 restart ecosystem.dev.config.js'
ssh web1 'cd /srv/app && pm2 reload ecosystem.staging.config.js --update-env'
ssh web1 pm2 restart dev.json
ssh web1 'pm2 restart apps-dev.yml'
ssh web1 'systemctl restart dev-sda2.swap'
ssh web1 'sudo systemctl restart dev-hugepages.mount'
ssh web1 'systemctl restart api-dev.service.service'
ssh web1 'cd /srv/dev/app && docker compose up -d'
ssh web1 'cd /srv/app-dev && docker compose up -d'
curl -X POST https://coolify.example.dev/api/v1/deploy?uuid=1
curl -X POST "$COOLIFY_URL/api/v1/deploy?uuid=abc123"
ssh dev1 "ssh web1 'docker restart api'"
ssh dev1 "ssh web1 'docker restart api-dev'"
ssh dev1 'cd /srv/lib && npm publish'
ssh dev1 'cd /srv/app && git push'
ssh dev1 'kubectl rollout restart deploy/api'
ssh web1 'docker compose -p shop -f docker-compose.dev.yml up -d'
ssh web1 'docker compose -f docker-compose.dev.yml up -d'
ssh web1 'docker compose -p shop-dev -p shop up -d'
ssh web1 'docker compose -p shop-dev --project-directory /srv/shop up -d'
ssh web1 'docker compose -p shop-dev down'
ssh web1 'docker compose -p shop-dev up -d --remove-orphans'
fly deploy --app shop --config fly.dev.toml
fly deploy --app shop-dev --app shop
gh workflow run deploy.yml --ref dev -f target=web1
ssh web1 'pm2 restart all --env dev'
ssh web1 'pm2 restart api-dev all'
ssh web1 'pm2 startOrRestart ecosystem.config.js --env staging'
ssh web1 './deploy.sh all --skip staging'
ssh web1 './deploy.sh --exclude dev'
heroku pipelines:promote -a shop-staging
ssh web1 'cd /srv/app-dev && pushd ../app && docker compose up -d'
ssh web1 'cd /srv/app-dev && (cd ../app; docker compose up -d)'
ssh web1 'docker restart api-dev api'
ssh web1 'docker restart api-dev; docker restart api'
ssh web1 'docker restart api-dev' && ssh web1 'docker restart api'
ssh web1 'docker restart api-dev & docker restart api'
ssh web1 'docker restart $NAME-dev'
ssh $HOST 'docker restart api-dev'
ssh web1 'docker restart `cat x`-dev'
ssh web1 'docker restart api-live-dev'
ssh web1 'docker rm -f api-dev'
ssh web1 'docker stop api-dev'
ssh web1 'docker start -a api-dev'
ssh web1 'docker restart api-dev' > /etc/hosts
ssh web1 'docker restart api-dev > /srv/app/.env'
ssh -o ProxyCommand='docker restart api' web1 'docker restart api-dev'
ssh -J web2 web1 'docker restart api-dev'
ssh root@shop.example.com 'docker restart api-dev'
ssh prod1 'docker restart api-dev'
ssh web1 'docker -H tcp://web2 restart api-dev'
ssh web1 'systemctl restart nginx api-dev'
ssh web1 'docker restart api-dev' 'docker restart api'
ssh web1 docker restart api-dev; reboot
eval "ssh web1 'docker restart api-dev'"
wrangler deploy --name shop-dev""".split("\n")


@pytest.mark.parametrize("command", PASSES)
def test_a_start_of_what_is_named_dev(command):
    assert only_dev(command)


@pytest.mark.parametrize("command", [*WAITS, "ssh web1 'docker restart api-dev\ndocker restart api'", "ssh web1 'docker restart api-dev'\ndocker restart api", "", "'", "ssh web1 '", "ssh web1 ''"])
def test_everything_else_waits_for_his_word(command):
    assert not only_dev(command)


def gate(tmp_path, command, *said):
    call = {"tool_name": "Bash", "tool_input": {"command": command}, "session_id": "s", "transcript_path": str(transcript(tmp_path, *(said or ["fix the header"]))), "cwd": str(tmp_path)}
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "USERPROFILE": str(tmp_path), "CLAUDE_CONFIG_DIR": str(tmp_path), "CLAUDE_HOOK_STATE_DIR": str(tmp_path / "state")}
    done = subprocess.run([sys.executable, str(HOOKS / "production-gate.py")], input=json.dumps(call), capture_output=True, text=True, timeout=30, env=env)
    assert done.returncode == 0, done.stderr
    return "waits" if '"deny"' in done.stdout else "passes"


def test_the_gate_lets_it_through_unless_he_said_no(tmp_path):
    restart = "ssh web1 'docker restart api-dev' 2>/dev/null"
    assert gate(tmp_path, restart) == "passes" and gate(tmp_path, restart.replace("api-dev", "api")) == "waits"
    assert gate(tmp_path, restart, "don't deploy yet") == "waits"
    assert gate(tmp_path, restart, "don't deploy yet", ("claude", "ok"), "now deploy it") == "passes"
    assert gate(tmp_path, restart, "from now on only dev, nothing on production") == "passes"


@pytest.mark.parametrize("command", [
    "ssh web1 'cd /srv/app-dev && docker compose -f docker-compose.dev.yml up -d'", "ssh dev1 \"ssh web1 'docker restart api'\"", "ssh dev1 ssh web1 docker restart api", "ssh web1 'pm2 restart all --env dev'", "heroku pipelines:promote -a shop-staging",
    "ssh dev1 \"docker exec db psql -c 'UPDATE users SET a=1'\"", "ssh dev1 'sed -i s/a/b/ /srv/app/.env'", "ssh web1 'docker rm -f api-dev'"])
def test_the_gate_holds_the_rest(tmp_path, command):
    assert gate(tmp_path, command) == "waits"


def test_a_flood_is_judged_at_once():
    began = time.perf_counter()
    for text in ("ssh web1 'docker restart " + "api-dev " * 200 + "'", "ssh web1 'docker restart " + "a-" * 900 + "x'", "ssh " + "-q " * 600 + "x", "cd " + "a" * 1900, "ssh web1 docker restart " + "dev-a " * 320 + ";", "ssh web1 'x" + " 2>&1" * 390 + "'", "x" * 1_000_000):
        only_dev(text)
    assert time.perf_counter() - began < 1
