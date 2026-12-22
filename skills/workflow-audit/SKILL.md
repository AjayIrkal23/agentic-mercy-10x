---
name: workflow-audit
description: Update, repair, audit and improve this Claude Code setup itself (hooks, agents, skills, instructions, MCP servers, mod, installer). Use when the user says "install the update" or "repair the Claude setup", asks to check, tune or clean up his Claude workflow, or why Claude behaves strangely in it.
---

# This Claude Code setup: update, repair, audit

The setup lives in `~/.claude` and is a public repository. Every open session runs on it, so a broken hook stops other work.

## Update and repair

- "Install the update": `python3 ~/.claude/installer/self_update.py --apply`. It tries the release in an empty folder first and goes back by itself when
  a check fails. "Go back to the version before": the same with `--back`. Tell him what it answered.
- "Repair the Claude setup": `python3 ~/.claude/check.py` names what is broken, and `python3 ~/.claude/install.py --headless` repairs what the installer can.
  Look at the rest yourself, by the rules below. The last daily run is in `~/.claude/state/selfheal-daily.log`.

## Ground rules

- Changes are made in a separate worktree of the repository and reach the live folder when tests and doctor are clean there. For a
  small repair in the live folder: one file at a time, tests at once, back out if your own tool calls start to fail.
- The project the session started in only shows how the setup behaves. It is read, never changed.
- Values from `.env*`, `~/.claude.json`, credentials and the private machines file are never printed. Findings name file, line and kind.
- Removing a hook, agent, skill or instruction, or loosening a safety gate, is the user's decision: collect these and ask once.
- `docs/DIRECTIVES.md` holds what the user asked for and why. A finding that contradicts an entry is a question to him, not a fix.

## Look at what really happens first

| Question | Where the answer is |
|---|---|
| Is anything broken? | `python3 installer/doctor.py`; `python3 -m pytest hooks/tests tests -q` |
| What does a session cost before the first word? | `python3 scripts/context_cost.py` |
| Which agents and models cost what? | `python3 scripts/agent_costs.py` |
| Which skills, agents and servers are used at all? | the transcripts in `~/.claude/projects/*/*.jsonl`, counted by a script; print counts, never his texts |
| What does he complain about? | his own messages there: "still same", "why", "stop" and what came before |
| Which hook speaks, blocks or is slow? | the hook telemetry under `state/` and `hooks/.telemetry/` |

Then read the parts those numbers point at, line by line. Large areas (hooks; agents and skills; instructions and settings; servers
and plugins; installer and mod) can go to one reading agent each with a report file; the judgement stays with you.

## Judge each part

- Does it change what the model does? Compare a few real tasks with and without it before you defend or remove it.
- Is it said once, in one place, as a fact with its reason? Repeated and shouted rules make current models over-careful.
- Does it hold on Ubuntu, macOS and Windows, and for a person who is not him?
- Would a newer Claude Code version do it by itself? Check its changelog since the last audit.

A finding needs a file and line, or a command with its output. Mark it confirmed or suspected, with its effect and the smallest repair.

## Finish

Repairs with a test that fails without them, the full suite once, the doctor, the numbers from the table before and after, and one page
for the user: what was wrong, what changed, what needs his decision.
