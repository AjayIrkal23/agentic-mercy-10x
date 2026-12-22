# `mods/`

Mods run inside the Claude Code process. There is one, `mercy`. It does what a hook script cannot: draw, wait, and change the request for a subagent.

**Everything works without it.** Mods sit behind a remote switch of Claude Code that is off in some sessions at random (`claude plugin test` then says
"hooks modules are turned off"). So no rule lives only here: gates, the finish check and model rules are Python hooks. Never edit the cached
switch.

## What `mercy` does

| Part | Files in `mercy/hooks/` | Behaviour |
|---|---|---|
| Model of each subagent | `features/model-caps.ts`, `lib/modelcaps.ts` | also workflow agents and effort, which hooks cannot reach; same rules as `hooks/lib/model_mode.py` |
| Repo brain | `lib/brain.ts`, `features/prompts.ts`, `features/mtools.ts` | commands that passed here, fixes and notes, as one fixed section of the system prompt; tools `remember` and `session_state` |
| Going on after a stop | `features/resume.ts`, `lib/resume.ts` | usage limit or overload. Where Claude Code continues itself, the mod waits five minutes longer and steps back. His Esc ends the wait, and so does closing the session (`hooks/session-ledger.py`): `state/<sid>.stop-failure.json` goes, and without it neither the mod nor `scripts/restore_sessions.py` goes on |
| Pane, band, cards | `features/pulse.tsx`, `deck.tsx`, `cmds.tsx`, `standup.ts`, `restyle.tsx` | git, CI, usage, tasks, memory, standup. Nothing of it reaches the model except the one line of a typed command |
| Alerts | `features/alerts.tsx`, `lib/winalerts.ts` | sound and notification at the end of a long turn, on an error, and when Claude waits |
| Memory guard | `features/memwatch.tsx` | shows `state/mem-pressure.json`. The model hears of it from `hooks/memory-note.py`, before heavy work. No monitor: each line of one starts a turn in every idle session |
| Loop note | `features/toolflow.ts` | after the third identical failure, one line to the agent that ran it |
| Files and the shell | `features/prompts.ts`, `lib/filetools.ts` | in the modes `bypassPermissions` and `auto`, takes out Claude Code's advice to read and edit files in the shell, and says the owner's rule in the shell tool's text instead. Without the mod `hooks/shell-write-gate.py` holds the rule alone |

`spawnText` (off) replaces "When in doubt, don't spawn." in the text of the Agent tool with a pointer to the delegation rule in `CLAUDE.md`. When Claude
Code changes that sentence, nothing happens.

## Traps

- `$` may be passed only to functions in the same file, or `claude plugin validate --strict` refuses the mod. So `lib/` is pure and each feature
  keeps its own `$` helpers.
- A plugin registers an event once without a matcher; further handlers need one.
- There is no `setTimeout`, `console`, `import()`, `require` or `process`. Timers are `$.clock.after`.
- A hook has 10 s of its own; `$.clock.sleep` counts.
- Module variables are lost on a reload. `$.state` lasts for the session, `$.store` across sessions (4 MiB for the whole plugin).
- `/clear` and `/resume` change the session id inside one process.
- `turn.start` also fires for subagents.
- Windows: paths can use `\`, system tools are started by absolute path, the interpreter comes from the rendered settings.
- `mercy/` itself may hold no `CLAUDE.md`; `mercy/.claude-plugin/types/` is written by Claude Code and never committed.

## Checks

`python3 scripts/validate_mods.py --strict` runs all of it and says SKIPPED when the tests did not run. By hand: `claude plugin test mods/mercy`,
`claude plugin validate --strict mods/mercy`, `tsc -p mods/mercy`.

Children: [`features/`](mercy/hooks/features/CLAUDE.md) · [`lib/`](mercy/hooks/lib/CLAUDE.md) · [`tests/`](mercy/tests/CLAUDE.md)
