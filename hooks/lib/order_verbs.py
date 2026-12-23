"""order_verbs.py: with which verbs he orders which kind of change. For `order_words.py`, which decides whether one of them is an order there. A pattern with a gap
(`do .. deploy`) can swallow a "not": every new one meets the ban words in `../tests/test_bans.py`.
"""
from __future__ import annotations

from lib.live_words import ANOTHER_PC

_OBJECT = r"(?= (?:up|out|off|down|the|all|every\w*|any|those|these|them|it|old|my|our|this|that|its|cache|logs?|data|db|database|unused|disk|tables?|collections?)\b)"  # not "very clear", "neat and clean"
_NO_NOTE = r"(?! ?(?:notif\w*|messages?|alerts?)\b)"  # "push notifications"
_DO = r"(?:do(?:ing)?|(?:perform|run|start|finish|complete|continue)\w*)"  # not "download the release", "double check the deployment"
VERBS = {
    "delete": rf"delet(?:e|es|ed|ing)|remov(?:e|es|ed|ing)|eras(?:e|ed|ing)|purg(?:e|ed|ing)|truncat(?:e|ed|ing)|destroy(?:ed|ing)?|prun(?:e|ed|ing)|retir(?:e|ing)|get rid|clean ?up|wip(?:e|ed|ing)"
              rf"|(?:drop|dropping|clear|clearing|clean|cleaning|reset|resetting|flush|empty){_OBJECT}",
    "stop": r"stop(?:ping)?|shut\w*|kill(?:ed|ing)?|paus(?:e|ed|ing)|disabl(?:e|ed|ing)|(?:turn|switch)\w* (?:\w+ ){0,3}off|(?:take|bring|make|put)\w* (?:\w+ ){0,4}down|downtime|cancel(?:ing)?",
    # "commit and push" and "push to main" are words for git; "push it to prod" is a deploy. "Migrate to react 19" is work on the code
    "release": r"(?:re)?-?deploy(?!ments?\b)\w*|(?:undo|revert)\w* (?:\w+ ){0,3}(?:deploy\w*|release)|releas(?:e|ing)|publish\w*|launch|roll\w* ?(?:back|out)|cut ?over|go(?:ing)? live|(?:make|take|get|bring|put|push|set|keep)\w* (?:\w+ ){0,4}(?:live|online|public)"
               rf"|ship(?:ping)?|(?:push(?:ed|ing)?{_NO_NOTE}|merg(?:e|ing))(?= (?:[\w']+ ){{0,8}}(?:dev|development|staging|prod|production|live|servers?|coolify|vercel|netlify|cloudflare|vps|{ANOTHER_PC})\b)"
               r"|migrat(?:e|ing)(?=\W*$| (?:it|now|and|also|please|properly|fast|everything|all|the (?:db|database|data|schema)|(?:in|on|to) (?:prod|production|the (?:new )?server|coolify|supabase))\b)|provision\w*|host(?:ing)? (?:it|this|that|them|everything|the|my)"
               rf"|{_DO} (?:\w+ ){{0,4}}(?:migrations?|deploy(?:ment)?|release|rollout|cut ?over|upgrade)",
    "restart": r"re-?start(?:ed|ing)?|reboot(?:ed|ing)?|reload(?:ed|ing)?|(?:switch|bring)\w* (?:\w+ ){0,3}(?:back )?(?:on|up|again)|start\w* (?:\w+ ){0,3}(?:back )?(?:up|again)",
    "toggle": r"(?:turn|switch)\w* (?:\w+ ){0,4}(?:on|off)|enable|disable",
    # work on data by its own name; "fix the backfill script" is work on code
    "data": r"(?:backfill|seed|migrate(?! (?:(?:the|my|our|this|whole|entire) )*(?:apps?|site|website|project|repo|code\w*|front ?end|back ?end|ui|build|library|packages?)\b)|dedupe)(?= (?:the|all|it|this|that|these|those|them|my|our|every\w*|old|existing|missing|now|again|in|on)\b|$)|seed(?= data\b(?! (?:is|are|was|has|from)\b))"
            rf"|(?:{_DO}|(?:execute|apply|re-?run|deploy)\w*) (?:\w+ ){{0,4}}(?:backfill\w*|seed\w*|migrations?|dedup\w*)",
    "money": r"refund|pay|charg\w*|transfer|captur\w*|settl\w*|subscribe|buy|purchase|rent|(?:create|send|issue|cancel|void) (?:\w+ ){0,3}(?:invoices?|subscriptions?|payments?)",
    # not "the reminder mail template"
    "send": r"send(?:ing)?|shar(?:e|ing)|publish\w*|(?:(?:e-?)?mail|post)(?= (?:it|this|that|these|those|them|him|her|the|all|my|our|to|me|us|every\w*|clients?|customers?|users?|on|in)\b|\W*$)|mailing|posting|repl(?:y|ying)|forward (?:it|this|that|the)|approve|unsubscri\w*",
    # "start the server", "run the app", "spin it up": the verb has to have an app as its object
    "serve": r"(?:start|run|launch|serve|open|boot|spin)\w* (?:\w+ ){0,4}(?:servers?|apps?|dev|frontend|backend|site|website|project"
             r"|localhost|vite|storybook|preview|up)",
    "commit": rf"commit\w*|push(?:ed|ing)?{_NO_NOTE}|merg(?:e|ing)|pull request|pr|releas(?:e|ing)|(?:re)?-?deploy\w*|ship|go live|make (?:\w+ ){{0,3}}live",
    # to the branch that is live: "commit it" and "raise a pr" are no word for that
    "push": rf"push(?:ed|ing)?{_NO_NOTE}|merg(?:e|ing)|releas(?:e|ing)|ship(?:ping)?|(?:re)?-?deploy(?!ments?\b)\w*|publish\w*|launch|roll\w* ?out|cut ?over|go(?:ing)? live"
            rf"|(?:make|take|get|bring|put|set|keep)\w* (?:\w+ ){{0,4}}(?:live|online|public)|{_DO} (?:\w+ ){{0,4}}(?:deploy(?:ment)?|release|rollout|cut ?over)",
    "secret": r"\.?envs?|secrets?|credentials?|passwords?|tokens?|ssh|keys?",
    # the act itself, for "dont push" and "dont commit" where no gate asks for his word
    "a push": rf"push(?:es|ed|ing)?{_NO_NOTE}", "a commit": r"commit(?:s|ted|ting)?",
}


__all__ = ["VERBS"]
