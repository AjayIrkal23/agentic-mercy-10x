---
name: grill-with-docs
description: "An interview that tests a plan against the code, the project's words and earlier decisions, and writes down what gets settled (CONTEXT.md, decision records). Use when he says \"grill me\", \"challenge this plan\" or \"ask me questions first\", or when a project's terms are used loosely."
license: MIT
---
# Grilling a plan

(After mattpocock/skills, MIT.)

He asked to be questioned, so here questions are the work. Go through the plan branch by branch, the decisions that others depend on first.

- One question at a time, each with the answer you would give and why. A choice is easier to answer than an open question.
- What the code or the documents can answer is not a question for him. Look it up.
- Test words. "You say account: the customer or the login?" If `CONTEXT.md` defines a term and he uses it differently, say so.
- Test with cases. Invent the awkward one: two people at once, a cancelled order that was half delivered, last year's data, no network.
- Test against the code. "The code cancels whole orders, but you said part of an order can be cancelled. Which one is right?"
- Stop when the remaining questions no longer change what gets built. Then give the settled decisions in a short list.

If he stops answering, take your recommended answers, mark them as assumptions and go on.

## Writing it down while you talk

- **`CONTEXT.md`** at the root (or the one named in `CONTEXT-MAP.md`): a glossary of the project's own words, nothing about code. One sentence
  per term, the words to avoid, how the terms relate, ambiguities and how they were settled. Create it with the first term.
- **A decision record** only when the choice is hard to undo, surprising and a real choice. Format: `update-docs`.
- **The plan** itself: `planning-and-task-breakdown`.
