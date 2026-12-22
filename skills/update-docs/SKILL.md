---
name: update-docs
description: "Which documents a change makes wrong and how to correct them: README, frontend_docs, server_docs, PROJECT_LINKAGES, CODEX.md entries, decision records. Use after a change to routes, contracts, settings or behaviour, before a commit in a repository with doc folders, or for \"update the docs\"."
---
# Documents that stay true

Whoever makes the change corrects the documents, in the same piece of work. The question is not "what can I write" but "which sentence is
wrong now".

## Find it

1. List what changed in behaviour: routes, request and response, fields, settings, environment names, permissions, commands, screens. A
   refactor or a style fix usually changes no document.
2. Search the documents for each name, old and new. jdocmunch searches large doc folders by section.
3. The repository says where things live (root `CLAUDE.md` or `AGENTS.md`). The usual places:

| Place | Holds |
|---|---|
| `server_docs/` | endpoints, contracts, models, jobs, one numbered file per feature |
| `frontend_docs/` | routes, screens, state, data access |
| `PROJECT_LINKAGES.md` | what belongs together across client and server |
| `README.md` | commands, setup, environment names |
| `infra/`, `docs/RUNBOOK.md` | deploy, servers, backup |
| `CODEX.md` | decisions, traps, things that failed |
| a folder's `CLAUDE.md` | rules and traps of that folder: `dox-doc-tree` |

In a repository with `server_docs/` or `frontend_docs/`, a commit that changes server or client code without a change there is held back,
because the documents drifted before. If the change really needs none, say why in one line.

## Write it

- Change the sentence that is wrong. Keep the file's structure, its numbering and the owner's own words. Do not rewrite a page for one fact.
- Present tense, what is true now. The history is in git.
- Every path, name and command you write exists: check it. Never a secret, not even a shortened one.
- A new feature gets the next free number in the folder and a line in its index.
- Repair links to anything you moved or renamed.

## CODEX.md

One entry in the fitting section, added with a small edit: `- [YYYY-MM-DD] <what>. <why, and what breaks otherwise>.` The usual sections
are Architecture Decisions, Patterns We Use (and WHY), Things We Tried That Failed, Known Fragile Areas, Naming Conventions; follow the
file if it has others. Write one when the code alone would lead the next person wrong, not for status or ticket numbers. If the file is
over its own limit, move the oldest entries to an archive section instead of deleting them.

## Decision record

`docs/adr/NNNN-<slug>.md`, or where the repository keeps them. Only when all three hold: hard to undo, surprising to a reader, and a real
choice between alternatives. One paragraph is enough: the situation, the decision, the reason. Add the rejected option when someone would
propose it again.

## Are the documents good enough to work from?

Before larger work in an area, compare dates (`git log -1 --format=%cs -- <code folder>` against its document) and look up three to five
names the document mentions. Missing or stale: say so in one line, trust the code, and correct the part you touch.
