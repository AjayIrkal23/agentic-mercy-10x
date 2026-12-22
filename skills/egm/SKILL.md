---
name: egm
description: "Elephant-Goldfish: an agent writes the plan, fresh readers test it, and one compares the code with it at the end. Use for a large feature, for a request that names a problem and leaves the solution open (\"make something good for that\"), before a plan is built, and for \"does the code match the plan\" or \"are the docs still true\"."
---
# Elephant and Goldfish

Who wrote a plan reads what was meant, not what is written. A worker gets only the text, and so does a reader without this conversation. That is
why fresh agents test a plan before it is built, and compare the finished code with it afterwards. Small and clear work needs none of this.

## Large or unclear: the workflow `spec`

Unclear means that he names a problem and leaves the solution to you ("we are on calls all morning, make something good for that"). Your first idea is
then one of several ways, and `spec` compares them before it plans, so start it after a short look, not after reading everything. It takes about 20
minutes and 30 agents. That pays when a wrong plan would cost hours, not for something that is built in one.

`Workflow({name: "spec", args: {task, notes, context}})`. `task` is the owner's message word for word, all of it: one reader checks the plan
against these words, and what you leave out nobody will miss. `notes` holds what the conversation settled and what pictures showed, `context` the
files that matter. A plan that exists already goes in as `document`.

1. The planner (the Elephant) reads the code and writes specification and plan in one file. When several ways are sensible, it compares them
   first, and fresh readers look at the comparison.
2. Eight fresh readers (the Goldfish) test the file side by side: is it simple, clear, sound, complete, honestly worded, buildable without a
   question, true to the code, and has every request its place.
3. The planner corrects it, or proves a reader wrong with evidence that the next readers check. Two to four rounds, until nothing serious comes.
4. Two or more slices become a packages file for `build`, also when they have to be built one after the other.

It returns `document`, `decisions`, `open_points`, `packages_file` and `next`. Tell the owner the decisions once, each with its default, the expensive
ones first, and go on with the defaults unless a wrong guess would be expensive. If an answer changes the plan, start `spec` again with the same `run`,
the `document` and `answers`. Look at `open_points` yourself before you build. `build` with `packages_file` and `spec: <document>` compares the result by itself.
Without a packages file it is work for one agent: give it the document and the `small_points`, and compare as below.

## Medium: by hand

Write the short plan, then start one or two fresh readers on it side by side: `egm:egm-implementation-readiness` (can it be built without a
question) and `egm:egm-comprehension` (is it understood). They get the path and the task, not your view: "Mode: REVIEW. Target document: <path>.
Report what would stop or mislead somebody who builds from it; an empty list is fine." What they did not understand is a fault of the text. One
round is enough.

## Does the code match the document

One fresh `audit-specialist` for each document, side by side when there are several: "Compare <path> with the code in <repository>. Report only the
differences: described and missing, built simpler than described, built differently, or built and not described, each with its place on both sides."
Then settle each difference: finish the code, or correct the document where the code is right, and tell the owner which it was.

The commands of the plugin (`/egm:egm-review` and the others) stop for a question after each step. They are for people who type them.
