---
name: dead-code-and-change-audit
description: "Finding what a change left behind: unused imports, files, exports, routes, state, permissions and stale docs, and what may be deleted. Use after a refactor, a replaced feature or a rename, or when he asks for dead or unused code in a repository."
---
# What the change left behind

Two scopes, and they are treated differently:

- **Orphaned by this change:** remove it in the same change.
- **Older dead code:** report it with the evidence, leave it alone. Deleting it, or anything he did not ask to touch, needs his word.

## Where to look after a change

| Layer | Look for |
|---|---|
| Code | imports, exports, variables, types, hooks, selectors, thunks and helpers without a user |
| Files | a file that was replaced or emptied and is imported nowhere |
| Navigation | routes, menu entries, guards and permission keys of a page that is gone |
| Client and server | a call to an endpoint that changed or left, an endpoint without a caller, fields that nobody reads |
| State | slice fields and reducers without a reader |
| Server | handlers, schemas, jobs, indexes, middleware that are no longer registered; environment names nobody reads |
| Tests and docs | tests of removed behaviour, documents and notes that name what was moved |
| Doubles | something you added that already existed |

## Proof before deleting

- Search the name as text over the whole repository as well as in the symbol index. An index misses dynamic imports, strings in config,
  templates, reflection, SQL and other packages. jcodemunch `check_delete_safe`, `python3 ~/.claude/scripts/codefind.py uses <name or file>`,
  `npx knip`, `ruff --select F401`, the compiler's unused options and `golangci-lint` each see a different part.
- Public API, a webhook, a scheduled job, a permission key in stored roles, an old app version on phones: used from outside the code. Keep
  it and report the doubt.
- Data, columns and collections are never dead code. That is a migration: `planning-and-task-breakdown`.
- Run the tests and the build after the removal.

Report: removed, reported (`file:line`, why it looks unused), kept in doubt.
