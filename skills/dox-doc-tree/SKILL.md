---
name: dox-doc-tree
description: "What belongs in a repository's CLAUDE.md files and how to keep them short and true: root file, folder notes, AGENTS.md pointers. Use when creating or shortening a CLAUDE.md, when a folder's note is wrong or too long, or when a new repository has none."
---
# Folder notes (dox)

Claude Code loads a folder's `CLAUDE.md` by itself when a file there is read, so every line costs context each time and has to earn it.
The test for a line: would someone who reads the code still get this wrong without it?

## What goes in

- What the folder is for, if its name misleads.
- Traps: what breaks, when, and how it shows.
- Decisions with their reason, above all where the obvious way is the wrong one.
- Rules that hold only here, and the command that tests this folder.

## What stays out

- Lists of files, functions or dependencies: the code shows them and they go stale.
- History, dates of changes, reports of finished work: that is in git.
- What a parent `CLAUDE.md` already says.
- Secrets, addresses of servers in a public repository.

## Sizes

| File | At most |
|---|---|
| Root `CLAUDE.md` | 200 lines, 12,000 characters |
| Folder `CLAUDE.md` | 100 lines, 6,000 characters |

Long lines are not a way around the limit. Over it: move details to a normal document, link it with one line that says when to read it, and
keep the traps. Condensing notes that he wrote himself needs his yes; the old text goes to a file beside it first.

## Root file of a new repository

A few lines each: what the product is and who uses it, the stack with the parts that surprise, where the parts live (a short map of the
top folders), the commands for test, lint, types and build, what must never happen here (branches that deploy, production data), and which
documents to read for which work.

## Working with them

- Read from the root down to the target folder before you edit there. The most specific rule wins.
- Correct a note when your change makes it wrong. No entry for a change that teaches nothing.
- Make a new note when there is a trap or a rule to write down, not because a folder exists. No empty templates.
- Beside each `CLAUDE.md` sits a one-line `AGENTS.md` that points to it, for other tools.
- Only git repositories, never the home folder.
