---
name: verification-loop
description: "Proving that work is done with the repository's own checks, and the form of the report. Use before saying done, fixed or passing, when he writes \"are you sure\", and before a commit, a pull request or a deploy."
---
# Checking that it works

A claim is as good as the command behind it, run after the last edit, with its output read.

## 1. Go back to the request

List every separate thing he asked for. For each one: done, not done, or changed, and what shows it. This finds more than the test suite does.

## 2. Use the repository's commands

They are in its `CLAUDE.md`, then the manifest (`package.json`, `Makefile`, `pyproject.toml`, `go.mod`), then CI. Run them from the package
that owns the code (`npm --prefix server run build`, not the root script). Smallest first: the test of the change, types and lint of the
package, the package's full tests, and the build when imports, config or routes changed.

One-shot commands only: `vitest run` instead of `vitest`, no servers and no watchers. He runs the app.

## 3. Look at the real thing

- Something visible: look at it at phone and desktop size, in the app he has open or in the build shown from its folder (how:
  `ui-floor-check`). If you could not see it rendered, that is the first line of the report.
- An endpoint: call it, including one refusal. A script: run it on a copy and look at what it wrote.
- Data: count before and after.
- A bug: repeat the steps that failed.

## 4. Read the diff once

`git diff --stat`, then each hunk: edits nobody asked for, debug output, a file that was forgotten, callers of anything renamed, documents
that are wrong now. Changes to login, permissions, input or an API get a semgrep scan of those files.

## 5. Report

```
WORKS:       <each request, with what proved it>
CHECKS:      <command> -> <its last line, as printed>
FAILED:      <what, the exact message, caused by this change or older>
NOT CHECKED: <what needs his eyes, a device, real data or production>
```

A failure that was there before is still named. If a check cannot run here, say which and why. "Should work" belongs under NOT CHECKED.
