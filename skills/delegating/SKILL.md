---
name: delegating
description: "How to brief an agent so that its work comes back right the first time, and what to do when it does not: the brief format, splitting work between agents, raising the model. Use before you start the first agent of a larger task, before running several side by side, and when an agent's result failed its check."
---

# Delegating

An agent knows only its brief, the repository and the owner's standing instructions. It has not seen this conversation, the
pictures in it, or what was already tried. Most bad results come from something you knew and did not write down.

## The brief

```text
Goal: what is true when you are done, and what it is for.
The owner's words: "<quoted, including limits: credits, agent count, 'do not deploy', permission for production>"
Known: what I found and ruled out, with file:line. A guess is marked as a guess.
Contract: names, types, endpoints, files that others rely on. These stay as they are.
Yours: <paths>. Not yours: <paths>, because <another agent works there | out of scope>.
Read first: <files, docs, picture paths>
Done when: <command and the result that proves it>, and <the case that fails today>.
Report: <file, when others need it>; else in your answer.
```

- List every request of a longer message. What is missing in the brief will be missing in the result.
- Describe the result, not the steps. For design, pass on facts, audience and brand, not a palette or a layout.
- A reviewer gets the task and the change, not your opinion of it. An agent that is given a theory tends to confirm it.
- Settle what you know. Say which details the agent may decide and that it reports them.
- If you cannot write the brief, the task is not understood yet. Look further, or start the workflow `spec`: it writes the
  specification and lets fresh readers test it. A plan of your own gets one or two such readers first (skill `egm`).

## Splitting

- One agent does a whole piece: code, tests, docs and clean-up. Splitting one feature into roles costs more than it brings.
- Side by side only when the file lists do not overlap. Files that several need (types, route index, package manifest) stay with you.
- Backend and frontend: write the contract down first and give both the same text.
- Two to four at a time is normal. For four or more independent packages the saved workflow `build` keeps the state, and with
  the specification as `spec` it compares the result with it.
- Review once, when the whole piece is finished, and only where a mistake is costly. Design is judged by a second
  `frontend-uiux-designer` that is asked for a critique and gets the brief and the pictures.

## When the result comes back

Read the diff and the output of the checks, not only the report, and do not redo the work. Compare it with the list of requests.

1. **The brief was wrong or incomplete.** Correct it and send it to the same agent with `SendMessage`; it still knows the code.
2. **A check fails.** Send the same agent the exact output, once.
3. **It skipped something** (a test, a caller, a page). A new agent that is told what is missing, with `effort: high`; on the Ultra plan
   every agent thinks harder than that already.
4. **It had everything and was still wrong.** A new agent with `model: opus`, with the diff, what was tried and how it failed. A
   running agent keeps its model, so raising it needs a new one.
5. **Again wrong.** Take it over, or tell the owner what is proven and what is not. The same attempt a third time does not help.

Critical and hard to undo from the start (money, login and access, data migration or deletion): begin with `model: opus`.
