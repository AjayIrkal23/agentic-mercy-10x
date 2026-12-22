---
name: invoke
description: "What /invoke and /invoke-<act> mean (audit, spec, plan, debug, test, impl, refactor, design, review, security, docs, verify). Use when the user writes one or more of them anywhere in a message, as in: do this /invoke-audit /invoke-plan."
argument-hint: "<acts> [-- <task>]"
---

The owner asks for these kinds of work, done by agents: $ARGUMENTS

An act is a word before ` -- ` or the ending of an `/invoke-<act>` in the message. The rest of the message is the task; without
one, it is what this conversation is about.

| Act | Who |
|---|---|
| `audit` | `audit-specialist` |
| `spec`, `plan` | the workflow `spec`, whose readers test what its planner writes; for something small and clear `planning-director` alone. One document covers both |
| `debug` | `debug-detective` |
| `test`, `refactor`, `clean` | `implementation-engineer` |
| `impl` | `backend-implementor-specialist`, `frontend-implementor-specialist` or `implementation-engineer`, by the files. For both sides of an app, settle the contract first and let the two work side by side |
| `design` | `frontend-uiux-designer` |
| `security` | `security-sentinel` |
| `review` | `santa-reviewer` |
| `docs` | the agent that made the change, else you, with the skill `update-docs` |
| `verify` | `qa-verifier` |

- **Order:** first understand (audit, spec, plan, debug), then build (test, impl, refactor, design, clean), then check
  (security, review, docs, verify). Acts that share no files and do not need each other's result run side by side.
- **Briefs** follow the skill `delegating`. With several acts, reports go to `<repository>/.claude/runs/<date>-<slug>/`, which
  stays out of git, and each later act gets the paths of the earlier reports.
- **After a plan** go on by yourself. Stop only for a decision that is the owner's and where a wrong guess would be expensive.
  When it is built, a fresh reader compares the code with it: `build` does that itself, otherwise see the skill `egm`.
- **Findings** are checked against the code before you act on them. Confirmed ones go back to the agent that wrote the code.
- **At the end** report what failed or is still open first, then what was done and how it was proven.
