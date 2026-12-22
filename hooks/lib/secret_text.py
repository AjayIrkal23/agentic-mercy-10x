"""secret_text.py: what a live credential looks like. The one list of shapes: for the gates here, for the logs in `scrub.py`.

`kind(line)` names what a line holds, or "". A `SURE` kind has a shape nothing else has: a provider's key, a private key, an address of another machine with
its password. `GUESS` is a value that looks random beside a name such as `DB_PASSWORD`, `jwtSecret` or `accessToken`. What stands in for a value (`${DB_PASSWORD}`,
`<password>`, AKIA...EXAMPLE) is none, nor is the password of a database on this machine. Callers report the file, the line and the kind, never the value.

`SECRETS_FILE` matches the name of a file that holds secrets.
"""
from __future__ import annotations

import base64
import re

SECRETS_FILE = re.compile(r"(?i)^(?:\.env(?:\.(?!example$|sample$|template$|dist$|test$)[\w-]+)*|\.credentials\.json|\.pgpass|\.netrc|\.git-credentials"
                          r"|id_(?:rsa|ed25519|ecdsa)|.+\.(?:pem|key|p12|jks|keystore))$")
SHAPES = tuple((name, re.compile(rx)) for name, rx in (
    ("AWS access key", r"(?<![A-Z0-9])A(?:KIA|SIA)[0-9A-Z]{16}(?![A-Z0-9])"),
    ("private key", r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED |PGP )?PRIVATE[ ]KEY"),
    ("GitHub token", r"(?<![\w-])(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{20,})"),
    ("GitLab token", r"(?<![\w-])glpat-[A-Za-z0-9_-]{20,}"),
    ("Anthropic API key", r"(?<![\w-])sk-ant-[A-Za-z0-9_-]{20,}"),
    ("OpenAI-style key", r"(?<![\w-])sk-(?:(?:proj|svcacct|admin)-[A-Za-z0-9_-]{20,}|[A-Za-z0-9]{20,})"),
    ("Stripe live key", r"(?<![\w-])(?:[sr]k_live_[A-Za-z0-9]{16,}|whsec_[A-Za-z0-9+/=]{24,})"),
    ("Razorpay live key", r"(?<![\w-])rzp_live_[A-Za-z0-9]{14,}"),
    ("Slack token", r"(?<![\w-])xox[abprs]-[A-Za-z0-9-]{10,}|hooks\.slack\.com/services/T\w{6,}/B\w{6,}/\w{20,}"),
    ("Google client secret", r"(?<![\w-])GOCSPX-[A-Za-z0-9_-]{20,}"),
    ("Telegram bot token", r"(?<![\w-])\d{8,10}:AA[A-Za-z0-9_-]{32,34}(?![\w-])"),
    ("SendGrid key", r"(?<![\w-])SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{30,}"),
    ("package registry token", r"(?<![A-Za-z0-9])(?:npm_[A-Za-z0-9]{36}|pypi-AgE[A-Za-z0-9_-]{40,})"),
    ("Hugging Face token", r"(?<![\w-])hf_[A-Za-z0-9]{30,}"),
    ("hosting token", r"(?<![\w|-])(?:do[opr]_v1_[0-9a-f]{64}|sbp_[0-9a-f]{40}|sb_secret_[A-Za-z0-9_-]{20,}|\d{1,6}\|[A-Za-z0-9]{40,64}(?![\w|]))"),
    ("Twilio key", r"(?<![\w-])SK[0-9a-f]{32}(?![\w-])"),
))
ADDRESS, SERVICE_ROLE, AWS_SECRET, GUESS = "address with a password", "Supabase service key", "AWS secret key", "credential assignment"
SURE = frozenset([*(name for name, _ in SHAPES), ADDRESS, SERVICE_ROLE, AWS_SECRET])

