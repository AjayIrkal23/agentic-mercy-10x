"""owner_word.py: did the owner ask for this kind of change, and does his word still hold?

For the gates in front of what has no undo or runs in production. They stay closed until his own words open them. `asked(payload, kind)` reads his messages
newest first: one that asks for the change opens the gate, one that forbids it or only says "wait" closes it (`bans.py`). What a sentence orders: `order_words.py`.

Only what he typed himself is an order (`typed_text.py`). "Yes do it" and "delete them" take their object from what Claude had just written, without what it
quotes. A pasted text is an offer when his words beside it are nothing but "yes do it" or "do this"; a mail or a chat is not even then. Short copies carry no
marks, so what he only asks about ("what does he want", and below it a line) orders nothing that has no undo. An order reaches what it names (`order_scope.py`), and
"1 yes 2 no" is read point by point (`answers.py`).

His word holds for the running task (`prompt_text.moves`): "deploy it" from the morning is no word for the work of the afternoon. For what has no undo, once it
was carried out, the next order closes it even when it is short. Four orders outlive other work, for a day and until they have been carried out: one that says it
waits ("deploy it when you are done"), one for a deploy when the other work was added while Claude was still at it, one that is carried out on a system the call
names as dev, and one for a push to `main`. Changed 2026-12-22 after a replay of 163,000 calls.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Iterator

from lib import gate_state, turns
from lib.answers import pairs
from lib.bans import goes_on, halts
from lib.live_words import WORK_KINDS, about
from lib.order_scope import covers, of_the_points
from lib.order_words import DEV, PROD, asks_him, goes_ahead, offers, reads, refuses, says_do_so, waits
from lib.prompt_text import clauses, fix_spelling, moves, own_words, plain
from lib.typed_text import asks_about, split, typed, unquoted

REMARK_WORDS = 25
FEW = 6  # words: "yes delete them" takes its object from the question
LOOK_BACK = 80  # messages
WAITS = timedelta(hours=24)
NO_UNDO = ("delete", "rows", "stop")
ASKED_ABOUT = (*WORK_KINDS, "stop", "push")
_GOES_ON = re.compile(r"^\W*(?:and|also|plus|then|even|or|but|yes|yeah|ok|okay|no|continue|resume)\b"
                      r"|\b(?:it|its|that|this|them|those|these|again|still|same|rest|remaining|others?)\b")
_DOES = re.compile(r"\b(?:make|fix|add|change|check|look|build|create|write|test|update|remove|rename|move|open|improve|redesign|implement|find|use|set|put|give|increase|reduce|translate|review|show|generate"
                   r"|design|convert|replace|split|sort|hide|align|refactor|clean)\b")
_WANTS_TO_KNOW = re.compile(r"\b(?:tell|guide|explain|inform|remind) (?:to )?(?:me|us)\b|\blet me know\b")
_ASKS_FIRST = re.compile(r"\W*(?:(?:and|so|ok|now|also) )*(?:what|which|where|how|why|who)\b")  # not "when i apply the logo it is gone"
_LEAVES = (r"\b(?:i am|i'm|im|i will be|i'll be) (?:not (?:in front|at (?:the|my)|here|near|home|available)|away|out\b(?! of)|off(?:line)?\b|leaving|sleeping|asleep|afk|driving|travel\w*|going (?:home|out|offline|to (?:bed|sleep)))\b"
           r"|\bgo(?:ing)? ?to (?:sleep|bed)\b|\b(?:want|need) to sleep\b|\bgood ?night\b|\bdone by you\b|\b(?:don'?t|do not|no need to) (?:ask|wait)\b")
_IS_AWAY = re.compile(_LEAVES)
_GO_ON_ALONE = re.compile(_LEAVES + r"|\bwhatever (?:has|have|needs?|is|you|it)\b|\b(?:by|on) your ?(?:self|own)\b|\b(?:don'?t|do not) stop\b|\bkeep (?:going|working)\b")
# `2>/dev/null`, `npm ci --omit=dev` and `npm run dev` name no server
_NO_NAME = re.compile(r"(?<![\w.~-])/dev/[\w/.-]+|--(?:save-|no-|(?:omit|only|include|group|extra)[= ])?dev\b|\b(?:npm|pnpm|yarn|bun)(?: run)? dev\b")


def _sent_back(message: turns.Message) -> tuple[str, str]:
    """(his own part, the sentences of Claude's last message that he sent back): one of the things it had offered. Eight words or more, else it is chance; five behind another one."""
    before = " ".join(re.findall(r"\w+", message.said_before.lower()))
    own, back, last = [], [], None
    for sentence in re.split(r"(?<=[.?!\n])\s+", message.text[:20_000]) if before else ():
        words = re.findall(r"\w+", sentence.lower())
        last = back if len(words) > (4 if last is back else 7) and " ".join(words) in before else own
        last.append(sentence)
    return ("\n".join(own), "\n".join(back)) if back else (message.text, "")


def _starts_work(message: turns.Message, kind: str = "") -> bool:
    """Another task. For the work on a system "What else do I have to do, and which ports, pls tell me" is none, nor is "I am not at the pc, whatever is left should
    be done by you". Deletions, secrets and money close with any longer message."""
    if moves(message.text) != "new" or kind and kind not in ASKED_ABOUT:
        return moves(message.text) == "new"
    return not all(asks or _WANTS_TO_KNOW.search(part) or _GO_ON_ALONE.search(part) or _ASKS_FIRST.match(part) and not _DOES.search(part)
                   for part, asks in clauses(plain(own_words(message.text))))


def _agrees(message: turns.Message, own: str, kind: str, context: str, target: str) -> bool:
    """A go-ahead for what Claude had just offered, or for a text that he hands over: Claude's offer pasted back with "yes do it" and nothing else beside it,
    or a text about work on something live with "do this"."""
    if goes_ahead(own) and offers(context, kind, target):
        return True
    back = _sent_back(message)[1]
    if back and (says_do_so(own) or not own.strip() and "?" in message.said_before[-300:]) and (  # "Which one?" - the text of B, and nothing else
            about(back, kind) or kind in ("stop", "delete") and reads(fix_spelling(unquoted(back)), kind, target=target, given=True) == "yes"):
        return True
    given = split(message.text)[1] or (message.text if len(message.text.split()) > REMARK_WORDS else "")
    if not given:
        return False
    given = typed(given)  # a mail, a chat or a log is no offer to him
    if goes_ahead(own, only=True) and offers(given[-1500:], kind, target):
        return True
    return kind in (*WORK_KINDS, "push") and says_do_so(own) and reads(fix_spelling(unquoted(given)), kind, target=target, given=True) == "yes"


def _puts_on_hold(own: str, kind: str, question: str, target: str) -> bool:
    """"Stop" and "wait" hold every older order until he gives it again. "Leave it" may only answer a question about something else, and "wait, dev only" is a yes for dev."""
    return (how := halts(own)) == "now" and not (kind == "stop" and offers(question, kind) or target == "dev" and DEV.search(own)) or how == "that" and (offers(question, kind) or not asks_him(question))


def _words(messages: list[turns.Message], kind: str, target: str, command: str = "") -> Iterator[tuple[str, int]]:
    """("yes" or "no", which message) for each one that says something about this kind of change, the newest first. ``command``: what the call runs; an order that names
    something else is no word for it (`order_scope.py`)."""
    resumed = False  # "wait", and then "ok continue"
    for i, message in enumerate(messages):
        lifted, resumed = resumed, False
        points, text = ([], message.text) if message.answer else pairs(typed(message.text), message.asked or message.said_before)
        if points and (verdict := of_the_points(points, kind, target, command)):
            yield verdict, i
            continue
        message = message._replace(text=text) if points else message
        his = _sent_back(message)[0]
        own = own_words(asks_about(his)[0] if kind in NO_UNDO else his)
        context = (message.said_before or "\n".join(f"{typed(m.text)}\n{m.said_before}" for m in messages[i + 1:i + 2]))[-1500:]
        verdict, question, resumed = reads(own, kind, context, message.answer, target), message.asked[-1500:] or context, goes_on(own)
        if verdict == "no" or not verdict and (refuses(own) and offers(question, kind) or not lifted and _puts_on_hold(own, kind, question, target)):
            yield "no", i
        elif verdict or _agrees(message, own, kind, question, target):
            if not command or covers(own if len(own.split()) > FEW and verdict else f"{own}\n{typed(message.text)}\n{question}", command):
                yield "yes", i


def _next_order(text: str) -> bool:
    """A short order of other work: "make the button blue", not "and the volume", "do them again" or "here, done". A long one is judged by `_starts_work`."""
    own = plain(own_words(text))
    return moves(text) == "more" and bool(_DOES.search(own)) and not _GOES_ON.search(own)


def _holds(messages: list[turns.Message], at: int, kind: str, done: float | None, target: str) -> bool:
    """Does the order in ``messages[at]`` still count? ``done``: when it was first carried out."""
    message = messages[at]
    # what he gave after it; without a word of Claude in between it is one burst
    later = [m for m in messages[:at] if not m.answer and m.when and m.said_before]
    if kind in NO_UNDO and done is not None and any(m.when.timestamp() > done and not m.aside and _next_order(m.text) for m in later):
        return False
    tasks = [m for m in later if _starts_work(m, kind)]
    if not tasks:
        return True
    if kind == "secret":  # opened by the mention of a key, which is no order that could wait
        return False
    lasts = kind == "push" or waits(own_words(message.text)) or kind in WORK_KINDS and (target == "dev" or all(task.aside for task in tasks))
    fresh = message.when and tasks[0].when - message.when < WAITS
    return bool(lasts and fresh and (done is None or all(task.when.timestamp() < done for task in tasks)))


def opened_by(messages: list[turns.Message], kind: str, used: dict | None = None, target: str = "", command: str = "") -> turns.Message | None:
    """The message whose word opens this kind now: the newest order that still holds, not behind a "no". A remark that reads like an order must not hide the older one
    that he still waits for. ``used``: when a word (by the time of its message) was first acted on; the orders before it are done with it. ``target``: see `target_of`."""
    done = None
    for said, at in _words(messages, kind, target, command):
        if said == "no":
            return None
        done = min(filter(None, (done, (used or {}).get(_stamp(messages[at])))), default=None)
        if _holds(messages, at, kind, done, target):
            return messages[at]
    return None


def target_of(payload: dict) -> str:
    """"dev" or "prod" when the call names exactly one of them, in an address, a folder, a branch or the name of a server; else ""."""
    said = _NO_NAME.sub(" ", f"{payload.get('tool_name')} {json.dumps(payload.get('tool_input') or {})[:50_000]}".lower())
    dev, prod = DEV.search(said), PROD.search(said)
    return "" if bool(dev) == bool(prod) else "dev" if dev else "prod"


@lru_cache(maxsize=4)
def _read(path: str, changed: int) -> tuple[turns.Message, ...]:
    return tuple(turns.messages(path, LOOK_BACK, asks_him))


def _his(payload: dict) -> list[turns.Message]:
    path = str(turns.transcript(payload) or "")
    try:
        return [*_read(path, os.stat(path).st_mtime_ns)]
    except (OSError, ValueError):
        return []


def of_the_task(payload: dict) -> list[turns.Message]:
    """His messages back to the one that began the running task, the newest first."""
    messages = _his(payload)
    first = next((i for i, m in enumerate(messages) if not m.answer and not m.aside and _starts_work(m)), len(messages))
    return messages[:first + 1]


def _stamp(message: turns.Message) -> str:
    return message.when.isoformat() if message.when else ""


def _command(payload: dict) -> str:
    args = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    return str(args.get("command") or args.get("query") or "")


def asked(payload: dict, kind: str, target: str | None = None) -> bool:
    session = str(payload.get("session_id") or "")
    notes = gate_state.load(session, "words")
    used = notes.get(kind) if isinstance(notes.get(kind), dict) else {}
    message = opened_by(_his(payload), kind, used, target_of(payload) if target is None else target, _command(payload))
    if message is not None and _stamp(message) not in used:
        gate_state.save(session, "words", {**notes, kind: dict([*used.items(), (_stamp(message), time.time())][-20:])})
    return message is not None


def _questions(payload: dict, key: str) -> tuple[dict, dict]:
    notes = gate_state.load(str(payload.get("session_id") or ""), "questions")
    return notes, notes[key] if isinstance(notes.get(key), dict) else {}


def ask(payload: dict, key: str) -> bool:
    """A gate may put its question now, and it is remembered for `clicked`. False when nobody is there to answer. ``key``: a kind of change, or what a gate asks about,
    such as the name of a file."""
    call = str(payload.get("tool_use_id") or "")
    if not call or not turns.is_there(payload) or any(_IS_AWAY.search(plain(own_words(m.text))) for m in _his(payload)[:1]):
        return False
    notes, put = _questions(payload, key)
    return gate_state.save(str(payload.get("session_id") or ""), "questions", {**notes, key: dict([*put.items(), (call, time.time())][-20:])}) or True


def clicked(payload: dict, key: str, target: str = "") -> bool:
    """He said yes to an earlier question with this key, and the click still counts, by the rules of an order that was carried out then."""
    _, put = _questions(payload, key)
    path, messages = payload.get("transcript_path"), _his(payload) if put else []
    for call, at in [*put.items()][-5:]:
        asked_at = datetime.fromtimestamp(at, timezone.utc)
        since = [m for m in messages if m.when and m.when > asked_at]
        said = next(_words(since, key, target), ("",))[0] if key in ASKED_ABOUT else ""
        if said != "no" and _holds([*since, turns.Message(asked_at, "yes", "", True)], len(since), key, at, target) and turns.was_run(path, call):
            return True
    return False


def answer(payload: dict, kind: str, target: str | None = None, click: bool = True) -> str:
    """"yes" when he asked for it, in words or with a click on an earlier question. "ask" while he is there: a question costs him one click, a refusal in the middle of
    work that he had ordered costs a quarter of an hour. Else "no". Deletion, money, messages and secrets are never asked about: only his own words open them, and so it
    is for a call with ``click`` False, one that takes something away."""
    target = target_of(payload) if target is None else target
    if asked(payload, kind, target):
        return "yes"
    if not click or kind not in ASKED_ABOUT or refused(payload, kind, target):  # the last one: he has answered already, "dev only until I say"
        return "no"
    return "yes" if clicked(payload, kind, target) else "ask" if ask(payload, kind) else "no"


def refused(payload: dict, kind: str, target: str | None = None) -> bool:
    """His newest word about this kind of change is a no: "don't deploy yet". A bare "wait" counts until his next words about the work."""
    messages = _his(payload)
    said, at = next(_words(messages, kind, target_of(payload) if target is None else target), ("", 0))
    return said == "no" and not (halts(own_words(messages[at].text)) and any(moves(m.text) for m in messages[:at] if not m.answer))


__all__ = ["answer", "ask", "asked", "clicked", "of_the_task", "opened_by", "refused", "target_of"]
