# `features/`

The hooks of the mod, one file per part; `../register.ts` registers them in nesting order. A feature that fails to register is marked and the
rest still load. What each part is for: [`../../../CLAUDE.md`](../../../CLAUDE.md). The first lines of each file say how it works.

| File | Hooks |
|---|---|
| `lifecycle.ts` | session start and end, turns, `/clear`; the one place that sets up `rt` |
| `toolflow.ts` | the one `tool.call` hook without a matcher; fills the ledger |
| `prompts.ts` | the brain section, `spawnText`, the mode notice (`prompt.attachment`) and the shell tool's text |
| `mtools.ts` | the two tools for the model |
| `model-caps.ts` | `agent.spawn`, `turn.step`, and the script of a workflow that starts |
| `resume.ts` | going on after a limit or an overload |
| `pulse.tsx` | band, pane, `/pulse`, `/mercy` |
| `deck.tsx` | git, CI, usage, tasks; `/ci`, `/ui` |
| `cmds.tsx`, `standup.ts` | command cards, `/wrapup`, `/standup` |
| `alerts.tsx` | sound and notifications |
| `memwatch.tsx` | the memory guard's state |
| `restyle.tsx` | small rewrites of Claude Code's own rows |

- Every hook catches its own errors (`noteError`; `/mercy status` shows them) and calls `next(e)`.
- Modes of the display come from `ui()` in `../lib/runtime.ts`, never from `rt.options.pulse`: `/ui` overrides it.
- The plugin's own `$.state.set` does not trigger its own `state.set` hooks; a key press does.
