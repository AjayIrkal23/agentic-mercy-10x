---
name: dynamic-workflow-mode
description: "House rules for running many agents from a Workflow script: when it pays, file owners, limits, checks that can fail, resuming after a usage limit. Use before writing or starting a workflow or a large fan-out. The script API itself is in workflow-authoring."
---
# Many agents from a script

A script pays when there are four or more independent pieces, or the same step over many inputs. For less, start the agents directly: you see
their answers and can steer. The saved ones are `spec`, `build`, `audit`, `review` and `migrate`; look there first.

## What has kept runs alive

- **Every `agent()` call can fail:** it can throw (above all with a `schema`, when the agent forgets its last call), return `null`, or return a
  limit error. Catch each one, log it and list it in the result. One lost agent must not end the run.
- **Two limit errors in a row** mean that the limit is reached: stop starting agents, keep the state, resume after the reset. One run started
  245 agents that all failed.
- **State on disk.** Agents write large results to files in the run folder (`<repo>/.claude/runs/<date>-<slug>/`) and return a path with a few
  lines. The folder says what is finished, so that a new session can go on.
- **`agentType` on every call,** so that the agent brings its standards and the hook picks the model. No model names in the script unless he
  asked for one.
- No `Date.now()`, `Math.random()` or `import()` in a script. The caller passes dates and paths.

## Shape

- Settle the shared contract first, in a file. Then each piece has its own files, and no file has two owners. Shared files belong to one
  piece or to a last step that joins them.
- `pipeline()` when the next step needs only its own input, `parallel()` when it needs all of them. Few at the same time on a PC with little
  free memory: each agent may start its own tests.
- A check that can fail after each piece: a command and the result expected. "The agent says it is done" is not a check.
- A failed piece goes back once with the exact output, then to a new agent on a stronger model, then to you.
- One review at the end by someone who did not write it. Verify its findings in one batch, not one agent per finding.
- Commits, deploys and paid calls stay outside the script.

For a port or a large move, first list per area what exists, then decide for every part: keep, change, merge, drop. Check that nothing is
missing from the list before anything is built.
