# `tests/`

`claude plugin test mods/mercy`. `world.ts` is a small engine beneath the plugin (repository, processes, store, record of what came out); `kinds.ts` makes the
command tables readable.

| Files | Cover |
|---|---|
| `lib.test.ts`, `views.test.ts`, `deck.test.ts`, `standup.test.ts`, `toast.test.ts` | pure functions |
| `commands.test.ts`, `shellparse.test.ts`, `psshell.test.ts`, `winshell.test.ts` | the command classifier |
| `hooks.test.ts`, `brain.test.ts`, `resume.test.ts`, `alerts.test.ts`, `memwatch.test.ts`, `filetools.test.ts`, `ui.test.tsx` | features in the engine |
| `modelcaps.test.ts` | the wiring of the model rules; the rules themselves are tested from Python |

- `$.state` is not available to test code. Read the effect: `session_state`, `/mercy brain`, a toast.
- `$.turn.complete` needs the whole input and an answer with `{ text }`; `session.measure` needs `{ changed: [] }`.
- Test modules cannot import `.json`. On Windows a fixture folder `/r` arrives as `C:\r`.
- The `BAND` fixture needs every required prop of the types; a new Claude Code version can add one, and `tsc` then fails.
- Build a fake key by joining strings, or the write gate refuses the file.
