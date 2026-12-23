---
paths:
  - "**/.claude/{hooks,installer,scripts,mods,workflows,agents,skills,rules,tests}/**"
  - "**/.claude/settings*.json"
  - "**/dispatch.config.json"
  - "**/settings.template.json"
---
# This package itself (loads on its own files)

It runs live in every session of this machine and is installed by other people, from a public repository, on Ubuntu, Windows
and macOS. So a change is done when its tests pass, `installer/doctor.py` is clean, and nothing private or machine-bound got in.

**Where the truth is**

| Topic | File |
|---|---|
| Settings | `settings.template.json` plus the private `settings.user.json`, rendered by `installer/render.py`; `settings.json` is output |
| Hooks | `hooks/dispatch.config.json` lists every link; one dispatcher per event runs them |
| Models | `hooks/model-policy.json`; explained in `docs/MODEL-ROUTING.md` |
| Packages, servers, plugins, versions | `installer/manifest.json` |
| What the owner asked for | `docs/DIRECTIVES.md` |

**How hooks behave**

- A hook states facts and stays silent when it has nothing new to say. It costs time on every call, so it starts only when it can matter.
- Hooks fail open. The two exceptions are `dangerous-bash-gate.py` and `production-gate.py`, which guard what has no undo.
- A gate that says `ask` puts a question on the screen, and the work stands still until he answers, also in a session that bypasses
  permissions; a headless run refuses it. So a gate asks only while he is there: his last message is younger than eight minutes, no agent, no
  `claude -p`. Otherwise it is a `deny` with a reason and a way to open it: the owner's own words for the running task, or his "yes" to one
  question in the last line of the work (`owner_word.answer`).
- Changes to production services open that way, and his click counts like his word. "Deploy it" opens a deploy and what goes with it, not the
  rows of a database, not stopping another app, and no deletion; "move everything to the new server" opens all but the deletion
  (`hooks/lib/owner_word.py`). Data destroyed on another machine opens with his words only, never with a click. A single start or restart of
  a container, compose project, process or unit whose own name says dev or staging needs no word (`hooks/lib/dev_target.py`). A push that
  lands on `main` or another live branch waits for him too (`hooks/lib/push_target.py`), and after his "dont push" or "dont commit" none
  passes until he takes it back (`hooks/lib/git_bans.py`). His word holds until it is done: his next order of other work closes it. Local deletes
  are denied once and pass when the same command is sent again; what the agent made itself passes at once (`hooks/lib/own_files.py`).

**When a call is refused:** the message names the hook and the reason. Do what it says or explain why it does not fit; rebuilding the
refused action another way is not a solution.

**Tests:** `python3 -m pytest hooks/tests tests -q` and `python3 scripts/validate_mods.py`. A test states behaviour, not wording. Tests
never touch the live folder: `CLAUDE_CONFIG_DIR`, `CLAUDE_HOOK_STATE_DIR` and the temporary home from `conftest.py` keep them out.

**Portability:** `pathlib`, helpers from `hooks/lib/platform.py`, no GNU-only tools, no `/proc` without a fallback, UTF-8 and `\n` when
writing. No absolute home paths, host names or personal data in tracked files (`scripts/grep_gates.py` checks).
