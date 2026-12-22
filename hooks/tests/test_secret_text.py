"""What counts as a live credential, in a commit and in a log. Every value here is invented and put together at run time, so no scanner takes this file for a leak."""
import base64
import json
import random
import string
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import scrub, secret_text  # noqa: E402

rng = random.Random(11)


def r(length, alphabet=string.ascii_letters + string.digits):
    return "a1" + "".join(rng.choice(alphabet) for _ in range(length - 2))


def jwt(role):
    part = [base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=") for d in ({"alg": "HS256", "typ": "JWT"}, {"iss": "supabase", "role": role, "exp": 1})]
    return ".".join([*part, r(43)])


HEX, UP = "0123456789abcdef", string.ascii_uppercase + string.digits
SURE = {
    "MongoDB address": f'mongoose.connect("mongodb+srv://admin:{r(14)}@cluster0.ab1cd.mongodb.net/app")', "Postgres address": f"DATABASE_URL=postgresql://app:{r(16)}@db.acme.co:5432/app",
    "Redis address": f"url: 'redis://default:{r(20)}@203.0.113.9:6379',", "AWS secret": f'aws_secret_access_key = "{r(40)}"', "AWS key id": "AKIA" + "".join(rng.choice(UP) for _ in range(16)),
    "Stripe": f"new Stripe('sk_{'live'}_{r(48)}')", "Razorpay": f"key_id: 'rzp_{'live'}_{r(14)}'", "Telegram": f"new Bot('{rng.randint(10**9, 10**10 - 1)}:AA{r(33)}')", "GitHub": f"T=ghp_{r(36)}",
    "GitLab": f"glpat-{r(20)}", "OpenAI project": f"sk-proj-{r(12)}_{r(20)}-{r(40)}", "Anthropic": f"sk-ant-api03-{r(60)}", "SendGrid": f"SG.{r(22)}.{r(43)}",
    "Slack webhook": f"https://hooks.slack.com/services/T{r(8)}/B{r(8)}/{r(24)}", "Google client secret": f"GOCSPX-{r(28)}", "npm": f"//registry.npmjs.org/:_authToken=npm_{r(36)}",
    "Coolify token": f"Authorization: Bearer 3|{r(48)}", "Supabase service role": f"SUPABASE_KEY={jwt('service_role')}", "private key": '"private_key": "-----BEGIN ' + 'PRIVATE KEY-----\\nMIIE' + r(40)}
GUESS = {
    "JWT_SECRET in code": f'const JWT_SECRET = "{r(40)}";', "in yaml": f'  JWT_SECRET: "{r(40)}"', "without quotes": f"JWT_SECRET={r(40)}", "exported": f"export API_TOKEN={r(30)}",
    "DB_PASSWORD": f'DB_PASSWORD = "{r(12)}#{r(6)}"', "camel case": f"dbPassword: '{r(18)}',", "accessToken": f"const accessToken: string = '{r(44)}'", "clientSecret": f"clientSecret: '{r(32)}'",
    "SMTP": f"auth: {{ user: 'no-reply', pass: '{r(16)}' }}", "MSG91": f"authkey: '{r(24)}'", "Google key of a web app": f"apiKey: 'AIza{r(35)}'"}


@pytest.mark.parametrize("name", SURE)
def test_a_shape_that_nothing_else_has_is_sure(name):
    assert secret_text.kind(SURE[name]) in secret_text.SURE


@pytest.mark.parametrize("name", GUESS)
def test_a_random_value_beside_a_telling_name_is_a_guess(name):
    assert secret_text.kind(GUESS[name]) == secret_text.GUESS


@pytest.mark.parametrize("line", [
    'DATABASE_URL="postgres://postgres:postgres@localhost:5432/app"', "MONGO_URL=mongodb://root:rootpw99@mongo:27017/app", "`mongodb+srv://${user}:${pass}@${host}/app`",
    "mongodb+srv://<user>:<password>@cluster0.ab1cd.mongodb.net/app", "JWT_SECRET=your_jwt_secret_here_change_me_1", "JWT_SECRET=${JWT_SECRET}", "password: hashedPassword,", "token: generateToken(user.id, '15m'),",
    "forgotPassword: 'auth.password.forgot-link',", "const TOKEN_KEY = 'app.auth.token.v2'", "apiKey: process.env.OPENAI_API_KEY", "accessToken: string;", "'https://oauth2.googleapis.com/token'",
    '"integrity": "sha512-abcDEF0123456789abcDEF0123456789abcDEF0123456789=="', "AKIA" + "IOSFODNN7EXAMPLE", "password: 'Test@12345678901234'", "secretKeyRef: { name: app-secrets, key: " + "jwt-secret-v2-prod }",
    "curl -u user:pass https://api.example.com", "tokenType: 'Bearer', expiresIn: 3600", f"NEXT_PUBLIC_SUPABASE_ANON_KEY={jwt('anon')}", "| 3|yes |", "session_token_expires_at TIMESTAMP DEFAULT now()"])
def test_what_stands_in_for_a_value_or_belongs_to_this_machine_is_none(line):
    assert secret_text.kind(line) == ""


@pytest.mark.parametrize("name", [n for n in SURE if n != "private key"])
def test_a_log_knows_every_shape_a_commit_knows(name):
    line = SURE[name]
    long = max(__import__("re").findall(r"[A-Za-z0-9_-]{14,}", line), key=len)
    assert long not in scrub.scrub(line) and scrub.REDACTED in scrub.scrub(line)


@pytest.mark.parametrize("line", [f"DB_PASS={r(11)} npm test", f"SSHPASS={r(11)} sshpass -e ssh h uptime", f"tool --pass {r(11)}", f"export APP-PASS={r(11)}"])
def test_a_name_that_ends_in_pass_is_a_password(line):
    value = next(w for w in line.replace("=", " ").split() if w.startswith("a1"))
    assert value not in scrub.scrub(line)


@pytest.mark.parametrize("line", ["BYPASS=cache-first npm test", "the tests pass everywhere now", "pass: everything is fine", "token_store and tokenizer stay", "a compass=northwards"])
def test_ordinary_words_stay_as_they_are(line):
    assert scrub.scrub(line) == line


@pytest.mark.parametrize("flood", ["password=", "a", "token:'", "x://", "eyJ", "secret_", "://a:b", "_-", "apikey: '", "1|a"])
def test_a_minified_line_takes_no_longer_than_its_length(flood):
    def cost(text):
        began = time.perf_counter()
        secret_text.kind(text)
        return time.perf_counter() - began
    assert cost(flood * (200_000 // len(flood))) < cost("const a = 'key secret token'; " * 7000) * 20 + 1
