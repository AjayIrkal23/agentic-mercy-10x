---
name: planning-and-task-breakdown
description: "Format for a plan the owner can read and a worker can build without asking: goal, what exists, contracts, slices, proof. Use when he asks for a plan or how to build something of medium size, or before a migration or removal. Large or unclear work starts with the workflow spec, which uses this format."
---
# Plans

One file, `plan-YYYY-MM-DD-<slug>.md` in the repository root, holds what others would split into a spec and a plan. It is finished
when someone who has not seen this conversation can build from it. Read the code before you write it: a plan that guesses at a file
name or a field sends the worker the wrong way.

He reads the first page. Write it in plain words: what people will see, what changes, what it costs.

## What it holds

1. **What he asked for**, in his own words and with the date. List each separate request.
2. **What exists today:** a table of the parts it touches with their paths, and what is missing. Numbers where they decide something
   (rows, files, time), measured, not guessed.
3. **The way chosen,** and in one line each the others and why not.
4. **What people see:** the screens or the behaviour, with a small text sketch for a new screen. Error, empty and loading as well.
5. **Contracts between the parts:** endpoint, request, response, error; tables or collections with fields and indexes; events. Exact
   names, because two workers build against them. Shape and envelope follow `api-contract-standards`, files follow
   `project-reference-linkage`.
6. **Slices in build order.** A slice goes through every layer and works by itself ("a user can attach a photo", not "all endpoints").
   For each one: files it owns, what it depends on, how it is proven (command and expected result). The riskiest first.
7. **Not in this version**, so nobody builds it.
8. **Release:** migrations, new environment names, order of the deploys, how to go back.
9. **Open questions**, only those whose answer changes the work, each with the answer you would take. Go on with that answer unless a
   wrong direction would be expensive.

Leave out what does not apply. A small feature needs one page. A diagram (a fenced `mermaid` block) is worth it when parts run in
parallel or a flow has several states.

## Making it checkable

- An acceptance line names an input, an action and a visible result: "an empty e-mail shows 'Email is required' under the field".
  "Works well" and "fast" need a number.
- Slices whose file lists do not overlap can be built side by side. Shared files belong to one slice, or go first.
- Four or more independent slices: the saved workflow `build` takes a `PACKAGES.json` made from section 6.

## Removing or replacing something

Say who still uses it (callers, stored data, links, old app versions on phones). Add the new way, move the users, watch that the old
way is quiet, then delete it with its tests, config and docs. Data is backed up before it goes. Old and new side by side need an end date.

When the code proves the plan wrong, change the plan first, then the code.
