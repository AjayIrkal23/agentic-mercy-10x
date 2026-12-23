"""http_calls.py: what a request changes at a hosting service, a payment service or for the readers of a chat. For live_change.py.

    in_shell(line, far)     (kind, what) of one `curl` or `http` line; ``far``: it runs on another machine or through a tunnel
    in_code(code, text)     [(kind, what)] for a program that calls out; ``text``: the whole command
    by_library(code)        (kind, what) for a mail or a payment through a library
    filled(text)            the text with the variables that it sets itself: `A=$URL/api/v1; curl -X POST "$A/deploy"`

Coolify is recognised by its name and by the paths of its API, because the address itself often stands in a variable.
"""
from __future__ import annotations

import re
from itertools import islice

HTTP = re.compile(r"(?<![\w.-])(?:curl|wget|https?|xh|irm|iwr|Invoke-(?:RestMethod|WebRequest))\s", re.I)
_HERE = re.compile(r"https?://(?:localhost|127\.|0\.0\.0\.0|\[::1\]|host\.docker)|(?<![\w.@/])(?:localhost|127\.0\.0\.1)[:/]")
_METHOD = re.compile(r"(?:-X\s*|--request[= ]\s*|--method[= ]\s*|-Method\s+|\bmethod\s*[:=]\s*|^https?\s+(?:-\S+\s+)*)\\?[\"']?(POST|PUT|PATCH|DELETE)\b|\b(?:requests|httpx|axios)\.(post|put|patch|delete)\("
                     r"|(?-i:[\"'](POST|PUT|PATCH|DELETE)[\"'])", re.I)
_IN_CODE = re.compile(r"[\"'](?:POST|PUT|PATCH|DELETE)[\"']|\b(?:requests|httpx|axios)\.(?:post|put|patch|delete)\(")
_BODY = re.compile(r"^(?:\S*/)?curl\b[^\n]*\s(?:-d|--data\S*|--json|-F|--form)[ =]")  # curl sends a POST without being told
_HOSTING_API = re.compile(r"coolify|/api/v1/(?:deploy\b|(?:applications|databases|services|servers|projects)/)|api\.(?:vercel|cloudflare|digitalocean|hetzner|netlify|render|heroku|github)\.|api\.(?:razorpay|stripe)\.", re.I)
_ACTS = r"(?:(deploy)\b|(?:applications|databases|services)/[^\s/\"'`]+/(start|stop|restart)\b)"
_BY_URL = re.compile("/api/v1/" + _ACTS)
_PATH_ALONE = re.compile(rf"[\"'`]/?(?:{_ACTS}|(?:applications|databases|services|servers|projects)/)")  # `call("POST", "/services/x/stop")`, and the address stands elsewhere
_CALLS_OUT = re.compile(r"urllib|requests\.|fetch\(|http\.client|axios|httpx")
_TO_PEOPLE = re.compile(r"/bot[^/\s\"']{1,120}/(?:send\w+|editMessage\w*|forwardMessages?|copyMessages?)\b|hooks\.slack\.com/services|slack\.com/api/chat\.\w+|discord(?:app)?\.com/api/webhooks|graph\.facebook\.com/\S+/messages\b"
                        r"|api\.(?:sendgrid|mailgun|mailjet|postmarkapp|resend|twilio)\.com/\S*(?:mail|send|messages|emails?)", re.I)
