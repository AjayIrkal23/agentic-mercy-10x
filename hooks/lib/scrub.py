"""scrub.py: `scrub(text)` replaces what looks like a credential with [REDACTED], for text that goes into a log or a state file.

What a key looks like and what it is called stands in `secret_text.py`. A log is cleaned more freely than a commit is stopped: shorter keys, every JWT, every
address with a password. The name of a value stays readable (`DB_PASSWORD=[REDACTED]`), ordinary words such as `token_store` or `tokenizer` stay as they are.
Every repetition has a limit, so the time grows with the text and no faster: an unlimited one once kept a processor busy for minutes.
"""
from __future__ import annotations

import re

from .secret_text import GOOGLE_KEY, KEY_WORDS, PASS_NAME, SHAPES

REDACTED = "[REDACTED]"
# The whole name counts, with everything glued in front of the key word (AWS_SECRET_ACCESS_KEY). A match can only start at the
# head of a name, so there is one try per name; the `\b` at the end keeps test_token_refresh and AUTH_TOKEN_TTL.
_NAME = rf"(?<![A-Za-z0-9_-])([A-Za-z0-9_-]*(?:{KEY_WORDS}|{PASS_NAME}|authorization))\b"
_KV_RE = re.compile(r"(?i)" + _NAME + r"([\"'\s:=\\]{1,8})((?:bearer|basic|token|bot)\s+)?([A-Za-z0-9_\-/.+=]{8,256})")
_KV_QUOTED_RE = re.compile(r"(?i)" + _NAME + r"([\"']?\s*[:=]\s*[\"'])([^\"'\n]{8,256})([\"'])")
_TOKENS = [shape for _, shape in SHAPES] + [GOOGLE_KEY, re.compile(
    r"(?<![\w-])(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|hf_[A-Za-z0-9]{20,}|eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]*)(?![\w-])")]
_URL_CREDS_RE = re.compile(r"(?<=://)[^/\s:@]{0,128}:[^@\s/]{1,256}(?=@)")
_PK = "PRIVATE " + "KEY-----"  # in two parts, so that no scanner takes this file for a key
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z ]{0,40}" + _PK + r"[\s\S]{0,4000}?(?:-----END [A-Z ]{0,40}" + _PK + r"|$)")


def scrub(text: str) -> str:
    text = _PRIVATE_KEY_RE.sub(REDACTED, text or "")  # first, or the rules below would cut its body into pieces
    text = _URL_CREDS_RE.sub(REDACTED, text)
    text = _KV_QUOTED_RE.sub(lambda m: m[1] + m[2] + REDACTED + m[4], text)
    text = _KV_RE.sub(lambda m: m[1] + m[2] + (m[3] or "") + REDACTED, text)
    for shape in _TOKENS:
        text = shape.sub(REDACTED, text)
    return text


__all__ = ["scrub", "REDACTED"]
