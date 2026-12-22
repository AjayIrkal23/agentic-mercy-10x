"""agent_hint.py: one line that names one agent, when the prompt is clearly that kind of work.

Off by default (`prompt_hook.config.json`, "agent_hint"). It exists to be compared with agent descriptions alone; if it
does not win that comparison, delete this file, its test and `_hint` in `prompt_hook.py`.

Built for precision: a wrong name costs more than silence. Questions, status, go-aheads, small edits and pastes get
nothing, and neither does a prompt that fits two kinds or a long one with several requests. A short follow-up gets the
agent of the running task.
"""
from __future__ import annotations

import re

_UI = (r"(?:ui|ux|uiux|pages?|sections?|layouts?|screens?|cards?|dashboard|navbar|header|footer|sidebar|dialogs?|drawer|hero|homepage|website|design"
       r"|charts?|gallery|interface|views?)")
_BAD = r"(?:bad|worst|ugly|basic|simple|messy|boring|cheap|cluttered|weird|shit|terrible|unprofessional)"
_WOW = r"(?:mind ?blow\w*|attractive|premium|award winning|intuitive)"
_BROKEN = (r"(?:not|n't) (?:\w+ ){0,2}(?:work|working|coming|showing|load|loading|updating|update|sav(?:e|ing)|happening|happnign|opening|open|uploading|upload"
           r"|sending|send|syncing|sync|receiving|playing|connecting|connect|merged?|letting|reflecting|responding)")
_SERVER = r"(?:coolify|contabo|vps|ec2|aws|servers?|containers?|docker|nginx|dns|cloudflare)"

# agent, what the work is, the most words such a prompt has before it is several requests, the pattern
_KINDS = {k: (agent, what, longest, re.compile(rx)) for k, (agent, what, longest, rx) in {
    "design": ("frontend-uiux-designer", "a screen that has to look better", 130,"|".join((
        rf"\b{_UI}\b[^.?\n]{{0,60}}\b(?:looks?|looking|is|are|feels?)\b (?:\w+ ){{0,3}}?{_BAD}\b",
        rf"\blook(?:s|ing)? (?:\w+ ){{0,3}}?{_BAD}\b",
        r"(?:\bnot|n't) (?:\w+ ){0,2}?look(?:ing|s)? (?:\w+ ){0,2}?(?:good|proper|properly|nice|professional|attractive)\b",
        rf"\bdon't like (?:\w+ ){{0,4}}?{_UI}\b", rf"\b{_UI}\b(?: \w+){{0,5}}? i don't like\b", r"\beww+\b",
        rf"\b(?:redesign|revamp|restyle)\w*\b(?: \S+){{0,8}}? {_UI}\b",
        rf"\b{_UI}\b[^\n]{{0,120}}\b{_WOW}\b", rf"\b(?:{_WOW}|unique)\b[^\n]{{0,80}}\b{_UI}\b"))),
    "debug": ("debug-detective", "a fault with an unknown cause", 80, "|".join((
        rf"\b{_BROKEN}\b",
        r"\bwhy (?:is|are|did|does|do|was)\b[^.\n]{0,80}\b(?:slow|blank|wrong|different|differ\w*|fail\w*|stuck|missing|lagg\w*|error|empty|crash\w*)\b",
        r"\bsomething(?:'s| is|s)? (?:\w+ )?wrong\b", r"\b(?:serious|weird|strange) (?:\w+ )?(?:issue|bug|error|problem)\b",
        r"\b(?:still|again) (?:the )?same\b|\bsame (?:issue|error|problem) (?:still|again|last)\b|\bsame still\b",
        r"\b(?:laggy|lagging|getting stuck|slowed down|keeps? (?:crashing|failing|stopping))\b"))),
    "audit": ("audit-specialist", "an audit", 80, "|".join((
        r"\b(?:perform|do|run|start|need|give me)\b(?: \S+){0,6}? audits?\b", r"\baudit (?:my|the|this|whole|full|entire|all|each|every|end)\b",
        r"\b(?:check|recheck|verify) (?:\w+ ){0,3}?(?:everything|each and every(?: \w+)?|every single(?: \w+)?|(?:the |my )?(?:whole|entire|full)(?: \w+)?)\b"
        r"[^\n]{0,60}\b(?:missing|gaps?|bugs?|issues?|mismatch\w*|again)\b"))),
    "release": ("release-engineer", "deploy or server work", 120, "|".join((
        rf"\b(?:setup|set up|configure|move|migrate|shift|transfer|optimi[sz]e|split|tune|scale|point)\b[^.\n]{{0,100}}\b{_SERVER}\b",
        rf"\b{_SERVER}\b[^.\n]{{0,100}}\b(?:setup|set up|configure|move|migrate|shift|optimi[sz]e|tune|scale)\b"))),
    "media": ("media-producer", "film or video production", 60, "|".join((
        r"\b(?:start|build|make|generate|create|finish|render|merge|redo|regenerate)\b (?:\S+ ){0,5}?(?:films?|reels?|narration|voice ?over|videos?)\b",
        r"\b(?:the|this|fire|ppe|ppc) (?:video|film|scene|clip)\b[^\n]{0,80}\b(?:frames?|narration|voice|scenes?|subtitles?|seconds?)\b"))),
    "research": ("researcher", "research over several sources", 80,
                 r"\b(?:deep|detailed|proper|web|online|full) (?:web )?research\b|\bresearch (?:on|in|about|online|the web|properly|for)\b"),
}.items()}