KEY_WORDS = r"api[_-]?key|access[_-]?key|private[_-]?key|auth[_-]?key|service[_-]?role(?:[_-]?key)?|secret(?:[_-]?key)?|passw(?:or)?d|passphrase|pwd|credentials?|auth(?:[_-]?token)?|token"
PASS_NAME = r"(?<=[_-])pass|sshpass"  # DB_PASS, SSHPASS, --pass; not BYPASS, and not the word in a sentence
_NAME = rf"(?:{KEY_WORDS}|(?<![a-z])pass|sshpass)"
_IS = r"[\"']?\]?\s*(?::\s*[Ss]tring\s*)?[:=]\s*"
_QUOTED = re.compile(rf"(?i){_NAME}{_IS}[\"'`]([^\"'`\s]{{16,256}})[\"'`]")
_BARE = re.compile(rf"(?i)^[+\s]*(?:export\s+|-\s+|ENV\s+|set\s+)?[\"']?[\w./:-]*?{_NAME}[\"']?\s*[:=]\s*([A-Za-z0-9+/_=.~-]{{16,256}})\s*(?:#.*)?$")  # yaml, .env, shell
_AWS_SECRET = re.compile(r"(?i)aws_?secret_?(?:access_?)?key[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9/+]{40})(?![A-Za-z0-9/+=])")
_ADDRESS = re.compile(r"\b[A-Za-z][A-Za-z0-9+.-]{2,20}://([^\s/:@\"'`<>]{0,64}):([^\s/@\"'`<>]{3,128})@([^\s/:?#\"'`<>,)\\]{1,200})")
_JWT = re.compile(r"(?<![\w-])eyJ[A-Za-z0-9_-]{8,}\.(eyJ[A-Za-z0-9_-]{8,2000})\.[A-Za-z0-9_-]{16,}")
GOOGLE_KEY = re.compile(r"(?<![\w-])AIza[0-9A-Za-z_-]{35}(?![\w-])")  # a web app carries its own in public, so only a guess

_STAND_IN = re.compile(r"(?i)replace[_-]?me|change[_-]?(?:me|this)|your[_-]|example|sample|placeholder|dummy|fake|redacted|xxxx|<[^>]+>|[$%{][{(\w]|\.\.\.|\bTODO\b|\bTBD\b")
_INVENTED = re.compile(r"(?i)pass|secret|test|demo|mock|1234|abcd|qwerty|^[a-z]+(?:[._/:@-][a-z0-9]{1,14})+$")  # a word, a path, a translation key
_WEAK = frozenset("password pass pwd secret user username postgres root admin test token guest minioadmin".split())
_HERE = re.compile(r"(?i)^(?:localhost|127\.|0\.0\.0\.0|\[|host\.docker\.internal|[^.]+$|.*\.(?:local|test|invalid|localhost)$)")
# a cheap look first: most lines of a large commit hold none of these
_HINT = re.compile(r"(?i)key|secret|pass|pwd|token|cred|auth|://|akia|asia|aiza|-----begin|gh[pousr]_|github_pat|glpat-|sk-|k_live_|whsec_|xox|gocspx|:aa|sg\.|npm_|pypi-|hf_|_v1_|sbp_|sb_|\d\||sk[0-9a-f]{32}|eyj")


def _random_looking(value: str) -> bool:
    return any(map(str.isdigit, value)) and sum(map(str.isalpha, value)) >= 4 and not _INVENTED.search(value) and not value.startswith("$2")  # a bcrypt hash


def _service_role(line: str) -> bool:
    for m in _JWT.finditer(line):
        try:
            if b'"service_role"' in base64.urlsafe_b64decode(m[1] + "=" * (-len(m[1]) % 4)):
                return True
        except ValueError:
            continue
    return False


def _with_password(line: str) -> bool:
    return any(not (_STAND_IN.search(m[0]) or m[2].lower() in _WEAK or _HERE.match(m[3])) for m in _ADDRESS.finditer(line))


def kind(line: str) -> str:
    if not _HINT.search(line):
        return ""
    for name, shape in SHAPES:
        if any(not _STAND_IN.search(m[0]) for m in shape.finditer(line)):
            return name
    if any(not _STAND_IN.search(m[1]) for m in _AWS_SECRET.finditer(line)):
        return AWS_SECRET
    if "://" in line and _with_password(line):
        return ADDRESS
    if "eyJ" in line and _service_role(line):
        return SERVICE_ROLE
    if _STAND_IN.search(line):
        return ""
    guesses = [m[1] for m in _QUOTED.finditer(line)] + [m[1] for m in [_BARE.match(line)] if m]
    return GUESS if any(map(_random_looking, guesses)) or GOOGLE_KEY.search(line) else ""


__all__ = ["kind", "SURE", "GUESS", "SHAPES", "KEY_WORDS", "PASS_NAME", "SECRETS_FILE"]