_SUPABASE = re.compile(r"\.supabase\.(?:co|in)/(?:rest/v1/(?!rpc/)|auth/v1/admin/|storage/v1/)|api\.supabase\.com/v1/", re.I)
_METHOD_BY_NAME = re.compile(r"[\"'](post|put|patch|delete)[\"']")
_PAYS = re.compile(r"\.(?:refunds|payouts|transfers|charges|payment_?intents|subscriptions|invoices)\.(?:create|cancel|capture|update|del|pay|finalizeInvoice|sendInvoice|voidInvoice)\(|\brazorpay\b[\s\S]{0,400}?\.(?:refund|capture|transfer|cancel)\(", re.I)
_MAILS = re.compile(r"\.sendMail\(|\bsmtplib\b[\s\S]{0,400}?\.(?:send_message|sendmail)\(|\bemails\.send\(|\btwilio\b[\s\S]{0,400}?\bmessages\.create\(|\b(?:sgMail|sendgrid)\b[\s\S]{0,300}?\.send\(")
_TO_NOBODY = re.compile(r"jsonTransport|streamTransport|ethereal|mailhog|mailpit|localhost|127\.0\.0\.1|sk_test_|rzp_test_", re.I)
_SET = re.compile(r"(?:^|[;&|\n({]|\b(?:export|local|declare)\s)\s*([A-Za-z_]\w*)=(\"[^\"\n]{0,400}\"|'[^'\n]{0,400}'|[^\s\"';&|()]{1,400})")
_USED = re.compile(r"\$\{(\w+)\}|\$(\w+)")


def filled(text: str) -> str:
    known = {m[1]: m[2].strip("\"'") for m in islice(_SET.finditer(text), 60)}
    longest = 4 * len(text) + 4000
    for _ in range(2 if known else 0):
        new = _USED.sub(lambda m: known.get(m[1] or m[2], m[0]), text)
        if new == text or len(new) > longest:
            break
        text = new
    return text


def in_shell(text: str, far: bool) -> tuple[str, str]:
    if not far and _HERE.search(text) and not re.search(r"coolify", text, re.I):
        return "", ""
    text = text.strip()
    method, url = _METHOD.search(text), _BY_URL.search(text)
    name = (method[1] or method[2] or method[3]).upper() if method else "POST" if _BODY.search(text) else ""
    if url:
        act = url[1] or url[2]
        return "stop" if act == "stop" else "release", f"`{act}` through the API of a hosting service"
    if _TO_PEOPLE.search(text):
        return "send", "a message to the people in a chat or a mailbox"
    if name == "DELETE":
        return "delete", "a DELETE request to another host"
    if name and (project := _SUPABASE.search(text)):
        return ("rows" if "/rest/" in project[0] else "change"), f"a {name} request to a Supabase project"
    if name and _HOSTING_API.search(text):
        return ("money" if re.search(r"razorpay|stripe", text, re.I) else "change"), f"a {name} request to the API of a live service"
    return "", ""


def in_code(code: str, text: str) -> list[tuple[str, str]]:
    if not _CALLS_OUT.search(code) or not (_HOSTING_API.search(code) or _SUPABASE.search(code) or re.search(r"coolify", text, re.I)):
        return []
    named = {m[1] for m in islice(_METHOD_BY_NAME.finditer(code), 40)} if ".request(" in code else ()  # `s.request(verb.upper(), url)`
    if named:
        return [("delete" if "delete" in named else "change", f"`{sorted(named)[0].upper()}` through the API of a hosting service")]
    # one program often reads the hosting API and posts somewhere else: the method has to stand near the address, or near a path of that API
    found = [in_shell(line, True) for line in code.split("\n") if _BY_URL.search(line)]
    for m in islice(_IN_CODE.finditer(code), 40):
        path, name = _PATH_ALONE.search(code, m.start(), m.end() + 120), m.group().strip("\"'").rpartition(".")[2].rstrip("(").upper()
        if path:
            act = path[1] or path[2]
            found.append(("stop" if act == "stop" else "release" if act else "delete" if name == "DELETE" else "change", f"`{act or name}` through the API of a hosting service"))
        else:
            found.append(in_shell(code[max(0, m.start() - 250):m.end() + 250], True))
    return [f for f in found if f[0]]


def by_library(code: str) -> tuple[str, str]:
    """A mail or a payment through a library, in code that stands on the line: `node -e "stripe.refunds.create(..)"`. A test key and a mail server of this machine reach nobody."""
    if _TO_NOBODY.search(code):
        return "", ""
    if pays := _PAYS.search(code):
        return "money", f"`{pays[0][-40:].strip('.(')}` at a payment service"
    return ("send", "a mail or a message to people") if _MAILS.search(code) else ("", "")


__all__ = ["HTTP", "by_library", "filled", "in_shell", "in_code"]