# an exact change that he spells out himself, a look he wants back, or a mix with new features: no specialist needed
_SMALL = re.compile(r"\b(?:bigger|smaller|bold|padding|margin|font ?size|spacing|rename|wording|capital|align(?:ed|ment)?|cursor|back as|as it was|like before|older one)\b")
_ALSO_BUILDS = re.compile(r"\b(?:implement|add|build|create|i want (?:an?|another|to|it)|remove|prompt for)\b")
_FILM = re.compile(r"\b(?:videos?|films?|scenes?|frames?|narration)\b")
_FILM_ONLY = re.compile(rf"\b(?:{_UI}|api|application|app|documentation|feature)\b")
# "still same in mobile", "do it for the login page as well": the running work goes on
_MORE_OF_IT = re.compile(r"\b(?:still|same|again|as well|also|even|not (?:fixed|working|good|proper|right)|isn't|doesn't|didn't)\b")
_OTHER_WORK = re.compile(r"\b(?:commit|push|git|deploy|migrat\w*|merge|delete|remove|stop|start|restart|wait|status|know|text|color|colour|size)\b")
MIN_WORDS, FOLLOW_UP_WORDS = 5, 12


def kind(own: str, asked_only: bool = False, images: int = 0) -> str:
    """The one kind this prompt clearly is, or "". `asked_only`: it holds only questions."""
    words = len(own.split())
    if words < (4 if images else MIN_WORDS):
        return ""
    hits = {k for k, (_, _, longest, rx) in _KINDS.items() if rx.search(own) and words <= longest}
    if "design" in hits or "audit" in hits:  # "looks so bad, why is it empty": the look is what he rejects
        hits.discard("debug")
    if len(hits) != 1:
        return ""
    found = hits.pop()
    if asked_only and found != "debug":
        return ""
    if found in ("design", "debug") and _SMALL.search(own) and words < 40 or found == "release" and words < 15:
        return ""
    if found in ("debug", "audit", "research") and _ALSO_BUILDS.search(own) or found == "media" and _FILM_ONLY.search(own):
        return ""
    if found == "debug" and _FILM.search(own):  # a fault in a film or in a player: the words do not tell which
        return ""
    return found


def line(own: str, task: dict, *, asked_only: bool = False, images: int = 0, follow_up: bool = False) -> str:
    """The hint for this prompt, "" for none. The kind stays in the task record for the follow-ups."""
    found = kind(own, asked_only, images)
    if found:
        task["kind"] = found
    elif follow_up and not asked_only and 3 <= len(own.split()) <= FOLLOW_UP_WORDS and _MORE_OF_IT.search(own) and not _OTHER_WORK.search(own):
        found = str(task.get("kind") or "")
    if found not in _KINDS:
        return ""
    agent, what, *_ = _KINDS[found]
    return f"This looks like {what}; {agent} is made for it."
